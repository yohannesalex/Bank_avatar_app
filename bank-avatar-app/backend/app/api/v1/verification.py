import uuid
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi import Body
from typing import Optional
from app.db.mongo import db
from app.services.face_service import enroll_face, match_face
from app.schemas.verification_schema import (
    StartVerificationRequest, StartVerificationResponse, NameRequest,
    OlbIdRequest, OTPRequestSession, OTPVerifySession,
    FaceMatchEnrollResponse, BalanceViaSessionResponse
)
from app.db.crud.balance import get_user_balance_by_olb_id
import logging
from app.services.otp_service import generate_and_save_otp, verify_otp as service_verify_otp

logger = logging.getLogger("bank-avatar")

router = APIRouter()

# Helper constants
OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 3

# Steps
# first_visit flow: name -> olb_id -> otp -> face_enrollment -> complete
# returning_visit flow: face_verification -> olb_confirmation -> complete


def _now():
    return datetime.utcnow()

@router.post('/start', response_model=StartVerificationResponse)
async def start_verification(payload: StartVerificationRequest):
    logger.info(f"VERIFICATION_START request olb_id={payload.olb_id}")
    olb_id = payload.olb_id
    user = await db.users.find_one({"olb_id": olb_id})
    session_type = 'returning_visit' if user and user.get('face_vector') else 'first_visit'
    current_step = 'face_verification' if session_type == 'returning_visit' else 'name'

    session_id = str(uuid.uuid4())
    await db.verification_sessions.insert_one({
        'session_id': session_id,
        'user_olb_id': olb_id if session_type == 'returning_visit' else None,
        'session_type': session_type,
        'current_step': current_step,
        'is_complete': False,
        'created_at': _now(),
        'updated_at': _now(),
    })

    logger.info(f"VERIFICATION_START created session_id={session_id} type={session_type} step={current_step}")
    return StartVerificationResponse(
        session_id=session_id,
        session_type=session_type,
        current_step=current_step,
        requires_face_recognition=session_type == 'returning_visit'
    )

@router.post('/name')
async def submit_name(payload: NameRequest):
    logger.info(f"VERIFICATION_NAME session_id={payload.session_id} name={payload.name}")
    session = await db.verification_sessions.find_one({'session_id': payload.session_id})
    if not session or session['current_step'] != 'name':
        raise HTTPException(status_code=400, detail='Invalid session or step')

    # advance to olb_id
    await db.verification_sessions.update_one({'session_id': payload.session_id}, {
        '$set': {'current_step': 'olb_id', 'updated_at': _now(), 'name': payload.name}
    })
    logger.info(f"VERIFICATION_NAME advanced session_id={payload.session_id} -> step=olb_id")
    return {'success': True, 'next_step': 'olb_id'}

@router.post('/olb-id')
async def submit_olb_id(payload: OlbIdRequest):
    logger.info(f"VERIFICATION_OLB session_id={payload.session_id} olb_id={payload.olb_id}")
    session = await db.verification_sessions.find_one({'session_id': payload.session_id})
    if not session:
        raise HTTPException(status_code=400, detail='Invalid session')

    user = await db.users.find_one({'olb_id': payload.olb_id})
    if not user:
        # Do not create users here; assume pre-existing population
        raise HTTPException(status_code=404, detail='User not found')

    # Re-evaluate session_type dynamically based on user face enrollment
    has_face = bool(user.get('face_vector'))
    session_type = 'returning_visit' if has_face else 'first_visit'

    if session_type == 'first_visit':
        # No face yet -> proceed to OTP
        next_step = 'otp'
    else:
        # Face exists -> go to face verification
        next_step = 'face_verification'

    await db.verification_sessions.update_one({'session_id': payload.session_id}, {
        '$set': {
            'current_step': next_step,
            'user_olb_id': payload.olb_id,
            'session_type': session_type,  # update if changed
            'updated_at': _now()
        }
    })
    logger.info(f"VERIFICATION_OLB session_id={payload.session_id} user_has_face={has_face} next_step={next_step}")
    return {'success': True, 'next_step': next_step}

@router.post('/send-otp')
async def send_otp(payload: OTPRequestSession):
    logger.info(f"VERIFICATION_SEND_OTP session_id={payload.session_id}")
    session = await db.verification_sessions.find_one({'session_id': payload.session_id})
    if not session or session['current_step'] != 'otp':
        raise HTTPException(status_code=400, detail='Invalid session or step')
    olb_id = session.get('user_olb_id')
    if not olb_id:
        raise HTTPException(status_code=400, detail='No user bound to session')

    # Generate & persist OTP using shared service (stored in otp collection)
    try:
        await generate_and_save_otp(olb_id)
    except Exception as e:
        logger.exception(f"VERIFICATION_SEND_OTP failure session_id={payload.session_id} olb_id={olb_id}")
        raise HTTPException(status_code=500, detail='Failed to send OTP') from e

    # We no longer store otp_code / expiry in session; leave any legacy fields untouched
    await db.verification_sessions.update_one({'session_id': payload.session_id}, {
        '$set': {'updated_at': datetime.utcnow()}
    })
    logger.info(f"VERIFICATION_SEND_OTP dispatched session_id={payload.session_id} olb_id={olb_id}")
    return {'success': True, 'message': 'OTP sent'}

@router.post('/verify-otp')
async def verify_otp(payload: OTPVerifySession):
    logger.info(f"VERIFICATION_VERIFY_OTP session_id={payload.session_id}")
    session = await db.verification_sessions.find_one({'session_id': payload.session_id})
    if not session or session['current_step'] != 'otp':
        raise HTTPException(status_code=400, detail='Invalid session or step')
    olb_id = session.get('user_olb_id')
    if not olb_id:
        raise HTTPException(status_code=400, detail='No user bound to session')

    ok, msg = await service_verify_otp(olb_id, payload.otp)
    if not ok:
        logger.info(f"VERIFICATION_VERIFY_OTP failed session_id={payload.session_id} olb_id={olb_id} msg={msg}")
        raise HTTPException(status_code=400, detail=msg)

    # Advance to face enrollment after successful OTP
    await db.verification_sessions.update_one({'session_id': payload.session_id}, {
        '$set': {'current_step': 'face_enrollment', 'updated_at': datetime.utcnow()}
    })
    logger.info(f"VERIFICATION_VERIFY_OTP success session_id={payload.session_id} advancing=face_enrollment")
    return {'success': True, 'next_step': 'face_enrollment'}

@router.post('/enroll-face', response_model=FaceMatchEnrollResponse)
async def enroll_face_endpoint(session_id: str = Form(...), file: UploadFile = File(...)):
    logger.info(f"FACE_ENROLL attempt session_id={session_id}")
    session = await db.verification_sessions.find_one({'session_id': session_id})
    if not session or session['current_step'] != 'face_enrollment':
        raise HTTPException(status_code=400, detail='Invalid session or step')
    olb_id = session.get('user_olb_id')
    if not olb_id:
        raise HTTPException(status_code=400, detail='User not bound to session')

    ok = await enroll_face(olb_id, file)
    if not ok:
        raise HTTPException(status_code=400, detail='No face detected')

    await db.verification_sessions.update_one({'session_id': session_id}, {'$set': {'current_step': 'complete', 'is_complete': True, 'updated_at': _now()}})
    logger.info(f"FACE_ENROLL success session_id={session_id} step=complete")
    return FaceMatchEnrollResponse(success=True, next_step='complete', message='Face enrolled successfully')

@router.post('/match-face', response_model=FaceMatchEnrollResponse)
async def match_face_endpoint(session_id: str = Form(...), file: UploadFile = File(...)):
    logger.info(f"FACE_MATCH attempt session_id={session_id}")
    session = await db.verification_sessions.find_one({'session_id': session_id})
    if not session or session['current_step'] != 'face_verification':
        raise HTTPException(status_code=400, detail='Invalid session or step')
    olb_id = session.get('user_olb_id')
    if not olb_id:
        raise HTTPException(status_code=400, detail='User not bound to session')

    ok, score = await match_face(olb_id, file)
    if not ok:
        await db.verification_sessions.update_one({'session_id': session_id}, {'$set': {'current_step': 'failed', 'is_complete': True, 'face_confidence': score, 'updated_at': _now()}})
        raise HTTPException(status_code=401, detail='Face match failed')

    # Directly complete session after successful face match (skip olb_confirmation)
    await db.verification_sessions.update_one({'session_id': session_id}, {'$set': {'current_step': 'complete', 'is_complete': True, 'face_confidence': score, 'updated_at': _now()}})
    logger.info(f"FACE_MATCH success session_id={session_id} confidence={score:.4f} next_step=complete")
    return FaceMatchEnrollResponse(success=True, confidence=score, next_step='complete', message='Face match success')

@router.get('/balance/{session_id}', response_model=BalanceViaSessionResponse)
async def balance_via_session(session_id: str):
    logger.info(f"BALANCE_REQUEST session_id={session_id}")
    session = await db.verification_sessions.find_one({'session_id': session_id})
    if not session or not session.get('is_complete'):
        raise HTTPException(status_code=403, detail='Verification not complete')
    olb_id = session.get('user_olb_id')
    if not olb_id:
        raise HTTPException(status_code=400, detail='No user bound')
    balance = await get_user_balance_by_olb_id(olb_id)
    user = await db.users.find_one({'olb_id': olb_id})
    logger.info(f"BALANCE_RESPONSE session_id={session_id} olb_id={olb_id} balance={balance}")
    return BalanceViaSessionResponse(balance=balance, currency='GBP', user_name=user.get('name'))

@router.get('/conversation/{session_id}')
async def conversation_history(session_id: str):
    logger.info(f"CONVERSATION_HISTORY session_id={session_id}")
    cursor = db.conversation_messages.find({'session_id': session_id}).sort('ts', 1)
    items = []
    async for doc in cursor:
        items.append({'sender': doc['sender'], 'message': doc['message'], 'ts': doc['ts']})
    return items

@router.get('/session/{session_id}')
async def get_session(session_id: str):
    session = await db.verification_sessions.find_one({'session_id': session_id})
    if not session:
        raise HTTPException(status_code=404, detail='Session not found')
    sanitized = {k: v for k, v in session.items() if k not in {'_id', 'otp_code'}}
    logger.info(f"SESSION_INSPECT session_id={session_id} step={sanitized.get('current_step')} type={sanitized.get('session_type')}")
    return sanitized

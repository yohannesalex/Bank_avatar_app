import uuid
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Query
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
from app.services.gemini_service import gemini_reply
from app.services.akool_service import akool_client
logger = logging.getLogger("bank-avatar")
from app.core.config import settings
router = APIRouter()
import httpx
# Helper constants
OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 3
AKOOL_TOKEN=settings.AKOOL_TOKEN
AKOOL_BASE_URL=settings.AKOOL_BASE_URL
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

    # If we are in olb_confirmation (returning visit after face match) just confirm and complete
    if session.get('current_step') == 'olb_confirmation':
        if payload.olb_id != session.get('user_olb_id'):
            raise HTTPException(status_code=400, detail='OLB ID mismatch')
        await db.verification_sessions.update_one({'session_id': payload.session_id}, {'$set': {'current_step': 'complete', 'is_complete': True, 'updated_at': _now()}})
        logger.info(f"VERIFICATION_OLB_CONFIRM session_id={payload.session_id} success -> complete")
        return {'success': True, 'next_step': 'complete'}

    user = await db.users.find_one({'olb_id': payload.olb_id})
    if not user:
        raise HTTPException(status_code=404, detail='User not found')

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

    # After successful match require OLB confirmation per spec
    await db.verification_sessions.update_one({'session_id': session_id}, {'$set': {'current_step': 'olb_confirmation', 'face_confidence': score, 'updated_at': _now()}})
    logger.info(f"FACE_MATCH success session_id={session_id} confidence={score:.4f} next_step=olb_confirmation")
    return FaceMatchEnrollResponse(success=True, confidence=score, next_step='olb_confirmation', message='Face match success')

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

@router.post('/akool/session')
async def akool_create(
    avatar_id: str = Query('dvp4j3L7xX8eY2Z6mQ9n'),  # default avatar_id for testing; replace as needed
    resolution: str = Query('1080P'),  # kept for potential future use; not sent to Akool now
    knowledge_id: str | None = Query(None),
    voice_id: str = Query('cgSgspJ2msm6clMCkdW9')
):
    """
    Create an Akool session. Returns Agora credentials for frontend.
    """
    logger.info(f"AKOOL_SESSION_CREATE request received avatar_id={avatar_id} knowledge_id={knowledge_id} voice_id={voice_id}")
    try:
        logger.debug("Calling akool_client.create_session...")
        data = await akool_client.create_session(
            avatar_id=avatar_id,
            knowledge_id=knowledge_id,
            voice_id=voice_id,
        )
        logger.info(f"AKOOL_SESSION_CREATE raw response from service: {data}")

        code = data.get("code")
        if code != 1000:
            logger.error(f"AKOOL_SESSION_CREATE failed with code={code} msg={data.get('msg') or data.get('message')}")
            raise HTTPException(status_code=502, detail=f"Akool error: {data.get('msg') or data.get('message') or 'Unknown error'}")
    except httpx.HTTPStatusError as e:
        logger.exception(f"AKOOL_SESSION_CREATE httpx error body={e.response.text}")
        raise HTTPException(status_code=502, detail=f"Akool API request failed: {e.response.text}")
    except Exception as e:
        logger.exception("AKOOL_SESSION_CREATE uncaught exception")
        raise HTTPException(status_code=502, detail=f"Akool session create failed: {str(e)}")

    root = data.get("data", {}) or {}
    session_id = root.get("_id") or root.get("id") or root.get("session_id")
    if not session_id:
        logger.error(f"AKOOL_SESSION_CREATE no session_id in response: {root}")
        raise HTTPException(status_code=502, detail="No session_id in Akool response")

    credentials = root.get("credentials", {}) or {}
    agora = {
        "app_id": credentials.get("agora_app_id"),
        "channel": credentials.get("agora_channel"),
        "token": credentials.get("agora_token"),
        "uid": credentials.get("agora_uid"),
    }
    logger.info(f"AKOOL_SESSION_CREATE extracted Agora credentials: {agora}")

    response_payload = {
        "success": True,
        "session_id": session_id,
        "agora": agora,
        "raw": data,
    }
    logger.info(f"AKOOL_SESSION_CREATE sending response to frontend: {response_payload}")
    return response_payload

@router.post('/akool/session/{session_id}/open')
async def akool_open_stream(session_id: str):
    try:
        data = await akool_client.open_stream(session_id)
    except Exception:
        logger.exception('AKOOL_OPEN_STREAM failed')
        raise HTTPException(status_code=502, detail='Akool open stream failed')
    return { 'success': True, 'raw': data }

@router.get('/akool/session/{session_id}/detail')
async def akool_session_detail(session_id: str):
    try:
        data = await akool_client.get_session_detail(session_id)
    except Exception:
        logger.exception('AKOOL_SESSION_DETAIL failed')
        raise HTTPException(status_code=502, detail='Akool get detail failed')
    root = data.get('data') or {}
    stream_urls = root.get('stream_urls') or {}
    return { 'success': True, 'stream_urls': stream_urls, 'raw': data }

@router.post('/akool/session/{session_id}/speak')
async def akool_speak(session_id: str, payload: dict = Body(...)):
    text = (payload or {}).get('text') or (payload or {}).get('message') or (payload or {}).get('input_text')
    voice = (payload or {}).get('voice') or (payload or {}).get('voice_id') or (payload or {}).get('voice_type')
    if not text:
        raise HTTPException(status_code=400, detail='text is required')
    try:
        data = await akool_client.send_message(session_id, text, voice)
        # Surface Akool business code errors
        code = data.get('code', 1000)
        if code != 1000:
            msg = data.get('msg') or data.get('message') or 'Unknown Akool error'
            raise HTTPException(status_code=502, detail=f"Akool speak error: {msg}")
        return { 'success': True, 'raw': data }
    except HTTPException:
        raise
    except httpx.HTTPStatusError as e:
        logger.exception('AKOOL_SPEAK httpx error')
        raise HTTPException(status_code=502, detail=e.response.text)
    except Exception:
        logger.exception('AKOOL_SPEAK failed')
        raise HTTPException(status_code=502, detail='Akool speak failed')


@router.post('/akool/session/{session_id}/close')
async def akool_close(session_id: str):
    try:
        data = await akool_client.close_session(session_id)
        code = data.get('code')
        if code != 1000:
            raise HTTPException(status_code=502, detail=f"Akool close failed: {data.get('msg') or data.get('message') or 'Unknown error'}")
        return { 'success': True, 'raw': data }
    except HTTPException:
        raise
    except Exception:
        logger.exception('AKOOL_CLOSE failed')
        raise HTTPException(status_code=502, detail='Akool close failed')
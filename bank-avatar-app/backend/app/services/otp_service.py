import random, datetime
from app.core.config import settings
from app.db.crud.otp import  fetch_otp, increment_attempts
from app.db.crud.users import get_user_by_olb_id
from app.db.mongo import db
from twilio.rest import Client
from fastapi import HTTPException
import logging

logger = logging.getLogger(__name__)
twilio_client = Client(settings.TWILIO_SID, settings.TWILIO_TOKEN)


async def generate_and_save_otp(olb_id: str):
    code = f"{random.randint(0, 999999):06d}"
    expires = datetime.datetime.utcnow() + datetime.timedelta(minutes=settings.OTP_EXPIRY_MINUTES)
    
    await db.otp.update_one(
        {"olb_id": olb_id},
        {"$set": {"code": code, "expires_at": expires, "attempts": 0}},
        upsert=True
    )

    # Send SMS with Twilio
    try:
        user = await get_user_by_olb_id(olb_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if not user.get("phone_number"):
            raise HTTPException(status_code=400, detail="Phone number not found")
        phone_number = user.get("phone_number")
        if not phone_number:
            print(f"[ERROR] No phone number found for OLB ID: {olb_id}")
            raise HTTPException(status_code=400, detail="Phone number not found")
        logger.info(f"Sending OTP {code} to {phone_number} for OLB ID {olb_id}")
        message = twilio_client.messages.create(
            body=f"Your Brain's bank OTP code is: {code}",
            from_=settings.TWILIO_FROM,
            to=phone_number
        )
        print(f"[DEBUG] Sent OTP {code} via Twilio SID: {message.sid}")
    except Exception as e:
        print(f"[ERROR] Failed to send SMS: {e}")
        raise

    return code
async def verify_otp(olb_id: str, code: str):
    otp = await fetch_otp(olb_id)
    if not otp:
        return False, "No OTP found"

    if otp.get("attempts", 0) >= settings.OTP_MAX_ATTEMPTS:
        return False, "Too many attempts"

    if datetime.datetime.utcnow() > otp["expires_at"]:
        return False, "OTP expired"

    if code != otp["code"]:
        await increment_attempts(olb_id)
        return False, "Invalid code"

    return True, "OTP verified"

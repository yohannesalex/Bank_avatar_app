from datetime import datetime, timedelta
from app.core.config import settings
from app.db.mongo import db

async def upsert_otp(olb_id: str, code: str):
    expires = datetime.utcnow() + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)
    await db.otp.update_one(
        {"olb_id": olb_id},
        {"$set": {"code": code, "expires_at": expires, "attempts": 0}},
        upsert=True
    )

async def fetch_otp(olb_id: str):
    return await db.otp.find_one({"olb_id": olb_id})

async def increment_attempts(olb_id: str):
    await db.otp.update_one({"olb_id": olb_id}, {"$inc": {"attempts": 1}})

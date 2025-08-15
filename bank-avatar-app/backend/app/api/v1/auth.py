from fastapi import APIRouter, HTTPException
from app.schemas.otp_schema import OTPRequest, OTPVerify
from app.services.otp_service import generate_and_save_otp, verify_otp

router = APIRouter()

@router.post("/send-otp")
async def send_otp(request: OTPRequest):
    # OTPRequest must include phone_number now
    
    code = await generate_and_save_otp(request.olb_id)
    return {"message": "OTP sent successfully"}  # do not return code in production

@router.post("/verify-otp")
async def check_otp(request: OTPVerify):
    ok, msg = await verify_otp(request.olb_id, request.code)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"message": msg}

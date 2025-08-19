from pydantic import BaseModel, Field
from typing import Optional, Literal

class StartVerificationRequest(BaseModel):
    olb_id: str = Field(min_length=8, max_length=8)

class StartVerificationResponse(BaseModel):
    session_id: str
    session_type: Literal['first_visit','returning_visit']
    current_step: str
    requires_face_recognition: bool

class NameRequest(BaseModel):
    session_id: str
    name: str

class OlbIdRequest(BaseModel):
    session_id: str
    olb_id: str
    name: Optional[str] = None

class OTPRequestSession(BaseModel):
    session_id: str

class OTPVerifySession(BaseModel):
    session_id: str
    otp: str

class FaceMatchEnrollResponse(BaseModel):
    success: bool
    next_step: Optional[str] = None
    confidence: Optional[float] = None
    message: Optional[str] = None

class BalanceViaSessionResponse(BaseModel):
    balance: float
    currency: str
    user_name: str


from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional

class UserModel(BaseModel):
    olb_id: str 
    name: str
    phone: Optional[str] = None

    face_vector: Optional[bytes] = None
    created_at: datetime = datetime.utcnow()

class OTPModel(BaseModel):
    olb_id: str
    code: str
    expires_at: datetime
    attempts: int = 0

class BalanceModel(BaseModel):
    olb_id: str
    balance: str

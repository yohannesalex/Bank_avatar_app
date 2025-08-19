from pydantic import BaseModel
from typing import Optional

class UserCreate(BaseModel):
    name: str
    olb_id: str
    balance: float
    phone_number: str

class UserResponse(BaseModel):
    name: str
    olb_id: str
    balance: float
    phone_number: str
    face_vector: Optional[bytes] = None

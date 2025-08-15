from pydantic import BaseModel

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

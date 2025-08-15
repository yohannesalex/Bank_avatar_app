from pydantic import BaseModel

class UserCreate(BaseModel):
    name: str
    olb_id: str
    balance: float

class UserResponse(BaseModel):
    name: str
    olb_id: str

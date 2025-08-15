from pydantic import BaseModel, constr

class OTPRequest(BaseModel):
    olb_id: str

class OTPVerify(BaseModel):
    olb_id: str
    code: str

from pydantic import BaseModel

class BalanceResponse(BaseModel):
    olb_id: str
    balance: str

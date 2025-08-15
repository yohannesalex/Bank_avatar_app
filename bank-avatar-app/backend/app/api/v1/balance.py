from fastapi import APIRouter
from app.schemas.balance_schema import BalanceResponse
from app.db.crud.balance import get_user_balance_by_olb_id as get_balance

router = APIRouter()

@router.get("/{olb_id}", response_model=BalanceResponse)
async def balance(olb_id: str):
    balance = await get_balance(olb_id)
    return {"olb_id": olb_id, "balance": balance}

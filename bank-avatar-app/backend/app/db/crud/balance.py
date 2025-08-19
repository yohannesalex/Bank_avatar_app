from app.db.mongo import db
from fastapi import HTTPException
async def get_user_balance_by_olb_id(olb_id: str):
    user=  await db.users.find_one({"olb_id": olb_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    balance = user.get("balance") 
    return str(balance)

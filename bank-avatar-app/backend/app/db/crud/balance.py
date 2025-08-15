from app.db.mongo import db

async def get_user_balance_by_olb_id(olb_id: str):
    user=  await db.users.find_one({"olb_id": olb_id}, {"_id": 0})
    balance = user.get("balance", "0.00") if user else "0.00"
    return str(balance)

from app.db.mongo import db
from app.schemas.user_schema import UserCreate

async def create_user(user: UserCreate):
    await db.users.insert_one(user.dict())
    return user

async def get_user_by_olb_id(olb_id: str):
    return await db.users.find_one({"olb_id": olb_id}, {"_id": 0})

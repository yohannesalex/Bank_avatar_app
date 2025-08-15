from fastapi import APIRouter, HTTPException
from app.schemas.user_schema import UserCreate, UserResponse
from app.db.crud.users import create_user as crud_create_user, get_user_by_olb_id

router = APIRouter()

@router.post("/", response_model=UserResponse)
async def create_user(user: UserCreate):
    existing = await get_user_by_olb_id(user.olb_id)
    if len(user.olb_id) != 8:
        raise HTTPException(status_code=400, detail="OLB ID must be 8 digits")
    if not user.name:
        raise HTTPException(status_code=400, detail="Name cannot be empty")
    if not user.olb_id.isdigit():
        raise HTTPException(status_code=400, detail="OLB ID must be numeric")
    if not (0 <= user.balance):
        raise HTTPException(status_code=400, detail="Balance must be a positive number")
    if not user.phone_number:
        raise HTTPException(status_code=400, detail="Phone number cannot be empty")
    if not user.phone_number.isdigit():
        raise HTTPException(status_code=400, detail="Phone number must be numeric")
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")
    created = await crud_create_user(user)
    return created

@router.get("/{olb_id}", response_model=UserResponse)
async def get_user(olb_id: str):
    user = await get_user_by_olb_id(olb_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

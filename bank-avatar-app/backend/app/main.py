from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1 import auth, face, balance, users, verification
from app.core.config import settings

app = FastAPI(
    title="Bank Avatar API",
    version="1.0.0",
    description="API backend for Brian’s Bank Avatar with Facial Recognition"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(face.router, prefix="/api/v1/face", tags=["face"])
app.include_router(balance.router, prefix="/api/v1/balance", tags=["balance"])
app.include_router(users.router, prefix="/api/v1/users", tags=["users"])
app.include_router(verification.router, prefix="/api/v1/verification", tags=["verification"])

@app.get("/")
async def root():
    return {"message": "Bank Avatar API is running"}

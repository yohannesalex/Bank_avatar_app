import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "Bank Avatar API"
    MONGO_URI: str = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    MONGO_DB: str = os.getenv("MONGO_DB", "bank_avatar")
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
    ]

    OTP_EXPIRY_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 3
    FACE_CONFIDENCE_THRESHOLD: float = 0.85

    TWILIO_SID: str = os.getenv("TWILIO_SID", "")
    TWILIO_TOKEN: str = os.getenv("TWILIO_TOKEN", "")
    TWILIO_FROM: str = os.getenv("TWILIO_FROM", "")

    ENCRYPTION_KEY: str = os.getenv("ENCRYPTION_KEY", "")

    AKOOL_BASE_URL: str = os.getenv("AKOOL_BASE_URL", "https://openapi.akool.com/api/open/v4")
    AKOOL_TOKEN: str = os.getenv("AKOOL_TOKEN", "")
    AKOOL_CLIENT_ID: str = os.getenv("AKOOL_CLIENT_ID", "")
    AKOOL_SECRET: str = os.getenv("AKOOL_SECRET", "")

settings = Settings()

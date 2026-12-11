import os
from datetime import datetime, timedelta, timezone
from fastapi import Security, HTTPException, Depends, status
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session
from dotenv import load_dotenv
from app.database import get_db
from app.models import ChatMessage

load_dotenv(override=True)

API_KEY_NAME = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

RATE_LIMIT_PER_HOUR = 20

def get_valid_api_keys() -> list[str]:
    raw_keys = os.getenv("API_KEYS", "user1_secret_key_123,user2_secret_key_456")
    return [k.strip() for k in raw_keys.split(",") if k.strip()]

def verify_api_key(api_key: str = Security(api_key_header)) -> str:
    valid_keys = get_valid_api_keys()
    if not api_key or api_key not in valid_keys:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API Key"
        )
    return api_key

def check_rate_limit(
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db)
) -> str:
    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    recent_count = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.api_key == api_key,
            ChatMessage.role == "user",
            ChatMessage.created_at >= one_hour_ago
        )
        .count()
    )

    if recent_count >= RATE_LIMIT_PER_HOUR:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": "3600"}
        )
    return api_key
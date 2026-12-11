from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict

class SessionCreate(BaseModel):
    title: Optional[str] = "New Chat"

class SessionResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class MessageCreate(BaseModel):
    content: str

class MessageResponse(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    tokens: int
    cost: float
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

class UsageResponse(BaseModel):
    api_key: str
    total_messages: int
    total_tokens: int
    total_cost_usd: float
import os
from typing import List
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from dotenv import load_dotenv

from app.database import engine, Base, get_db, SessionLocal
from app.models import ChatSession, ChatMessage
from app.schemas import (
    SessionCreate, SessionResponse, MessageCreate,
    MessageResponse, UsageResponse
)
from app.auth import verify_api_key, check_rate_limit
from app.llm import stream_chat_response, estimate_tokens, calculate_cost

load_dotenv(override=True)

Base.metadata.create_all(bind=engine)

app = FastAPI(title="AI Chat Application", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SLIDING_WINDOW_SIZE = int(os.getenv("SLIDING_WINDOW_SIZE", "10"))

@app.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db)
):
    new_session = ChatSession(title=payload.title or "New Chat", api_key=api_key)
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    return new_session

@app.get("/sessions", response_model=List[SessionResponse])
def list_sessions(
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db)
):
    return (
        db.query(ChatSession)
        .filter(ChatSession.api_key == api_key)
        .order_by(ChatSession.created_at.desc())
        .all()
    )

@app.get("/sessions/{session_id}/messages", response_model=List[MessageResponse])
def get_session_messages(
    session_id: str,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db)
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.api_key == api_key)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .all()
    )

@app.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: str,
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db)
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.api_key == api_key)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    db.delete(session)
    db.commit()
    return None

@app.post("/sessions/{session_id}/chat")
def chat_with_session(
    session_id: str,
    payload: MessageCreate,
    api_key: str = Depends(check_rate_limit),
    db: Session = Depends(get_db)
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.api_key == api_key)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    user_tokens = estimate_tokens(payload.content)
    user_cost = calculate_cost(user_tokens, 0)
    user_msg = ChatMessage(
        session_id=session_id,
        role="user",
        content=payload.content,
        tokens=user_tokens,
        cost=user_cost,
        api_key=api_key
    )
    db.add(user_msg)
    db.commit()

    if session.title == "New Chat":
        session.title = payload.content[:35] + ("..." if len(payload.content) > 35 else "")
        db.commit()

    all_messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .all()
    )
    windowed_messages = all_messages[-SLIDING_WINDOW_SIZE:]
    history_payload = [{"role": m.role, "content": m.content} for m in windowed_messages]
    prompt_tokens = sum(m.tokens for m in windowed_messages)

    def event_generator():
        full_reply = []
        try:
            for chunk in stream_chat_response(history_payload):
                full_reply.append(chunk)
                yield chunk
        except Exception:
            error_msg = "\n[Error: AI service is temporarily unavailable. Please try again later.]"
            full_reply.append(error_msg)
            yield error_msg
        finally:
            final_text = "".join(full_reply)
            if final_text.strip():
                out_tokens = estimate_tokens(final_text)
                msg_cost = calculate_cost(prompt_tokens, out_tokens)
                with SessionLocal() as stream_db:
                    assistant_msg = ChatMessage(
                        session_id=session_id,
                        role="assistant",
                        content=final_text,
                        tokens=out_tokens,
                        cost=msg_cost,
                        api_key=api_key
                    )
                    stream_db.add(assistant_msg)
                    stream_db.commit()

    return StreamingResponse(event_generator(), media_type="text/plain")

@app.get("/usage", response_model=UsageResponse)
def get_usage(
    api_key: str = Depends(verify_api_key),
    db: Session = Depends(get_db)
):
    stats = (
        db.query(
            func.count(ChatMessage.id),
            func.coalesce(func.sum(ChatMessage.tokens), 0),
            func.coalesce(func.sum(ChatMessage.cost), 0.0)
        )
        .filter(ChatMessage.api_key == api_key)
        .first()
    )
    return UsageResponse(
        api_key=api_key,
        total_messages=stats[0],
        total_tokens=int(stats[1]),
        total_cost_usd=round(float(stats[2]), 6)
    )
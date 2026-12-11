import os
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ["DATABASE_URL"] = "sqlite:///./test_chat.db"
os.environ["API_KEYS"] = "test_key_1,test_key_2"

from app.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_chat.db"
engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

@pytest.fixture(autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)

client = TestClient(app)

def test_auth_missing_and_invalid_key():
    res_missing = client.get("/sessions")
    assert res_missing.status_code == 401

    res_invalid = client.get("/sessions", headers={"X-API-Key": "wrong_key"})
    assert res_invalid.status_code == 401

def test_session_crud_and_isolation():
    h1 = {"X-API-Key": "test_key_1"}
    h2 = {"X-API-Key": "test_key_2"}

    # Create session for User 1
    s1 = client.post("/sessions", json={"title": "User 1 Chat"}, headers=h1)
    assert s1.status_code == 201
    session_id = s1.json()["id"]

    # User 2 cannot view or delete User 1's session
    res_other = client.get(f"/sessions/{session_id}/messages", headers=h2)
    assert res_other.status_code == 404

    res_del_other = client.delete(f"/sessions/{session_id}", headers=h2)
    assert res_del_other.status_code == 404

    # User 1 can list and delete own session
    list_res = client.get("/sessions", headers=h1)
    assert len(list_res.json()) == 1

    del_res = client.delete(f"/sessions/{session_id}", headers=h1)
    assert del_res.status_code == 204

@patch("app.main.stream_chat_response")
@patch("app.main.SessionLocal", TestingSessionLocal)
def test_mocked_streaming_and_usage(mock_stream):
    def fake_generator(history):
        yield "Hello "
        yield "from "
        yield "mocked AI!"

    mock_stream.side_effect = fake_generator
    h1 = {"X-API-Key": "test_key_1"}

    s = client.post("/sessions", json={"title": "Stream Test"}, headers=h1)
    sid = s.json()["id"]

    chat_res = client.post(f"/sessions/{sid}/chat", json={"content": "Hi AI"}, headers=h1)
    assert chat_res.status_code == 200
    assert chat_res.text == "Hello from mocked AI!"

    # Verify history saved
    msgs = client.get(f"/sessions/{sid}/messages", headers=h1).json()
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["content"] == "Hello from mocked AI!"

    # Verify usage endpoint
    usage = client.get("/usage", headers=h1).json()
    assert usage["total_messages"] == 2
    assert usage["total_tokens"] > 0

@patch("app.main.stream_chat_response")
@patch("app.main.SessionLocal", TestingSessionLocal)
def test_rate_limit_exceeded(mock_stream):
    mock_stream.side_effect = lambda history: iter(["OK"])
    h1 = {"X-API-Key": "test_key_1"}

    s = client.post("/sessions", json={"title": "Rate Limit Test"}, headers=h1)
    sid = s.json()["id"]

    for i in range(20):
        res = client.post(f"/sessions/{sid}/chat", json={"content": f"Msg {i+1}"}, headers=h1)
        assert res.status_code == 200

    # 21st message must return 429 with Retry-After header
    res_21 = client.post(f"/sessions/{sid}/chat", json={"content": "Msg 21"}, headers=h1)
    assert res_21.status_code == 429
    assert res_21.json() == {"detail": "Rate limit exceeded"}
    assert "Retry-After" in res_21.headers
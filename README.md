# AI Chat Application (Full Stack)

A full-stack AI chat application built with FastAPI, PostgreSQL, SQLAlchemy, and Google Gemini API featuring real-time response streaming, API key authentication, hourly rate limiting, sliding window conversation memory, and token/cost tracking.

## Architecture
- **Backend**: FastAPI with `StreamingResponse` for progressive token delivery.
- **Database**: PostgreSQL storing `sessions` and `messages` (with token usage and cost tracking).
- **Security & Rate Limiting**: Header-based `X-API-Key` authentication with session isolation and database-backed rate limiting (20 messages/hour/API key returning HTTP 429 + `Retry-After`).
- **Resilience**: `tenacity` exponential backoff retries on LLM failures and sliding window context trimming.
- **Frontend**: Vanilla HTML/CSS/JS interface supporting progressive streaming, session management, settings-based API key configuration, and a Stop Generating button.

## Setup Instructions
1. Create and activate virtual environment:
   ```bash
   python -m venv venv
   source venv/Scripts/activate
- Verified end-to-end streaming and automated tests.

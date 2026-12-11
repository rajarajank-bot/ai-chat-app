import os
import json
import httpx
from typing import List, Dict, Generator
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from dotenv import load_dotenv

load_dotenv(override=True)

INPUT_COST_PER_1M = 0.075
OUTPUT_COST_PER_1M = 0.30

def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)

def calculate_cost(input_tokens: int, output_tokens: int) -> float:
    in_cost = (input_tokens / 1_000_000) * INPUT_COST_PER_1M
    out_cost = (output_tokens / 1_000_000) * OUTPUT_COST_PER_1M
    return round(in_cost + out_cost, 6)

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=4),
    retry=retry_if_exception_type(Exception),
    reraise=True
)
def fetch_groq_chunks(history: List[Dict[str, str]]) -> List[str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("API key is missing in environment.")

    model_name = os.getenv("MODEL_NAME", "llama-3.3-70b-versatile").strip()
    messages = [
        {"role": "assistant" if msg["role"] == "assistant" else "user", "content": msg["content"]}
        for msg in history
    ]

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_name,
        "messages": messages,
        "stream": True,
    }

    chunks: List[str] = []
    with httpx.Client(timeout=60.0) as client:
        with client.stream(
            "POST",
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[len("data: "):].strip()
                if data_str == "[DONE]":
                    break
                data = json.loads(data_str)
                delta = data["choices"][0].get("delta", {})
                content = delta.get("content")
                if content:
                    chunks.append(content)
    return chunks

def stream_chat_response(history: List[Dict[str, str]]) -> Generator[str, None, None]:
    try:
        for chunk in fetch_groq_chunks(history):
            yield chunk
    except Exception as e:
        print("LLM ERROR:", repr(e))
        yield "\n[Error: AI service is temporarily unavailable. Please try again later.]"
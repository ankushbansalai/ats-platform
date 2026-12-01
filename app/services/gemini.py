import json
import time

import google.genai as genai
from google.genai.errors import ClientError, ServerError

from app.config import settings

MODEL = "gemini-3.5-flash-lite"

_client = None


def get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


def call_gemini(contents: str, schema: dict, system: str, retries: int = 4) -> dict:
    client = get_client()
    delays = [5, 10, 15, 20]
    last_exc = None

    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=contents,
                config=genai.types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=0.1,
                ),
            )
            return json.loads(response.text)
        except ServerError as exc:
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(delays[attempt])
        except ClientError as exc:
            if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                last_exc = exc
                if attempt < retries - 1:
                    time.sleep(10)
            else:
                raise

    raise last_exc

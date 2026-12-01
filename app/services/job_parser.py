import requests

from app.services.gemini import call_gemini
from app.services.prompts import JOB_SCHEMA, JOB_SYSTEM_PROMPT


def fetch_from_url(url: str) -> str:
    resp = requests.get(f"https://r.jina.ai/{url}", timeout=30)
    resp.raise_for_status()
    return resp.text


def parse_job(text: str = "", url: str = "") -> tuple[str, dict]:
    if url:
        raw = fetch_from_url(url)
    elif text:
        raw = text
    else:
        raise ValueError("Provide either text or url")

    parsed = call_gemini(raw, JOB_SCHEMA, JOB_SYSTEM_PROMPT)
    return raw, parsed

from app.services.gemini import call_gemini
from app.services.prompts import ENRICH_SCHEMA, ENRICH_SYSTEM_PROMPT


def enrich_resume(resume_text: str) -> dict:
    return call_gemini(resume_text, ENRICH_SCHEMA, ENRICH_SYSTEM_PROMPT)

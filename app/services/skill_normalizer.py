from __future__ import annotations

from typing import List

from app.services.gemini import call_gemini
from app.services.prompts import NORMALIZE_SCHEMA, NORMALIZE_SYSTEM_PROMPT


def normalize_skills(job_skills: List[str], resume_skills: List[str]) -> dict:
    contents = (
        f"Job required skills: {job_skills}\n\n"
        f"Candidate skills from resume: {resume_skills}"
    )
    return call_gemini(contents, NORMALIZE_SCHEMA, NORMALIZE_SYSTEM_PROMPT)

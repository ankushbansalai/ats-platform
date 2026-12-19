import json

from app.services.gemini import call_gemini
from app.services.prompts import ATS_SCHEMA, ATS_SYSTEM_PROMPT
from app.services.skill_normalizer import normalize_skills


def run_ats_pipeline(
    job_data: dict,
    enriched_resume: dict,
    ats_system_prompt: str = ATS_SYSTEM_PROMPT,
) -> dict:
    job_skills = job_data.get("required_skills", []) + job_data.get("nice_to_have_skills", [])
    resume_skill_names = [s["skill"] for s in enriched_resume.get("skill_recency", [])]

    normalized = normalize_skills(job_skills, resume_skill_names)

    contents = json.dumps({
        "job": job_data,
        "candidate": enriched_resume,
        "normalized_skills": normalized,
    }, indent=2)

    return call_gemini(contents, ATS_SCHEMA, ats_system_prompt)

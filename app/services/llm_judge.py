import json

from app.services.gemini import call_gemini
from app.services.prompts import JUDGE_SCHEMA, JUDGE_SYSTEM_PROMPT


def judge_ats_result(job_data: dict, resume_data: dict, ats_result: dict) -> dict:
    contents = json.dumps(
        {
            "job_posting": job_data,
            "candidate_resume": resume_data,
            "ats_analysis": ats_result,
        },
        indent=2,
    )
    return call_gemini(contents, JUDGE_SCHEMA, JUDGE_SYSTEM_PROMPT)

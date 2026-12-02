from unittest.mock import patch

from app.services.ats_scorer import run_ats_pipeline


FAKE_JOB = {
    "role": "Engineer", "seniority": "Senior",
    "required_skills": ["Python", "FastAPI"], "nice_to_have_skills": ["Docker"],
}

FAKE_ENRICHED = {
    "current_title": "Software Engineer", "career_level": "Mid",
    "total_years_experience": 4,
    "work_history": [],
    "skill_recency": [
        {"skill": "Python", "last_used_year": 2024, "recency_bucket": "current", "evidence": "Used daily"},
    ],
    "inferred_skills": ["REST APIs"],
}

FAKE_NORMALIZED = {
    "normalized_job_skills": ["Python", "FastAPI"],
    "normalized_resume_skills": ["Python"],
    "adjacent_matches": [
        {"job_skill": "FastAPI", "resume_skill": "Django", "relationship": "sibling", "partial_credit": 0.7}
    ],
}

FAKE_ATS = {
    "overall_score": 72, "verdict": "Good match",
    "skills_score": 75, "experience_score": 70, "seniority_score": 65,
    "matched_skills": [], "missing_skills": ["FastAPI"], "stale_skills": [],
    "seniority_analysis": "Mid vs Senior required",
    "experience_summary": "4 years Python dev",
    "keyword_gaps": ["microservices"], "strengths": ["Strong Python"],
    "gaps": ["No FastAPI"], "cover_letter_hints": ["Highlight Python"],
    "recommendation": "Good fit but needs FastAPI experience.",
}


def test_run_ats_pipeline_returns_score():
    with (
        patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED),
        patch("app.services.ats_scorer.call_gemini", return_value=FAKE_ATS),
    ):
        result = run_ats_pipeline(FAKE_JOB, FAKE_ENRICHED)

    assert result["overall_score"] == 72
    assert result["verdict"] == "Good match"
    assert "missing_skills" in result


def test_run_ats_pipeline_passes_normalized_to_gemini():
    captured = {}

    def fake_gemini(contents, schema, system):
        import json
        captured["contents"] = json.loads(contents)
        return FAKE_ATS

    with (
        patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED),
        patch("app.services.ats_scorer.call_gemini", side_effect=fake_gemini),
    ):
        run_ats_pipeline(FAKE_JOB, FAKE_ENRICHED)

    assert "normalized_skills" in captured["contents"]
    assert captured["contents"]["normalized_skills"] == FAKE_NORMALIZED

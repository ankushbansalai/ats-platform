from unittest.mock import call, patch

import pytest


FAKE_JOB = {
    "role": "Engineer",
    "required_skills": ["Python", "FastAPI", "Docker"],
    "nice_to_have_skills": ["Kubernetes"],
}
FAKE_RESUME = {
    "name": "Jane",
    "skill_recency": [
        {"skill": "Python", "last_used_year": 2024, "recency": "current"},
        {"skill": "FastAPI", "last_used_year": 2023, "recency": "recent"},
    ],
}
FAKE_NORMALIZED = {
    "exact_matches": ["Python"],
    "adjacent_matches": [],
    "missing_skills": ["Docker"],
    "inferred_matches": [],
}
FAKE_SCORE = {
    "overall_score": 72,
    "verdict": "Good Match",
    "skills_score": 80,
    "experience_score": 70,
    "seniority_score": 65,
    "matched_skills": [{"skill": "Python", "match_type": "exact", "recency": "current", "evidence": "Listed"}],
    "missing_skills": ["Docker"],
    "keyword_gaps": ["CI/CD"],
    "strengths": ["Strong Python"],
    "gaps": ["No Docker experience"],
    "cover_letter_hints": ["Highlight Python"],
    "recommendation": "Good candidate",
}


def test_run_ats_pipeline_returns_score():
    with patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED):
        with patch("app.services.ats_scorer.call_gemini", return_value=FAKE_SCORE):
            from app.services.ats_scorer import run_ats_pipeline
            result = run_ats_pipeline(FAKE_JOB, FAKE_RESUME)
    assert result["overall_score"] == 72
    assert result["verdict"] == "Good Match"


def test_run_ats_pipeline_passes_normalized_to_gemini():
    with patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED) as mock_norm:
        with patch("app.services.ats_scorer.call_gemini", return_value=FAKE_SCORE) as mock_gemini:
            from app.services.ats_scorer import run_ats_pipeline
            run_ats_pipeline(FAKE_JOB, FAKE_RESUME)
    gemini_input = mock_gemini.call_args[0][0]
    assert "normalized_skills" in gemini_input


def test_run_ats_pipeline_extracts_all_job_skills():
    """Both required and nice-to-have skills are passed to normalizer."""
    with patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED) as mock_norm:
        with patch("app.services.ats_scorer.call_gemini", return_value=FAKE_SCORE):
            from app.services.ats_scorer import run_ats_pipeline
            run_ats_pipeline(FAKE_JOB, FAKE_RESUME)
    job_skills_arg = mock_norm.call_args[0][0]
    assert "Python" in job_skills_arg
    assert "FastAPI" in job_skills_arg
    assert "Kubernetes" in job_skills_arg  # nice-to-have is included


def test_run_ats_pipeline_propagates_gemini_error():
    with patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED):
        with patch("app.services.ats_scorer.call_gemini", side_effect=RuntimeError("quota")):
            from app.services.ats_scorer import run_ats_pipeline
            with pytest.raises(RuntimeError):
                run_ats_pipeline(FAKE_JOB, FAKE_RESUME)


def test_run_ats_pipeline_handles_empty_skills():
    job_no_skills = {"role": "Engineer", "required_skills": [], "nice_to_have_skills": []}
    with patch("app.services.ats_scorer.normalize_skills", return_value=FAKE_NORMALIZED):
        with patch("app.services.ats_scorer.call_gemini", return_value=FAKE_SCORE):
            from app.services.ats_scorer import run_ats_pipeline
            result = run_ats_pipeline(job_no_skills, FAKE_RESUME)
    assert "overall_score" in result

from unittest.mock import patch

import pytest


FAKE_NORMALIZED = {
    "exact_matches": ["Python"],
    "adjacent_matches": [{"job_skill": "FastAPI", "resume_skill": "Flask", "similarity": 0.8}],
    "missing_skills": ["Kubernetes"],
    "inferred_matches": [],
}


def test_normalize_skills_returns_dict():
    with patch("app.services.skill_normalizer.call_gemini", return_value=FAKE_NORMALIZED):
        from app.services.skill_normalizer import normalize_skills
        result = normalize_skills(["Python", "FastAPI", "Kubernetes"], ["Python", "Flask"])
    assert isinstance(result, dict)


def test_normalize_skills_passes_skills_to_gemini():
    with patch("app.services.skill_normalizer.call_gemini", return_value=FAKE_NORMALIZED) as mock_gemini:
        from app.services.skill_normalizer import normalize_skills
        normalize_skills(["Python", "Docker"], ["Python", "Podman"])
    call_args = mock_gemini.call_args[0][0]
    assert "Python" in call_args
    assert "Docker" in call_args


def test_normalize_empty_job_skills():
    with patch("app.services.skill_normalizer.call_gemini", return_value=FAKE_NORMALIZED):
        from app.services.skill_normalizer import normalize_skills
        result = normalize_skills([], ["Python"])
    assert isinstance(result, dict)


def test_normalize_skills_propagates_gemini_error():
    with patch("app.services.skill_normalizer.call_gemini", side_effect=RuntimeError("quota")):
        from app.services.skill_normalizer import normalize_skills
        with pytest.raises(RuntimeError):
            normalize_skills(["Python"], ["Python"])

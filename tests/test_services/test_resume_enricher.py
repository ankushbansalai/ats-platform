from unittest.mock import patch

import pytest


FAKE_ENRICHED = {
    "name": "Jane Doe",
    "total_years_experience": 5,
    "current_title": "Software Engineer",
    "skill_recency": [{"skill": "Python", "last_used_year": 2024, "recency": "current"}],
    "education": [{"degree": "BS CS", "institution": "MIT", "year": 2019}],
    "summary": "Experienced Python engineer.",
}


def test_enrich_resume_returns_dict():
    with patch("app.services.resume_enricher.call_gemini", return_value=FAKE_ENRICHED):
        from app.services.resume_enricher import enrich_resume
        result = enrich_resume("some resume text")
    assert isinstance(result, dict)


def test_enrich_resume_passes_text_to_gemini():
    with patch("app.services.resume_enricher.call_gemini", return_value=FAKE_ENRICHED) as mock_gemini:
        from app.services.resume_enricher import enrich_resume
        enrich_resume("my specific resume text")
    call_args = mock_gemini.call_args
    assert "my specific resume text" in call_args[0][0]


def test_enrich_resume_has_expected_keys():
    with patch("app.services.resume_enricher.call_gemini", return_value=FAKE_ENRICHED):
        from app.services.resume_enricher import enrich_resume
        result = enrich_resume("resume")
    for key in ("name", "total_years_experience", "current_title", "skill_recency"):
        assert key in result, f"Missing key: {key}"


def test_enrich_resume_propagates_gemini_error():
    with patch("app.services.resume_enricher.call_gemini", side_effect=RuntimeError("Gemini down")):
        from app.services.resume_enricher import enrich_resume
        with pytest.raises(RuntimeError, match="Gemini down"):
            enrich_resume("resume text")

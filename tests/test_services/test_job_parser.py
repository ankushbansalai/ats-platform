from unittest.mock import patch

import pytest

from app.services.job_parser import parse_job


FAKE_PARSED = {
    "role": "Engineer", "company": "Acme", "location": "Remote",
    "salary_range": None, "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python", "FastAPI"], "nice_to_have_skills": ["Docker"],
    "summary": "Build APIs",
}


def test_parse_job_from_text():
    with patch("app.services.job_parser.call_gemini", return_value=FAKE_PARSED):
        raw, parsed = parse_job(text="We are looking for an engineer...")
    assert raw == "We are looking for an engineer..."
    assert parsed["role"] == "Engineer"
    assert "Python" in parsed["required_skills"]


def test_parse_job_from_url():
    with (
        patch("app.services.job_parser.fetch_from_url", return_value="fetched text"),
        patch("app.services.job_parser.call_gemini", return_value=FAKE_PARSED),
    ):
        raw, parsed = parse_job(url="https://example.com/job/123")
    assert raw == "fetched text"
    assert parsed["company"] == "Acme"


def test_parse_job_requires_input():
    with pytest.raises(ValueError, match="Provide either"):
        parse_job()


def test_parsed_job_has_required_keys():
    with patch("app.services.job_parser.call_gemini", return_value=FAKE_PARSED):
        _, parsed = parse_job(text="job text")
    for key in ("role", "company", "seniority", "remote_policy", "required_skills"):
        assert key in parsed

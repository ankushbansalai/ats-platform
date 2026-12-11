from unittest.mock import patch

import pytest

FAKE_ENRICHED = {
    "name": "Jane Doe",
    "total_years_experience": 5,
    "current_title": "Software Engineer",
    "skill_recency": [{"skill": "Python", "last_used_year": 2024, "recency": "current"}],
    "education": [],
    "summary": "Experienced engineer.",
}


async def _token(client, email):
    r = await client.post("/auth/register", json={"email": email, "password": "secret"})
    return r.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ── POST /resumes ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_upload_resume_text(client):
    token = await _token(client, "resume1@example.com")
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        r = await client.post(
            "/resumes",
            data={"text": "Experienced Python developer with 5 years of experience."},
            headers=_auth(token),
        )
    assert r.status_code == 201
    assert "id" in r.json()
    assert r.json()["enriched_data"]["name"] == "Jane Doe"


@pytest.mark.asyncio
async def test_upload_resume_requires_input(client):
    token = await _token(client, "resume2@example.com")
    r = await client.post("/resumes", data={}, headers=_auth(token))
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_upload_resume_gemini_failure_returns_502(client):
    token = await _token(client, "resume3@example.com")
    with patch("app.routers.resumes.enrich_resume", side_effect=RuntimeError("Gemini down")):
        r = await client.post(
            "/resumes",
            data={"text": "some resume text"},
            headers=_auth(token),
        )
    assert r.status_code == 502
    assert "Failed to enrich" in r.json()["detail"]


@pytest.mark.asyncio
async def test_upload_resume_pdf(client):
    """PDF upload path: bytes are read and text extracted."""
    token = await _token(client, "resume4@example.com")
    fake_pdf = b"%PDF-1.4 fake pdf bytes"
    with patch("app.routers.resumes._extract_pdf_text", return_value="Extracted resume text"):
        with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
            r = await client.post(
                "/resumes",
                files={"file": ("resume.pdf", fake_pdf, "application/pdf")},
                headers=_auth(token),
            )
    assert r.status_code == 201


@pytest.mark.asyncio
async def test_upload_resume_empty_text_after_extraction(client):
    """PDF that extracts to empty text returns 422."""
    token = await _token(client, "resume5@example.com")
    with patch("app.routers.resumes._extract_pdf_text", return_value="   "):
        r = await client.post(
            "/resumes",
            files={"file": ("blank.pdf", b"%PDF blank", "application/pdf")},
            headers=_auth(token),
        )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_upload_resume_response_has_required_fields(client):
    token = await _token(client, "resume6@example.com")
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        r = await client.post("/resumes", data={"text": "resume text"}, headers=_auth(token))
    data = r.json()
    for field in ("id", "enriched_data", "created_at"):
        assert field in data, f"Missing field: {field}"


# ── GET /resumes/{id} ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_resume_not_found(client):
    token = await _token(client, "resume7@example.com")
    r = await client.get("/resumes/00000000-0000-0000-0000-000000000000", headers=_auth(token))
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_resume_success(client):
    token = await _token(client, "resume8@example.com")
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        create_r = await client.post("/resumes", data={"text": "Python dev"}, headers=_auth(token))
    resume_id = create_r.json()["id"]
    r = await client.get(f"/resumes/{resume_id}", headers=_auth(token))
    assert r.status_code == 200
    assert r.json()["id"] == resume_id


@pytest.mark.asyncio
async def test_resume_isolated_by_user(client):
    """User B cannot access User A's resume."""
    token_a = await _token(client, "resume9a@example.com")
    token_b = await _token(client, "resume9b@example.com")
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        create_r = await client.post("/resumes", data={"text": "some resume"}, headers=_auth(token_a))
    resume_id = create_r.json()["id"]
    r = await client.get(f"/resumes/{resume_id}", headers=_auth(token_b))
    assert r.status_code == 404

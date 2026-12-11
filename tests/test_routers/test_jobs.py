from unittest.mock import patch

import pytest


# ── helpers ──────────────────────────────────────────────────────────────────

FAKE_JOB = {
    "role": "Engineer", "company": "Acme", "location": "Remote",
    "salary_range": None, "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python", "FastAPI"], "nice_to_have_skills": ["Docker"],
    "summary": "Build things",
}


async def _token(client, email):
    r = await client.post("/auth/register", json={"email": email, "password": "secret"})
    return r.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# ── POST /jobs ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_job_text(client):
    token = await _token(client, "jobs1@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("raw text", FAKE_JOB)):
        r = await client.post("/jobs", json={"text": "some job text"}, headers=_auth(token))
    assert r.status_code == 201
    data = r.json()
    assert data["parsed_data"]["role"] == "Engineer"
    assert data["parsed_data"]["company"] == "Acme"


@pytest.mark.asyncio
async def test_create_job_url(client):
    token = await _token(client, "jobs2@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("fetched text", FAKE_JOB)):
        r = await client.post(
            "/jobs",
            json={"text": "", "url": "https://example.com/job/123"},
            headers=_auth(token),
        )
    assert r.status_code == 201
    assert r.json()["source_url"] == "https://example.com/job/123"


@pytest.mark.asyncio
async def test_create_job_requires_text_or_url(client):
    token = await _token(client, "jobs3@example.com")
    r = await client.post("/jobs", json={"text": "", "url": ""}, headers=_auth(token))
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_create_job_gemini_failure_returns_502(client):
    token = await _token(client, "jobs4@example.com")
    with patch("app.routers.jobs.parse_job", side_effect=RuntimeError("Gemini 503")):
        r = await client.post("/jobs", json={"text": "job text"}, headers=_auth(token))
    assert r.status_code == 502
    assert "Failed to parse" in r.json()["detail"]


@pytest.mark.asyncio
async def test_create_job_response_has_required_fields(client):
    token = await _token(client, "jobs5@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        r = await client.post("/jobs", json={"text": "job"}, headers=_auth(token))
    data = r.json()
    for field in ("id", "parsed_data", "created_at"):
        assert field in data, f"Missing field: {field}"


# ── GET /jobs/{id} ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_job_not_found(client):
    token = await _token(client, "jobs6@example.com")
    r = await client.get("/jobs/00000000-0000-0000-0000-000000000000", headers=_auth(token))
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_job_success(client):
    token = await _token(client, "jobs7@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        create_r = await client.post("/jobs", json={"text": "job"}, headers=_auth(token))
    job_id = create_r.json()["id"]
    r = await client.get(f"/jobs/{job_id}", headers=_auth(token))
    assert r.status_code == 200
    assert r.json()["id"] == job_id


@pytest.mark.asyncio
async def test_job_isolated_by_user(client):
    """User B cannot access User A's job."""
    token_a = await _token(client, "jobs8a@example.com")
    token_b = await _token(client, "jobs8b@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        create_r = await client.post("/jobs", json={"text": "job"}, headers=_auth(token_a))
    job_id = create_r.json()["id"]
    r = await client.get(f"/jobs/{job_id}", headers=_auth(token_b))
    assert r.status_code == 404

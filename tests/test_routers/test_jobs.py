from unittest.mock import patch

import pytest


async def _register_and_token(client, email="jobs@example.com"):
    r = await client.post("/auth/register", json={"email": email, "password": "secret"})
    return r.json()["access_token"]


FAKE_JOB = {
    "role": "Engineer", "company": "Acme", "location": "Remote",
    "salary_range": None, "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python"], "nice_to_have_skills": [], "summary": "Build things",
}


@pytest.mark.asyncio
async def test_create_job_text(client):
    token = await _register_and_token(client, "jobs1@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("raw text", FAKE_JOB)):
        r = await client.post(
            "/jobs",
            json={"text": "some job text"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 201
    data = r.json()
    assert data["parsed_data"]["role"] == "Engineer"


@pytest.mark.asyncio
async def test_create_job_requires_text_or_url(client):
    token = await _register_and_token(client, "jobs2@example.com")
    r = await client.post(
        "/jobs",
        json={"text": "", "url": ""},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_get_job_not_found(client):
    token = await _register_and_token(client, "jobs3@example.com")
    r = await client.get(
        "/jobs/00000000-0000-0000-0000-000000000000",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_job_success(client):
    token = await _register_and_token(client, "jobs4@example.com")
    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        create_r = await client.post(
            "/jobs", json={"text": "job"}, headers={"Authorization": f"Bearer {token}"}
        )
    job_id = create_r.json()["id"]
    r = await client.get(f"/jobs/{job_id}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["id"] == job_id

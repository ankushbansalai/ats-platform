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


async def _register_and_token(client, email):
    r = await client.post("/auth/register", json={"email": email, "password": "secret"})
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_upload_resume_text(client):
    token = await _register_and_token(client, "resume1@example.com")
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        r = await client.post(
            "/resumes",
            data={"text": "Experienced Python developer with 5 years of experience."},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 201
    data = r.json()
    assert "id" in data
    assert data["enriched_data"]["name"] == "Jane Doe"


@pytest.mark.asyncio
async def test_upload_resume_requires_input(client):
    token = await _register_and_token(client, "resume2@example.com")
    r = await client.post(
        "/resumes",
        data={},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_get_resume_not_found(client):
    token = await _register_and_token(client, "resume3@example.com")
    r = await client.get(
        "/resumes/00000000-0000-0000-0000-000000000000",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_resume_success(client):
    token = await _register_and_token(client, "resume4@example.com")
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        create_r = await client.post(
            "/resumes",
            data={"text": "Python dev with 5 years exp"},
            headers={"Authorization": f"Bearer {token}"},
        )
    resume_id = create_r.json()["id"]
    r = await client.get(f"/resumes/{resume_id}", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["id"] == resume_id


@pytest.mark.asyncio
async def test_resume_isolated_by_user(client):
    """A user cannot access another user's resume."""
    token_a = await _register_and_token(client, "resume5a@example.com")
    token_b = await _register_and_token(client, "resume5b@example.com")

    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICHED):
        create_r = await client.post(
            "/resumes",
            data={"text": "some resume"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
    resume_id = create_r.json()["id"]

    r = await client.get(f"/resumes/{resume_id}", headers={"Authorization": f"Bearer {token_b}"})
    assert r.status_code == 404

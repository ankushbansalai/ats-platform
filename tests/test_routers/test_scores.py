from unittest.mock import patch

import pytest


async def _setup(client, email_suffix=""):
    token_r = await client.post(
        "/auth/register",
        json={"email": f"scores{email_suffix}@example.com", "password": "secret"},
    )
    token = token_r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    fake_job = {
        "role": "Eng", "company": "Co", "location": "Remote", "salary_range": None,
        "seniority": "Mid", "remote_policy": "Remote",
        "required_skills": ["Python"], "nice_to_have_skills": [], "summary": "x",
    }
    with patch("app.routers.jobs.parse_job", return_value=("raw", fake_job)):
        job_r = await client.post("/jobs", json={"text": "job"}, headers=headers)
    job_id = job_r.json()["id"]

    fake_enrich = {
        "current_title": "Engineer", "career_level": "Mid", "total_years_experience": 3,
        "work_history": [], "skill_recency": [], "inferred_skills": [],
    }
    with patch("app.routers.resumes.enrich_resume", return_value=fake_enrich):
        resume_r = await client.post("/resumes", data={"text": "resume text"}, headers=headers)
    resume_id = resume_r.json()["id"]

    return headers, job_id, resume_id


@pytest.mark.asyncio
async def test_create_score_enqueues(client):
    headers, job_id, resume_id = await _setup(client, "1")
    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "celery-task-id"
        r = await client.post(
            "/scores", json={"job_id": job_id, "resume_id": resume_id}, headers=headers
        )
    assert r.status_code == 202
    data = r.json()
    assert data["status"] == "pending"
    mock_task.delay.assert_called_once()


@pytest.mark.asyncio
async def test_get_score_not_found(client):
    headers, _, _ = await _setup(client, "2")
    r = await client.get(
        "/scores/00000000-0000-0000-0000-000000000000", headers=headers
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_score_requires_valid_job(client):
    headers, _, resume_id = await _setup(client, "3")
    r = await client.post(
        "/scores",
        json={"job_id": "00000000-0000-0000-0000-000000000000", "resume_id": resume_id},
        headers=headers,
    )
    assert r.status_code == 404

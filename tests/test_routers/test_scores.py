from unittest.mock import patch

import pytest


# ── helpers ──────────────────────────────────────────────────────────────────

FAKE_JOB = {
    "role": "Eng", "company": "Co", "location": "Remote", "salary_range": None,
    "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python"], "nice_to_have_skills": [], "summary": "x",
}
FAKE_ENRICH = {
    "current_title": "Engineer", "career_level": "Mid", "total_years_experience": 3,
    "work_history": [], "skill_recency": [], "inferred_skills": [],
}


async def _setup(client, email_suffix=""):
    r = await client.post(
        "/auth/register",
        json={"email": f"scores{email_suffix}@example.com", "password": "secret"},
    )
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        job_r = await client.post("/jobs", json={"text": "job"}, headers=headers)
    job_id = job_r.json()["id"]

    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICH):
        resume_r = await client.post("/resumes", data={"text": "resume text"}, headers=headers)
    resume_id = resume_r.json()["id"]

    return headers, job_id, resume_id


# ── POST /scores ──────────────────────────────────────────────────────────────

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
async def test_create_score_initial_status_is_pending(client):
    headers, job_id, resume_id = await _setup(client, "2")
    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-id"
        r = await client.post(
            "/scores", json={"job_id": job_id, "resume_id": resume_id}, headers=headers
        )
    assert r.json()["status"] == "pending"
    assert r.json()["result"] is None
    assert r.json()["completed_at"] is None


@pytest.mark.asyncio
async def test_create_score_requires_valid_job(client):
    headers, _, resume_id = await _setup(client, "3")
    r = await client.post(
        "/scores",
        json={"job_id": "00000000-0000-0000-0000-000000000000", "resume_id": resume_id},
        headers=headers,
    )
    assert r.status_code == 404
    assert "Job not found" in r.json()["detail"]


@pytest.mark.asyncio
async def test_create_score_requires_valid_resume(client):
    headers, job_id, _ = await _setup(client, "4")
    r = await client.post(
        "/scores",
        json={"job_id": job_id, "resume_id": "00000000-0000-0000-0000-000000000000"},
        headers=headers,
    )
    assert r.status_code == 404
    assert "Resume not found" in r.json()["detail"]


@pytest.mark.asyncio
async def test_score_cannot_use_other_users_job(client):
    """User B cannot score using User A's job."""
    headers_a, job_id_a, _ = await _setup(client, "5a")
    headers_b, _, resume_id_b = await _setup(client, "5b")
    r = await client.post(
        "/scores",
        json={"job_id": job_id_a, "resume_id": resume_id_b},
        headers=headers_b,
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_score_cannot_use_other_users_resume(client):
    """User B cannot score using User A's resume."""
    headers_a, _, resume_id_a = await _setup(client, "6a")
    headers_b, job_id_b, _ = await _setup(client, "6b")
    r = await client.post(
        "/scores",
        json={"job_id": job_id_b, "resume_id": resume_id_a},
        headers=headers_b,
    )
    assert r.status_code == 404


# ── GET /scores/{id} ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_score_not_found(client):
    headers, _, _ = await _setup(client, "7")
    r = await client.get("/scores/00000000-0000-0000-0000-000000000000", headers=headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_score_success(client):
    headers, job_id, resume_id = await _setup(client, "8")
    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-99"
        create_r = await client.post(
            "/scores", json={"job_id": job_id, "resume_id": resume_id}, headers=headers
        )
    score_id = create_r.json()["id"]
    r = await client.get(f"/scores/{score_id}", headers=headers)
    assert r.status_code == 200
    assert r.json()["id"] == score_id


@pytest.mark.asyncio
async def test_score_isolated_by_user(client):
    """User B cannot read User A's score."""
    headers_a, job_id_a, resume_id_a = await _setup(client, "9a")
    headers_b, _, _ = await _setup(client, "9b")
    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-x"
        create_r = await client.post(
            "/scores", json={"job_id": job_id_a, "resume_id": resume_id_a}, headers=headers_a
        )
    score_id = create_r.json()["id"]
    r = await client.get(f"/scores/{score_id}", headers=headers_b)
    assert r.status_code == 404

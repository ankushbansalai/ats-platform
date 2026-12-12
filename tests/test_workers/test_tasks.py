"""Tests for the Celery pipeline task (_run_pipeline async helper).

We patch AsyncSessionLocal to use the SQLite test DB so we can verify
that Score status transitions happen correctly without needing Redis or
a real Celery worker.
"""
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.score import ScoreStatus


FAKE_JOB = {
    "role": "Eng", "company": "Co", "location": "Remote", "salary_range": None,
    "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python"], "nice_to_have_skills": [], "summary": "x",
}
FAKE_ENRICH = {
    "current_title": "Engineer", "career_level": "Mid", "total_years_experience": 3,
    "work_history": [], "skill_recency": [], "inferred_skills": [],
}
FAKE_SCORE_RESULT = {
    "overall_score": 85, "verdict": "Strong Match",
    "skills_score": 90, "experience_score": 80, "seniority_score": 85,
    "matched_skills": [], "missing_skills": [], "keyword_gaps": [],
    "strengths": [], "gaps": [], "cover_letter_hints": [], "recommendation": "Hire",
}


@pytest_asyncio.fixture
def patched_session(engine):
    """Yield a context manager that patches tasks.AsyncSessionLocal to use the test DB."""
    TestSession = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    with patch("app.workers.tasks.AsyncSessionLocal", TestSession):
        yield TestSession


async def _create_score(client, email_suffix) -> tuple[str, str]:
    """Register user, create job + resume + score, return (headers, score_id)."""
    r = await client.post(
        "/auth/register",
        json={"email": f"worker{email_suffix}@example.com", "password": "secret"},
    )
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        job_r = await client.post("/jobs", json={"text": "job"}, headers=headers)
    job_id = job_r.json()["id"]

    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICH):
        resume_r = await client.post("/resumes", data={"text": "resume"}, headers=headers)
    resume_id = resume_r.json()["id"]

    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-id"
        score_r = await client.post(
            "/scores", json={"job_id": job_id, "resume_id": resume_id}, headers=headers
        )
    return headers, score_r.json()["id"]


# ── pipeline success ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pipeline_sets_completed_status(client, patched_session):
    headers, score_id = await _create_score(client, "1")
    with patch("app.workers.tasks.run_ats_pipeline", return_value=FAKE_SCORE_RESULT):
        from app.workers.tasks import _run_pipeline
        await _run_pipeline(score_id)
    r = await client.get(f"/scores/{score_id}", headers=headers)
    assert r.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_pipeline_stores_result(client, patched_session):
    headers, score_id = await _create_score(client, "2")
    with patch("app.workers.tasks.run_ats_pipeline", return_value=FAKE_SCORE_RESULT):
        from app.workers.tasks import _run_pipeline
        await _run_pipeline(score_id)
    r = await client.get(f"/scores/{score_id}", headers=headers)
    data = r.json()
    assert data["status"] == "completed"
    assert data["result"]["overall_score"] == 85
    assert data["completed_at"] is not None


# ── pipeline failure ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pipeline_sets_failed_status_on_error(client, patched_session):
    headers, score_id = await _create_score(client, "3")
    with patch("app.workers.tasks.run_ats_pipeline", side_effect=RuntimeError("Gemini down")):
        from app.workers.tasks import _run_pipeline
        await _run_pipeline(score_id)
    r = await client.get(f"/scores/{score_id}", headers=headers)
    assert r.json()["status"] == "failed"


@pytest.mark.asyncio
async def test_pipeline_stores_error_message_on_failure(client, patched_session):
    headers, score_id = await _create_score(client, "4")
    with patch("app.workers.tasks.run_ats_pipeline", side_effect=RuntimeError("quota exceeded")):
        from app.workers.tasks import _run_pipeline
        await _run_pipeline(score_id)
    # Fetch directly via DB to check error_message (not exposed in ScoreResponse)
    from sqlalchemy import select
    import uuid
    from app.models.score import Score
    TestSession = async_sessionmaker(patched_session.kw["bind"], class_=AsyncSession, expire_on_commit=False)
    async with TestSession() as db:
        result = await db.execute(select(Score).where(Score.id == uuid.UUID(score_id)))
        score = result.scalar_one()
    assert score.error_message == "quota exceeded"
    assert score.status == ScoreStatus.failed


# ── edge cases ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pipeline_gracefully_handles_missing_score(patched_session):
    """If score_id doesn't exist in DB, pipeline exits without raising."""
    from app.workers.tasks import _run_pipeline
    await _run_pipeline("00000000-0000-0000-0000-000000000000")

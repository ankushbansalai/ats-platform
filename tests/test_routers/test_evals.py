"""Tests for evals router: judge, eval results, feedback, summary."""
from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio

from app.models.eval_result import EvalResult
from app.models.score import Score, ScoreStatus


# ── shared fixtures and helpers ───────────────────────────────────────────────

FAKE_JOB = {
    "role": "Eng", "company": "Co", "location": "Remote", "salary_range": None,
    "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python"], "nice_to_have_skills": [], "summary": "x",
}
FAKE_ENRICH = {
    "current_title": "Engineer", "career_level": "Mid", "total_years_experience": 3,
    "work_history": [], "skill_recency": [], "inferred_skills": [],
}
FAKE_ATS_RESULT = {
    "overall_score": 85, "verdict": "Strong match",
    "skills_score": 90, "experience_score": 80, "seniority_score": 85,
    "matched_skills": [], "missing_skills": [], "stale_skills": [],
    "keyword_gaps": [], "strengths": [], "gaps": [],
    "cover_letter_hints": [], "recommendation": "Hire",
    "seniority_analysis": "Good", "experience_summary": "Strong",
}
FAKE_JUDGE_VERDICT = {
    "is_accurate": True,
    "score_assessment": "correct",
    "confidence": 0.9,
    "matched_skills_verified": True,
    "reasoning": "Score is consistent with candidate profile.",
    "suggested_score_range": {"min": 80, "max": 92},
}


async def _setup_user(client, suffix: str):
    r = await client.post(
        "/auth/register",
        json={"email": f"evals{suffix}@example.com", "password": "secret"},
    )
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _create_completed_score(client, db_session, suffix: str):
    """Register user, create job+resume+score, mark score as completed via DB."""
    headers = await _setup_user(client, suffix)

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
    score_id = score_r.json()["id"]

    # Mark score as completed directly in DB
    from sqlalchemy import select
    result = await db_session.execute(select(Score).where(Score.id == uuid.UUID(score_id)))
    score = result.scalar_one()
    score.status = ScoreStatus.completed
    score.result = FAKE_ATS_RESULT
    await db_session.commit()

    return headers, score_id


async def _insert_eval_result(db_session, score_id: str) -> str:
    """Insert a canned EvalResult for the given score, return its id."""
    eval_result = EvalResult(
        score_id=uuid.UUID(score_id),
        is_accurate=True,
        score_assessment="correct",
        confidence=0.9,
        matched_skills_verified=True,
        reasoning="Score is consistent with candidate profile.",
        suggested_score_min=80,
        suggested_score_max=92,
        judge_model="gemini-3.5-flash-lite",
    )
    db_session.add(eval_result)
    await db_session.commit()
    await db_session.refresh(eval_result)
    return str(eval_result.id)


# ── POST /scores/{id}/judge ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_trigger_judge_returns_202(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "j1")
    with patch("app.workers.tasks.run_judge_task") as mock_task:
        mock_task.delay.return_value = None
        r = await client.post(f"/scores/{score_id}/judge", headers=headers)
    assert r.status_code == 202
    data = r.json()
    assert data["status"] == "queued"
    assert data["score_id"] == score_id
    mock_task.delay.assert_called_once_with(score_id)


@pytest.mark.asyncio
async def test_trigger_judge_requires_completed_score(client, db_session):
    """Cannot judge a pending score."""
    headers = await _setup_user(client, "j2")
    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        job_r = await client.post("/jobs", json={"text": "job"}, headers=headers)
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICH):
        resume_r = await client.post("/resumes", data={"text": "resume"}, headers=headers)
    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-id"
        score_r = await client.post(
            "/scores",
            json={"job_id": job_r.json()["id"], "resume_id": resume_r.json()["id"]},
            headers=headers,
        )
    score_id = score_r.json()["id"]
    r = await client.post(f"/scores/{score_id}/judge", headers=headers)
    assert r.status_code == 422
    assert "completed" in r.json()["detail"]


@pytest.mark.asyncio
async def test_trigger_judge_requires_ownership(client, db_session):
    """User B cannot judge User A's score."""
    headers_a, score_id = await _create_completed_score(client, db_session, "j3a")
    headers_b = await _setup_user(client, "j3b")
    r = await client.post(f"/scores/{score_id}/judge", headers=headers_b)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_trigger_judge_nonexistent_score(client):
    headers = await _setup_user(client, "j4")
    r = await client.post("/scores/00000000-0000-0000-0000-000000000000/judge", headers=headers)
    assert r.status_code == 404


# ── GET /scores/{id}/eval ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_eval_returns_latest(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "e1")
    await _insert_eval_result(db_session, score_id)
    r = await client.get(f"/scores/{score_id}/eval", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["score_id"] == score_id
    assert data["is_accurate"] is True
    assert data["score_assessment"] == "correct"
    assert 0.0 <= data["confidence"] <= 1.0
    assert data["suggested_score_min"] == 80
    assert data["suggested_score_max"] == 92


@pytest.mark.asyncio
async def test_get_eval_404_when_no_eval(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "e2")
    r = await client.get(f"/scores/{score_id}/eval", headers=headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_eval_requires_ownership(client, db_session):
    headers_a, score_id = await _create_completed_score(client, db_session, "e3a")
    await _insert_eval_result(db_session, score_id)
    headers_b = await _setup_user(client, "e3b")
    r = await client.get(f"/scores/{score_id}/eval", headers=headers_b)
    assert r.status_code == 404


# ── POST /scores/{id}/feedback ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_submit_feedback_thumbs_up(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "f1")
    r = await client.post(
        f"/scores/{score_id}/feedback",
        json={"is_positive": True},
        headers=headers,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["score_id"] == score_id
    assert data["is_positive"] is True


@pytest.mark.asyncio
async def test_submit_feedback_thumbs_down(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "f2")
    r = await client.post(
        f"/scores/{score_id}/feedback",
        json={"is_positive": False},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["is_positive"] is False


@pytest.mark.asyncio
async def test_feedback_upserts_on_duplicate(client, db_session):
    """Submitting feedback twice updates the existing row (no unique-constraint error)."""
    headers, score_id = await _create_completed_score(client, db_session, "f3")
    await client.post(f"/scores/{score_id}/feedback", json={"is_positive": True}, headers=headers)
    r = await client.post(f"/scores/{score_id}/feedback", json={"is_positive": False}, headers=headers)
    assert r.status_code == 200
    assert r.json()["is_positive"] is False


@pytest.mark.asyncio
async def test_feedback_requires_ownership(client, db_session):
    headers_a, score_id = await _create_completed_score(client, db_session, "f4a")
    headers_b = await _setup_user(client, "f4b")
    r = await client.post(
        f"/scores/{score_id}/feedback",
        json={"is_positive": True},
        headers=headers_b,
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_feedback_nonexistent_score(client):
    headers = await _setup_user(client, "f5")
    r = await client.post(
        "/scores/00000000-0000-0000-0000-000000000000/feedback",
        json={"is_positive": True},
        headers=headers,
    )
    assert r.status_code == 404


# ── GET /evals/summary ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_summary_returns_correct_structure(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "s1")
    r = await client.get("/evals/summary", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert "total_scores" in data
    assert "total_evals" in data
    assert "avg_judge_confidence" in data
    assert "accuracy_rate" in data
    assert "thumbs_up" in data
    assert "thumbs_down" in data


@pytest.mark.asyncio
async def test_summary_counts_evals_and_feedback(client, db_session):
    headers, score_id = await _create_completed_score(client, db_session, "s2")
    await _insert_eval_result(db_session, score_id)
    await client.post(f"/scores/{score_id}/feedback", json={"is_positive": True}, headers=headers)

    r = await client.get("/evals/summary", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["total_evals"] >= 1
    assert data["thumbs_up"] >= 1
    assert data["thumbs_down"] == 0
    assert data["accuracy_rate"] > 0


@pytest.mark.asyncio
async def test_summary_requires_auth(client):
    r = await client.get("/evals/summary")
    assert r.status_code == 401

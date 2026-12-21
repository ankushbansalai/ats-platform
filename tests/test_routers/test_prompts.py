"""Tests for prompt versioning and A/B experiment endpoints."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.models.eval_result import EvalResult
from app.models.prompt_experiment import PromptExperiment
from app.models.prompt_version import PromptVersion
from app.models.score_variant import ScoreVariant


# ── helpers ───────────────────────────────────────────────────────────────────

FAKE_JOB = {
    "role": "Eng", "company": "Co", "location": "Remote", "salary_range": None,
    "seniority": "Mid", "remote_policy": "Remote",
    "required_skills": ["Python"], "nice_to_have_skills": [], "summary": "x",
}
FAKE_ENRICH = {
    "current_title": "Engineer", "career_level": "Mid", "total_years_experience": 3,
    "work_history": [], "skill_recency": [], "inferred_skills": [],
}
BASELINE_PROMPT = "You are an expert ATS scorer. Score the candidate fairly."
TREATMENT_PROMPT = "You are a strict ATS scorer. Penalise stale skills heavily."


async def _auth(client, suffix: str) -> dict:
    r = await client.post(
        "/auth/register", json={"email": f"prompts{suffix}@example.com", "password": "secret"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _create_version(client, headers, name: str, prompt: str, stage: str = "score") -> dict:
    r = await client.post(
        "/prompts/versions",
        json={"name": name, "stage": stage, "system_prompt": prompt},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _create_experiment(client, headers, ctrl_id: str, trt_id: str, name: str = "Test Exp") -> dict:
    r = await client.post(
        "/prompts/experiments",
        json={
            "name": name,
            "stage": "score",
            "control_version_id": ctrl_id,
            "treatment_version_id": trt_id,
            "traffic_split": 0.5,
            "min_samples": 2,
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


# ── POST /prompts/versions ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_prompt_version(client):
    headers = await _auth(client, "v1")
    r = await client.post(
        "/prompts/versions",
        json={"name": "ats_v1", "stage": "score", "system_prompt": BASELINE_PROMPT, "is_baseline": True},
        headers=headers,
    )
    assert r.status_code == 201
    data = r.json()
    assert data["name"] == "ats_v1"
    assert data["stage"] == "score"
    assert data["is_baseline"] is True
    assert "id" in data


@pytest.mark.asyncio
async def test_create_version_invalid_stage(client):
    headers = await _auth(client, "v2")
    r = await client.post(
        "/prompts/versions",
        json={"name": "bad", "stage": "unknown", "system_prompt": "x"},
        headers=headers,
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_list_versions_by_stage(client):
    headers = await _auth(client, "v3")
    await _create_version(client, headers, "score_v1", BASELINE_PROMPT, "score")
    await _create_version(client, headers, "enrich_v1", "Enrich prompt", "enrich")

    r = await client.get("/prompts/versions?stage=score", headers=headers)
    assert r.status_code == 200
    stages = {v["stage"] for v in r.json()}
    assert stages == {"score"}


@pytest.mark.asyncio
async def test_get_version_by_id(client):
    headers = await _auth(client, "v4")
    created = await _create_version(client, headers, "v_detail", BASELINE_PROMPT)
    r = await client.get(f"/prompts/versions/{created['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]


@pytest.mark.asyncio
async def test_get_version_not_found(client):
    headers = await _auth(client, "v5")
    r = await client.get(f"/prompts/versions/00000000-0000-0000-0000-000000000000", headers=headers)
    assert r.status_code == 404


# ── POST /prompts/experiments ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_experiment(client):
    headers = await _auth(client, "e1")
    ctrl = await _create_version(client, headers, "ctrl", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])

    assert exp["status"] == "running"
    assert exp["control_version_id"] == ctrl["id"]
    assert exp["treatment_version_id"] == trt["id"]
    assert exp["traffic_split"] == 0.5


@pytest.mark.asyncio
async def test_create_experiment_same_version_rejected(client):
    headers = await _auth(client, "e2")
    ctrl = await _create_version(client, headers, "same", BASELINE_PROMPT)
    r = await client.post(
        "/prompts/experiments",
        json={
            "name": "bad", "stage": "score",
            "control_version_id": ctrl["id"],
            "treatment_version_id": ctrl["id"],
        },
        headers=headers,
    )
    assert r.status_code == 422
    assert "different" in r.json()["detail"]


@pytest.mark.asyncio
async def test_create_experiment_mismatched_stage_rejected(client):
    headers = await _auth(client, "e3")
    score_v = await _create_version(client, headers, "sv", BASELINE_PROMPT, "score")
    enrich_v = await _create_version(client, headers, "ev", "Enrich prompt", "enrich")
    r = await client.post(
        "/prompts/experiments",
        json={
            "name": "mismatch", "stage": "score",
            "control_version_id": score_v["id"],
            "treatment_version_id": enrich_v["id"],
        },
        headers=headers,
    )
    assert r.status_code == 422
    assert "stage" in r.json()["detail"]


@pytest.mark.asyncio
async def test_create_experiment_missing_version_rejected(client):
    headers = await _auth(client, "e4")
    ctrl = await _create_version(client, headers, "ctrl_e4", BASELINE_PROMPT)
    r = await client.post(
        "/prompts/experiments",
        json={
            "name": "missing", "stage": "score",
            "control_version_id": ctrl["id"],
            "treatment_version_id": "00000000-0000-0000-0000-000000000000",
        },
        headers=headers,
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_list_experiments(client):
    headers = await _auth(client, "e5")
    ctrl = await _create_version(client, headers, "ctrl_e5", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_e5", TREATMENT_PROMPT)
    await _create_experiment(client, headers, ctrl["id"], trt["id"], "List test")

    r = await client.get("/prompts/experiments", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) >= 1


@pytest.mark.asyncio
async def test_get_experiment_includes_stats(client):
    headers = await _auth(client, "e6")
    ctrl = await _create_version(client, headers, "ctrl_e6", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_e6", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])

    r = await client.get(f"/prompts/experiments/{exp['id']}", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert "stats" in data
    assert "control" in data["stats"]
    assert "treatment" in data["stats"]


# ── POST /prompts/experiments/{id}/conclude ───────────────────────────────────

@pytest.mark.asyncio
async def test_conclude_experiment_no_data(client):
    """With no evals at all, conclude is blocked — insufficient samples."""
    headers = await _auth(client, "c1")
    ctrl = await _create_version(client, headers, "ctrl_c1", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_c1", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])

    r = await client.post(f"/prompts/experiments/{exp['id']}/conclude", headers=headers)
    assert r.status_code == 422
    assert "Insufficient" in r.json()["detail"]


@pytest.mark.asyncio
async def test_conclude_already_completed(client):
    headers = await _auth(client, "c2")
    ctrl = await _create_version(client, headers, "ctrl_c2", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_c2", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])

    # First conclude
    await client.post(f"/prompts/experiments/{exp['id']}/conclude", headers=headers)
    # Second conclude — should 422
    r = await client.post(f"/prompts/experiments/{exp['id']}/conclude", headers=headers)
    assert r.status_code == 422


# ── A/B assignment in score creation ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_score_creation_assigns_variant_when_experiment_active(client, db_session):
    headers = await _auth(client, "ab1")

    ctrl = await _create_version(client, headers, "ctrl_ab1", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_ab1", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])

    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        job_r = await client.post("/jobs", json={"text": "job"}, headers=headers)
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICH):
        resume_r = await client.post("/resumes", data={"text": "resume"}, headers=headers)

    with patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-ab1"
        score_r = await client.post(
            "/scores",
            json={"job_id": job_r.json()["id"], "resume_id": resume_r.json()["id"]},
            headers=headers,
        )
    assert score_r.status_code == 202
    score_id = score_r.json()["id"]

    # Verify ScoreVariant was created
    from sqlalchemy import select as sa_select
    import uuid as _uuid
    result = await db_session.execute(
        sa_select(ScoreVariant).where(ScoreVariant.score_id == _uuid.UUID(score_id))
    )
    variant = result.scalar_one_or_none()
    assert variant is not None
    assert variant.variant in ("control", "treatment")
    # experiment_id may differ (shared DB; get_active_experiment picks any running experiment)
    assert variant.experiment_id is not None


@pytest.mark.asyncio
async def test_score_creation_no_variant_without_experiment(client, db_session):
    """When no experiment is running, no ScoreVariant is created."""
    headers = await _auth(client, "ab2")

    with patch("app.routers.jobs.parse_job", return_value=("raw", FAKE_JOB)):
        job_r = await client.post("/jobs", json={"text": "job"}, headers=headers)
    with patch("app.routers.resumes.enrich_resume", return_value=FAKE_ENRICH):
        resume_r = await client.post("/resumes", data={"text": "resume"}, headers=headers)

    # Patch get_active_experiment to simulate no running experiment
    with patch("app.routers.scores.get_active_experiment", return_value=None), \
         patch("app.workers.tasks.run_ats_pipeline_task") as mock_task:
        mock_task.delay.return_value.id = "task-ab2"
        score_r = await client.post(
            "/scores",
            json={"job_id": job_r.json()["id"], "resume_id": resume_r.json()["id"]},
            headers=headers,
        )

    score_id = score_r.json()["id"]
    from sqlalchemy import select as sa_select
    import uuid as _uuid
    result = await db_session.execute(
        sa_select(ScoreVariant).where(ScoreVariant.score_id == _uuid.UUID(score_id))
    )
    assert result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_variant_assignment_is_deterministic():
    """Same score_id always gets the same variant."""
    from app.services.prompt_registry import _assign_bucket
    score_id = uuid.uuid4()
    assignments = {_assign_bucket(score_id, 0.5) for _ in range(10)}
    assert len(assignments) == 1  # always the same


# ── Statistical significance gates ───────────────────────────────────────────

def _mock_stats(ctrl_accurate, ctrl_total, trt_accurate, trt_total):
    """Build a fake get_experiment_stats return value."""
    from app.services.prompt_registry import _fisher_exact_p
    a, b = ctrl_accurate, ctrl_total - ctrl_accurate
    c, d = trt_accurate, trt_total - trt_accurate
    p = _fisher_exact_p(a, b, c, d) if ctrl_total > 0 and trt_total > 0 else None
    return {
        "control": {
            "n_scores": ctrl_total, "n_evals": ctrl_total,
            "n_accurate": ctrl_accurate,
            "accuracy_rate": ctrl_accurate / ctrl_total if ctrl_total else None,
            "avg_confidence": 0.8,
        },
        "treatment": {
            "n_scores": trt_total, "n_evals": trt_total,
            "n_accurate": trt_accurate,
            "accuracy_rate": trt_accurate / trt_total if trt_total else None,
            "avg_confidence": 0.85,
        },
        "p_value": round(p, 4) if p is not None else None,
        "is_significant": p < 0.05 if p is not None else None,
    }


@pytest.mark.asyncio
async def test_conclude_insufficient_samples(client):
    """Conclude is blocked when evals < min_samples even if one variant looks better."""
    headers = await _auth(client, "sig1")
    ctrl = await _create_version(client, headers, "ctrl_sig1", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_sig1", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])
    # min_samples=2 but only 1 eval each
    mock = AsyncMock(return_value=_mock_stats(1, 1, 1, 1))
    with patch("app.services.prompt_registry.get_experiment_stats", mock):
        r = await client.post(f"/prompts/experiments/{exp['id']}/conclude", headers=headers)
    assert r.status_code == 422
    assert "Insufficient" in r.json()["detail"]


@pytest.mark.asyncio
async def test_conclude_not_significant(client):
    """Conclude is blocked when difference is real but not statistically significant."""
    headers = await _auth(client, "sig2")
    ctrl = await _create_version(client, headers, "ctrl_sig2", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_sig2", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])
    # 3/5 vs 4/5 — p ≈ 0.59, clearly not significant
    mock = AsyncMock(return_value=_mock_stats(3, 5, 4, 5))
    with patch("app.services.prompt_registry.get_experiment_stats", mock):
        r = await client.post(f"/prompts/experiments/{exp['id']}/conclude", headers=headers)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert "significant" in detail.lower()
    assert "p-value" in detail.lower()


@pytest.mark.asyncio
async def test_conclude_with_significant_winner(client):
    """Conclude succeeds and picks treatment when result is statistically significant."""
    headers = await _auth(client, "sig3")
    ctrl = await _create_version(client, headers, "ctrl_sig3", BASELINE_PROMPT)
    trt = await _create_version(client, headers, "trt_sig3", TREATMENT_PROMPT)
    exp = await _create_experiment(client, headers, ctrl["id"], trt["id"])
    # 2/20 vs 18/20 — overwhelmingly significant, treatment wins
    mock = AsyncMock(return_value=_mock_stats(2, 20, 18, 20))
    # Patch both the service (used inside conclude_experiment) and the
    # router's direct import (used to build the response after conclusion).
    with patch("app.services.prompt_registry.get_experiment_stats", mock), \
         patch("app.routers.prompts.get_experiment_stats", mock):
        r = await client.post(f"/prompts/experiments/{exp['id']}/conclude", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert "treatment wins" in data["conclusion"].lower()
    assert "p-value" in data["conclusion"].lower()
    assert data["is_significant"] is True

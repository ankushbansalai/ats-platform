"""Tests for regression endpoints: POST /evals/regression/run and GET /evals/regression/history."""
from __future__ import annotations

import uuid
from unittest.mock import patch, AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.regression_run import RegressionRun


async def _register_and_login(client, suffix: str) -> dict:
    r = await client.post(
        "/auth/register",
        json={"email": f"reg{suffix}@example.com", "password": "secret"},
    )
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_trigger_regression_run_returns_202(client):
    """POST /evals/regression/run → 202 Accepted."""
    headers = await _register_and_login(client, "regtest1")

    with patch("app.workers.tasks.run_golden_regression_task") as mock_task:
        mock_task.delay.return_value = MagicMock(id="task-123")
        response = await client.post("/evals/regression/run", headers=headers)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"


@pytest.mark.asyncio
async def test_trigger_regression_run_requires_auth(client):
    """POST /evals/regression/run → 401 without auth token."""
    response = await client.post("/evals/regression/run")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_regression_history_empty(client):
    """GET /evals/regression/history → 200 with empty list when no runs exist."""
    headers = await _register_and_login(client, "reghist1")
    response = await client.get("/evals/regression/history", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.asyncio
async def test_regression_history_returns_runs(client, db_session):
    """GET /evals/regression/history → returns stored regression runs."""
    headers = await _register_and_login(client, "reghist2")

    # Seed a run directly in DB
    run = RegressionRun(
        trigger="manual",
        total_cases=5,
        passed_cases=5,
        pass_rate=1.0,
        baseline_pass_rate=None,
        delta=None,
        alert_triggered=False,
        details=[{"id": "golden_001", "passed": True}],
    )
    db_session.add(run)
    await db_session.commit()

    response = await client.get("/evals/regression/history", headers=headers)
    assert response.status_code == 200
    runs = response.json()
    assert len(runs) >= 1
    run_data = runs[0]
    assert "pass_rate" in run_data
    assert "alert_triggered" in run_data
    assert "trigger" in run_data


@pytest.mark.asyncio
async def test_regression_history_limit(client, db_session):
    """GET /evals/regression/history?limit=2 → at most 2 runs returned."""
    headers = await _register_and_login(client, "reghist3")

    for _ in range(5):
        run = RegressionRun(
            trigger="scheduled",
            total_cases=5,
            passed_cases=4,
            pass_rate=0.8,
            baseline_pass_rate=None,
            delta=None,
            alert_triggered=False,
            details=[],
        )
        db_session.add(run)
    await db_session.commit()

    response = await client.get("/evals/regression/history?limit=2", headers=headers)
    assert response.status_code == 200
    assert len(response.json()) <= 2


# fix missing import
from unittest.mock import MagicMock

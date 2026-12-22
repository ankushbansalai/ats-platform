"""Tests for the run_golden_regression_task Celery task."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch, MagicMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest_asyncio.fixture
def patched_session(engine):
    TestSession = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    with patch("app.workers.tasks._make_session", return_value=TestSession):
        yield TestSession


_PASS_CASE = {
    "id": "golden_xxx", "description": "test",
    "passed": True, "score": 85,
    "expected_min": 80, "expected_max": 90,
    "verdict": "Strong match", "expected_verdict": "Strong match",
}


@pytest.mark.asyncio
async def test_regression_task_calls_service(patched_session):
    """_run_golden_regression invokes run_golden_regression without raising."""
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_PASS_CASE,
    ):
        from app.workers.tasks import _run_golden_regression
        await _run_golden_regression("scheduled")


@pytest.mark.asyncio
async def test_regression_task_stores_result(patched_session):
    """After _run_golden_regression, a RegressionRun row exists in the DB."""
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_PASS_CASE,
    ):
        from app.workers.tasks import _run_golden_regression
        await _run_golden_regression("manual")

    from sqlalchemy import select
    from app.models.regression_run import RegressionRun
    async with patched_session() as db:
        result = await db.execute(select(RegressionRun).order_by(RegressionRun.run_at.desc()).limit(1))
        run = result.scalar_one_or_none()
    assert run is not None
    assert run.trigger == "manual"


def test_celery_beat_schedule_registered():
    """run_golden_regression task is registered in celery beat_schedule."""
    from app.workers.celery_app import celery_app
    schedules = celery_app.conf.beat_schedule or {}
    task_names = [v["task"] for v in schedules.values()]
    assert "run_golden_regression" in task_names

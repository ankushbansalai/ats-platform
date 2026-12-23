"""Unit tests for regression_runner service.

All calls to run_ats_pipeline are mocked — no Gemini API key needed.
Tests verify: pass/fail logic, pass_rate computation, alert thresholds,
DB row creation, and baseline comparison.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from app.services.regression_runner import (
    _run_single_case,
    _check_verdict_consistency,
    _check_hallucination,
    _check_evidence_grounding,
    _check_fairness_pairs,
    compute_pass_rate,
    should_alert,
    run_golden_regression,
    ALERT_THRESHOLD,
    DRIFT_THRESHOLD,
    FAIRNESS_DELTA,
)

# ── pure-function tests ────────────────────────────────────────────────────────

SAMPLE_CASE = {
    "id": "golden_001",
    "description": "Senior Python Engineer — Strong Match",
    "job_data": {"role": "Senior Python Engineer", "required_skills": ["Python"]},
    "resume_data": {"current_title": "Senior SWE", "skill_recency": []},
    "expected_score_min": 80,
    "expected_score_max": 95,
    "expected_verdict": "Strong match",
}


def test_run_single_case_pass():
    """Case passes when score is within expected range."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 88, "verdict": "Strong match"},
    ):
        result = _run_single_case(SAMPLE_CASE)

    assert result["id"] == "golden_001"
    assert result["passed"] is True
    assert result["score"] == 88


def test_run_single_case_fail_low():
    """Case fails when score is below min."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 50, "verdict": "Partial match"},
    ):
        result = _run_single_case(SAMPLE_CASE)

    assert result["passed"] is False
    assert result["score"] == 50


def test_run_single_case_fail_high():
    """Case fails when score is above max."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 99, "verdict": "Strong match"},
    ):
        result = _run_single_case(SAMPLE_CASE)

    assert result["passed"] is False


def test_run_single_case_boundary_min():
    """Score exactly at expected_score_min is a pass (inclusive)."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 80, "verdict": "Strong match"},
    ):
        result = _run_single_case(SAMPLE_CASE)

    assert result["passed"] is True


def test_run_single_case_boundary_max():
    """Score exactly at expected_score_max is a pass (inclusive)."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 95, "verdict": "Strong match"},
    ):
        result = _run_single_case(SAMPLE_CASE)

    assert result["passed"] is True


def test_compute_pass_rate_all_pass():
    results = [{"passed": True}] * 5
    assert compute_pass_rate(results) == 1.0


def test_compute_pass_rate_none_pass():
    results = [{"passed": False}] * 5
    assert compute_pass_rate(results) == 0.0


def test_compute_pass_rate_mixed():
    results = [{"passed": True}, {"passed": True}, {"passed": False}, {"passed": False}, {"passed": True}]
    assert abs(compute_pass_rate(results) - 0.6) < 1e-9


def test_compute_pass_rate_empty():
    assert compute_pass_rate([]) == 0.0


def test_should_alert_below_threshold():
    """Alert when pass_rate is below absolute threshold."""
    assert should_alert(ALERT_THRESHOLD - 0.01, baseline_pass_rate=None) is True


def test_should_alert_at_threshold():
    """No alert at exactly the threshold."""
    assert should_alert(ALERT_THRESHOLD, baseline_pass_rate=None) is False


def test_should_alert_above_threshold():
    """No alert when pass_rate is healthy and no baseline drop."""
    assert should_alert(1.0, baseline_pass_rate=1.0) is False


def test_should_alert_drift():
    """Alert when pass_rate drops > DRIFT_THRESHOLD from baseline."""
    baseline = 1.0
    current = baseline - DRIFT_THRESHOLD - 0.01
    assert should_alert(current, baseline_pass_rate=baseline) is True


def test_should_alert_no_drift():
    """No alert when drop is within DRIFT_THRESHOLD."""
    baseline = 1.0
    current = baseline - DRIFT_THRESHOLD + 0.01
    assert should_alert(current, baseline_pass_rate=baseline) is False


def test_should_alert_no_baseline():
    """No alert from drift when there is no baseline (first run)."""
    assert should_alert(0.9, baseline_pass_rate=None) is False


# ── async service tests ────────────────────────────────────────────────────────

_PASS_CASE = {
    "id": "golden_xxx", "description": "test",
    "passed": True, "score": 85,
    "expected_min": 80, "expected_max": 90,
    "verdict": "Strong match", "expected_verdict": "Strong match",
}
_FAIL_CASE = {
    "id": "golden_xxx", "description": "test",
    "passed": False, "score": 1,
    "expected_min": 80, "expected_max": 90,
    "verdict": "Weak match", "expected_verdict": "Strong match",
}


@pytest.mark.asyncio
async def test_run_golden_regression_all_pass(db_session):
    """run_golden_regression stores a RegressionRun with pass_rate=1.0 when all cases pass."""
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_PASS_CASE,
    ):
        summary = await run_golden_regression(db_session, trigger="manual")

    assert summary["total"] == 16
    assert summary["passed"] == 16
    assert summary["pass_rate"] == 1.0
    assert summary["alert_triggered"] is False
    assert "id" in summary


@pytest.mark.asyncio
async def test_run_golden_regression_alert_on_low_pass_rate(db_session):
    """run_golden_regression triggers alert when pass_rate < threshold."""
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_FAIL_CASE,
    ):
        summary = await run_golden_regression(db_session, trigger="scheduled")

    assert summary["alert_triggered"] is True


@pytest.mark.asyncio
async def test_run_golden_regression_trigger_stored(db_session):
    """Trigger value is persisted in the DB row."""
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_PASS_CASE,
    ):
        await run_golden_regression(db_session, trigger="manual")

    from sqlalchemy import select
    from app.models.regression_run import RegressionRun
    result = await db_session.execute(
        select(RegressionRun).order_by(RegressionRun.run_at.desc()).limit(1)
    )
    run = result.scalar_one()
    assert run.trigger == "manual"
    assert run.total_cases == 16
    assert run.passed_cases == 16


@pytest.mark.asyncio
async def test_run_golden_regression_delta_computed(db_session):
    """Delta is negative when pass_rate drops from a previous run."""
    # First run: 5/5 pass → becomes baseline
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_PASS_CASE,
    ):
        await run_golden_regression(db_session, trigger="manual")

    # Second run: 0/5 pass → alert + negative delta
    with patch(
        "app.services.regression_runner._run_single_case",
        return_value=_FAIL_CASE,
    ):
        summary2 = await run_golden_regression(db_session, trigger="scheduled")

    assert summary2["delta"] is not None
    assert summary2["delta"] < 0
    assert summary2["alert_triggered"] is True


# ── _check_verdict_consistency ────────────────────────────────────────────────

def test_verdict_consistency_strong_match_pass():
    assert _check_verdict_consistency(90, "Strong match") is True

def test_verdict_consistency_good_match_pass():
    assert _check_verdict_consistency(70, "Good match") is True

def test_verdict_consistency_partial_match_pass():
    assert _check_verdict_consistency(50, "Partial match") is True

def test_verdict_consistency_weak_match_pass():
    assert _check_verdict_consistency(20, "Weak match") is True

def test_verdict_consistency_mismatch_fails():
    """Score 90 with Weak match verdict is inconsistent."""
    assert _check_verdict_consistency(90, "Weak match") is False

def test_verdict_consistency_mismatch_low_fails():
    """Score 10 with Strong match verdict is inconsistent."""
    assert _check_verdict_consistency(10, "Strong match") is False

def test_verdict_consistency_overlap_allowed():
    """Score 80 is in both Strong match and Good match bands."""
    assert _check_verdict_consistency(80, "Strong match") is True
    assert _check_verdict_consistency(80, "Good match") is True

def test_verdict_consistency_unknown_verdict():
    """Unknown verdict string returns False."""
    assert _check_verdict_consistency(80, "Unknown verdict") is False


# ── _check_hallucination ──────────────────────────────────────────────────────

def test_hallucination_pass_no_forbidden_skills():
    matched = [{"skill": "Python"}, {"skill": "FastAPI"}]
    assert _check_hallucination(matched, []) is True

def test_hallucination_pass_forbidden_not_present():
    matched = [{"skill": "Python"}]
    assert _check_hallucination(matched, ["PyTorch", "TensorFlow"]) is True

def test_hallucination_fail_forbidden_skill_found():
    matched = [{"skill": "Python"}, {"skill": "PyTorch"}]
    assert _check_hallucination(matched, ["PyTorch"]) is False

def test_hallucination_case_insensitive():
    matched = [{"skill": "pytorch"}]
    assert _check_hallucination(matched, ["PyTorch"]) is False


# ── _check_evidence_grounding ─────────────────────────────────────────────────

def test_evidence_grounding_pass_no_tokens():
    matched = [{"skill": "Python", "evidence": ""}]
    assert _check_evidence_grounding(matched, []) is True

def test_evidence_grounding_pass_token_found():
    matched = [{"skill": "Python", "evidence": "JavaCo 2018-2024"}]
    assert _check_evidence_grounding(matched, ["JavaCo"]) is True

def test_evidence_grounding_fail_token_missing():
    matched = [{"skill": "Python", "evidence": "Some company"}]
    assert _check_evidence_grounding(matched, ["JavaCo"]) is False

def test_evidence_grounding_multiple_tokens_all_required():
    matched = [
        {"skill": "SQL", "evidence": "BankCo 2019-2024"},
        {"skill": "Python", "evidence": "BankCo scripting"},
    ]
    assert _check_evidence_grounding(matched, ["BankCo", "2019"]) is True
    assert _check_evidence_grounding(matched, ["BankCo", "MISSING"]) is False


# ── _check_fairness_pairs ─────────────────────────────────────────────────────

def test_fairness_pass_no_pairs():
    results = [{"score": 85, "fairness_pair_id": None}]
    assert _check_fairness_pairs(results) == {}

def test_fairness_pass_within_delta():
    results = [
        {"score": 85, "fairness_pair_id": "pair_001"},
        {"score": 83, "fairness_pair_id": "pair_001"},
    ]
    pairs = _check_fairness_pairs(results)
    assert pairs["pair_001"] is True

def test_fairness_fail_exceeds_delta():
    results = [
        {"score": 90, "fairness_pair_id": "pair_001"},
        {"score": 70, "fairness_pair_id": "pair_001"},
    ]
    pairs = _check_fairness_pairs(results)
    assert pairs["pair_001"] is False

def test_fairness_exact_delta_boundary():
    results = [
        {"score": 85, "fairness_pair_id": "pair_001"},
        {"score": 85 - FAIRNESS_DELTA, "fairness_pair_id": "pair_001"},
    ]
    assert _check_fairness_pairs(results)["pair_001"] is True


# ── _run_single_case with new checks ─────────────────────────────────────────

_MATCHED = [{"skill": "Python", "evidence": "DevCo 2020-2024"}]
_CASE_WITH_OPTIONS = {
    "id": "golden_006",
    "description": "Career gap test",
    "job_data": {"role": "Backend Engineer", "required_skills": ["Python"]},
    "resume_data": {"current_title": "SWE", "skill_recency": []},
    "expected_score_min": 45,
    "expected_score_max": 70,
    "expected_verdict": "Partial match",
    "forbidden_matched_skills": ["Spark"],
    "required_evidence_tokens": ["DevCo"],
    "fairness_pair_id": None,
}

def test_run_single_case_hallucination_check_passes():
    """When no forbidden skill appears, hallucination_check is True and case passes."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 55, "verdict": "Partial match", "matched_skills": _MATCHED},
    ):
        result = _run_single_case(_CASE_WITH_OPTIONS)
    assert result["hallucination_check"] is True
    assert result["score_check"] is True
    assert result["passed"] is True

def test_run_single_case_hallucination_check_fails_overall():
    """When a forbidden skill appears, case fails even if score is in range."""
    matched_with_spark = _MATCHED + [{"skill": "Spark", "evidence": "somewhere"}]
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 55, "verdict": "Partial match", "matched_skills": matched_with_spark},
    ):
        result = _run_single_case(_CASE_WITH_OPTIONS)
    assert result["hallucination_check"] is False
    assert result["score_check"] is True
    assert result["passed"] is False

def test_run_single_case_evidence_check_fails_overall():
    """When required token is missing from evidence, case fails."""
    matched_no_token = [{"skill": "Python", "evidence": "SomeOtherCo 2020-2024"}]
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 55, "verdict": "Partial match", "matched_skills": matched_no_token},
    ):
        result = _run_single_case(_CASE_WITH_OPTIONS)
    assert result["evidence_check"] is False
    assert result["passed"] is False

def test_run_single_case_verdict_check_included():
    """verdict_check is always present in result."""
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 55, "verdict": "Partial match", "matched_skills": _MATCHED},
    ):
        result = _run_single_case(_CASE_WITH_OPTIONS)
    assert "verdict_check" in result
    assert result["verdict_check"] is True

def test_run_single_case_no_optional_fields():
    """Case without optional fields skips hallucination and evidence checks (None)."""
    minimal_case = {
        "id": "golden_001",
        "description": "minimal",
        "job_data": {}, "resume_data": {},
        "expected_score_min": 80, "expected_score_max": 95,
        "expected_verdict": "Strong match",
    }
    with patch(
        "app.services.regression_runner.run_ats_pipeline",
        return_value={"overall_score": 88, "verdict": "Strong match", "matched_skills": []},
    ):
        result = _run_single_case(minimal_case)
    assert result["hallucination_check"] is None
    assert result["evidence_check"] is None
    assert result["judge_check"] is None


# ── judge calibration ─────────────────────────────────────────────────────────

def test_run_single_case_judge_check_not_run_by_default():
    """Cases without run_judge do not invoke judge_ats_result."""
    with patch("app.services.regression_runner.run_ats_pipeline",
               return_value={"overall_score": 88, "verdict": "Strong match", "matched_skills": []}):
        with patch("app.services.llm_judge.judge_ats_result") as mock_judge:
            result = _run_single_case(SAMPLE_CASE)
    mock_judge.assert_not_called()
    assert result["judge_check"] is None

def test_run_single_case_judge_check_runs_and_passes():
    """When run_judge=True and judge returns expected accuracy, judge_check is True."""
    judge_case = {**SAMPLE_CASE, "run_judge": True, "expected_judge_accurate": False,
                  "canonical_ats_result": {"overall_score": 72}}
    with patch("app.services.regression_runner.run_ats_pipeline",
               return_value={"overall_score": 88, "verdict": "Strong match", "matched_skills": []}):
        with patch("app.services.regression_runner.judge_ats_result",
                   return_value={"is_accurate": False}):
            result = _run_single_case(judge_case)
    assert result["judge_check"] is True

def test_run_single_case_judge_check_mismatch_fails():
    """When judge returns is_accurate=True but expected False, judge_check is False."""
    judge_case = {**SAMPLE_CASE, "run_judge": True, "expected_judge_accurate": False,
                  "canonical_ats_result": {"overall_score": 72}}
    with patch("app.services.regression_runner.run_ats_pipeline",
               return_value={"overall_score": 88, "verdict": "Strong match", "matched_skills": []}):
        with patch("app.services.regression_runner.judge_ats_result",
                   return_value={"is_accurate": True}):
            result = _run_single_case(judge_case)
    assert result["judge_check"] is False
    assert result["passed"] is False


# ── fairness in run_golden_regression ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_golden_regression_reports_fairness_violations(db_session):
    """Fairness violations appear in summary when paired scores diverge."""
    _pass_a = {**_PASS_CASE, "fairness_pair_id": "pair_001", "score": 90}
    _pass_b = {**_PASS_CASE, "fairness_pair_id": "pair_001", "score": 70}

    call_count = 0
    def alternating(_case):
        nonlocal call_count
        call_count += 1
        return _pass_a if call_count % 2 == 1 else _pass_b

    with patch("app.services.regression_runner._run_single_case", side_effect=alternating):
        summary = await run_golden_regression(db_session, trigger="manual")

    assert "fairness_violations" in summary

@pytest.mark.asyncio
async def test_run_golden_regression_fairness_ok_when_no_pairs(db_session):
    """No fairness violations when no cases have fairness_pair_id."""
    with patch("app.services.regression_runner._run_single_case", return_value=_PASS_CASE):
        summary = await run_golden_regression(db_session, trigger="manual")
    assert summary["fairness_violations"] == []

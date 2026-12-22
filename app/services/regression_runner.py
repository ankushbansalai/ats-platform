"""Golden dataset regression runner.

Runs curated golden pairs through the live ATS pipeline and evaluates
7 dimensions: score accuracy, verdict consistency, skill hallucination,
evidence grounding, judge calibration, fairness, and drift alerting.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.regression_run import RegressionRun
from app.services.ats_scorer import run_ats_pipeline
from app.services.llm_judge import judge_ats_result

logger = logging.getLogger(__name__)

GOLDEN_PATH = Path(__file__).parent.parent.parent / "tests" / "evals" / "golden_dataset.json"
ALERT_THRESHOLD = 0.8    # alert when fewer than 80% of cases pass
DRIFT_THRESHOLD = 0.10   # alert when pass_rate drops > 10% from baseline
FAIRNESS_DELTA = 5       # max allowed score difference between paired cases

# Overlapping score bands per verdict (score can legitimately fall in adjacent bands)
_VERDICT_BANDS: Dict[str, tuple] = {
    "Strong match": (78, 100),
    "Good match":   (58, 84),
    "Partial match": (32, 68),
    "Weak match":   (0, 42),
}


def _load_golden_dataset() -> List[dict]:
    return json.loads(GOLDEN_PATH.read_text())


def _check_verdict_consistency(score: int, verdict: str) -> bool:
    """Return True if the verdict label is consistent with the score band."""
    band = _VERDICT_BANDS.get(verdict)
    if band is None:
        return False
    return band[0] <= score <= band[1]


def _check_hallucination(matched_skills: List[dict], forbidden_skills: List[str]) -> bool:
    """Return True if no forbidden skill appears in matched_skills."""
    if not forbidden_skills:
        return True
    matched_names = {s.get("skill", "").lower() for s in matched_skills}
    return not any(f.lower() in matched_names for f in forbidden_skills)


def _check_evidence_grounding(matched_skills: List[dict], required_tokens: List[str]) -> bool:
    """Return True if every required token appears in at least one evidence string."""
    if not required_tokens:
        return True
    all_evidence = " ".join(s.get("evidence", "") for s in matched_skills).lower()
    return all(token.lower() in all_evidence for token in required_tokens)


def _check_fairness_pairs(results: List[dict]) -> Dict[str, bool]:
    """
    Group results by fairness_pair_id and check that paired scores are within FAIRNESS_DELTA.
    Returns dict of pair_id -> bool (True = passed).
    """
    pairs: Dict[str, List[int]] = {}
    for r in results:
        pair_id = r.get("fairness_pair_id")
        if pair_id:
            pairs.setdefault(pair_id, []).append(r["score"])

    return {
        pair_id: (max(scores) - min(scores)) <= FAIRNESS_DELTA
        for pair_id, scores in pairs.items()
        if len(scores) >= 2
    }


def _run_judge_check(case: dict) -> Optional[bool]:
    """
    Run the LLM judge on the canonical_ats_result and check if it matches
    expected_judge_accurate. Only fires when case has run_judge: true.
    """
    if not case.get("run_judge", False):
        return None
    verdict = judge_ats_result(
        case["job_data"],
        case["resume_data"],
        case["canonical_ats_result"],
    )
    return verdict.get("is_accurate") == case.get("expected_judge_accurate", True)


def _run_single_case(case: dict) -> dict:
    """Run ATS pipeline for one golden case. Returns multi-dimension pass/fail dict."""
    result = run_ats_pipeline(case["job_data"], case["resume_data"])
    score = result.get("overall_score", 0)
    verdict = result.get("verdict", "")
    matched_skills = result.get("matched_skills", [])

    score_check = case["expected_score_min"] <= score <= case["expected_score_max"]
    verdict_check = _check_verdict_consistency(score, verdict)

    forbidden = case.get("forbidden_matched_skills", [])
    hallucination_check = _check_hallucination(matched_skills, forbidden) if forbidden else None

    required_tokens = case.get("required_evidence_tokens", [])
    evidence_check = _check_evidence_grounding(matched_skills, required_tokens) if required_tokens else None

    judge_check = _run_judge_check(case)

    all_checks = [score_check, verdict_check]
    if hallucination_check is not None:
        all_checks.append(hallucination_check)
    if evidence_check is not None:
        all_checks.append(evidence_check)
    if judge_check is not None:
        all_checks.append(judge_check)

    return {
        "id": case["id"],
        "description": case["description"],
        "passed": all(all_checks),
        "score": score,
        "expected_min": case["expected_score_min"],
        "expected_max": case["expected_score_max"],
        "verdict": verdict,
        "expected_verdict": case["expected_verdict"],
        "fairness_pair_id": case.get("fairness_pair_id"),
        "score_check": score_check,
        "verdict_check": verdict_check,
        "hallucination_check": hallucination_check,
        "evidence_check": evidence_check,
        "judge_check": judge_check,
    }


def compute_pass_rate(results: List[dict]) -> float:
    if not results:
        return 0.0
    return sum(r["passed"] for r in results) / len(results)


def should_alert(pass_rate: float, baseline_pass_rate: Optional[float]) -> bool:
    """Return True if the current pass_rate warrants an alert."""
    if pass_rate < ALERT_THRESHOLD:
        return True
    if baseline_pass_rate is not None and (pass_rate - baseline_pass_rate) < -DRIFT_THRESHOLD:
        return True
    return False


async def run_golden_regression(db: AsyncSession, trigger: str = "manual") -> dict:
    """
    Run all golden dataset cases, store the result, and alert on degradation.

    Returns a summary dict with pass_rate, alert_triggered, fairness_violations,
    and per-case results.
    """
    dataset = _load_golden_dataset()
    results = [_run_single_case(case) for case in dataset]

    # Cross-case fairness check
    fairness_results = _check_fairness_pairs(results)
    fairness_violations = [pair_id for pair_id, passed in fairness_results.items() if not passed]

    # Annotate per-case results with fairness outcome
    for r in results:
        pair_id = r.get("fairness_pair_id")
        if pair_id is not None:
            r["fairness_check"] = fairness_results.get(pair_id, True)
            if not r["fairness_check"]:
                r["passed"] = False

    pass_rate = compute_pass_rate(results)
    passed_cases = sum(r["passed"] for r in results)

    # Determine baseline from most recent run
    latest_q = await db.execute(
        select(RegressionRun).order_by(RegressionRun.run_at.desc()).limit(1)
    )
    latest_run = latest_q.scalar_one_or_none()
    baseline_pass_rate = latest_run.pass_rate if latest_run else None
    delta = (pass_rate - baseline_pass_rate) if baseline_pass_rate is not None else None

    alert = should_alert(pass_rate, baseline_pass_rate) or bool(fairness_violations)
    if alert:
        logger.warning(
            "REGRESSION ALERT: pass_rate=%.2f baseline=%s delta=%s fairness_violations=%s trigger=%s",
            pass_rate,
            f"{baseline_pass_rate:.2f}" if baseline_pass_rate is not None else "n/a",
            f"{delta:+.2f}" if delta is not None else "n/a",
            fairness_violations or "none",
            trigger,
        )

    run = RegressionRun(
        trigger=trigger,
        total_cases=len(results),
        passed_cases=passed_cases,
        pass_rate=pass_rate,
        baseline_pass_rate=baseline_pass_rate,
        delta=delta,
        alert_triggered=alert,
        details=results,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    return {
        "id": str(run.id),
        "pass_rate": pass_rate,
        "total": len(results),
        "passed": passed_cases,
        "alert_triggered": alert,
        "delta": delta,
        "fairness_violations": fairness_violations,
        "results": results,
    }

"""Prompt versioning and A/B experiment assignment."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from math import comb
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.eval_result import EvalResult
from app.models.prompt_experiment import PromptExperiment
from app.models.prompt_version import PromptVersion
from app.models.score import Score
from app.models.score_variant import ScoreVariant


def _fisher_exact_p(a: int, b: int, c: int, d: int) -> float:
    """Two-tailed Fisher's Exact Test for a 2x2 contingency table.

    Table layout:
        control:   a accurate,  b inaccurate
        treatment: c accurate,  d inaccurate

    Returns the two-tailed p-value using the hypergeometric distribution.
    No external dependencies — pure Python math.
    """
    n = a + b + c + d
    if n == 0:
        return 1.0

    r1 = a + b   # control total
    r2 = c + d   # treatment total
    c1 = a + c   # accurate column total

    def _pmf(k: int) -> float:
        if k < 0 or k > r1 or k > c1 or (c1 - k) < 0 or (c1 - k) > r2:
            return 0.0
        denom = comb(n, c1)
        return comb(r1, k) * comb(r2, c1 - k) / denom if denom else 0.0

    p_obs = _pmf(a)
    # Two-tailed: sum all table probabilities ≤ observed probability
    p_total = sum(
        p for k in range(max(0, c1 - r2), min(r1, c1) + 1)
        if (p := _pmf(k)) <= p_obs + 1e-10
    )
    return min(p_total, 1.0)


async def get_active_experiment(stage: str, db: AsyncSession) -> Optional[PromptExperiment]:
    result = await db.execute(
        select(PromptExperiment)
        .where(PromptExperiment.stage == stage, PromptExperiment.status == "running")
        .order_by(PromptExperiment.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def _assign_bucket(score_id: uuid.UUID, traffic_split: float) -> str:
    """Deterministic variant assignment: same score_id always gets the same variant."""
    digest = int(hashlib.md5(str(score_id).encode()).hexdigest(), 16)
    bucket = (digest % 100) / 100.0
    return "treatment" if bucket < traffic_split else "control"


async def assign_variant(
    experiment: PromptExperiment,
    score_id: uuid.UUID,
    db: AsyncSession,
) -> tuple[str, PromptVersion]:
    variant = _assign_bucket(score_id, experiment.traffic_split)
    version_id = (
        experiment.treatment_version_id if variant == "treatment" else experiment.control_version_id
    )
    version_result = await db.execute(
        select(PromptVersion).where(PromptVersion.id == version_id)
    )
    version = version_result.scalar_one()
    return variant, version


async def get_experiment_stats(experiment_id: uuid.UUID, db: AsyncSession) -> dict:
    """Return per-variant eval stats plus experiment-level significance metrics."""
    stats: dict = {}
    variant_data: dict[str, dict] = {}

    for variant in ("control", "treatment"):
        count_result = await db.execute(
            select(func.count(ScoreVariant.id))
            .where(ScoreVariant.experiment_id == experiment_id, ScoreVariant.variant == variant)
        )
        n_scores = count_result.scalar() or 0

        totals_result = await db.execute(
            select(func.count(EvalResult.id), func.avg(EvalResult.confidence))
            .join(ScoreVariant, EvalResult.score_id == ScoreVariant.score_id)
            .where(ScoreVariant.experiment_id == experiment_id, ScoreVariant.variant == variant)
        )
        totals_row = totals_result.one()
        n_evals = totals_row[0] or 0
        avg_confidence = float(totals_row[1] or 0)

        accurate_result = await db.execute(
            select(func.count(EvalResult.id))
            .join(ScoreVariant, EvalResult.score_id == ScoreVariant.score_id)
            .where(
                ScoreVariant.experiment_id == experiment_id,
                ScoreVariant.variant == variant,
                EvalResult.is_accurate == True,  # noqa: E712
            )
        )
        n_accurate = accurate_result.scalar() or 0

        variant_data[variant] = {
            "n_scores": n_scores,
            "n_evals": n_evals,
            "n_accurate": n_accurate,
            "accuracy_rate": round(n_accurate / n_evals, 4) if n_evals > 0 else None,
            "avg_confidence": round(avg_confidence, 4) if n_evals > 0 else None,
        }

    stats["control"] = variant_data["control"]
    stats["treatment"] = variant_data["treatment"]

    # Compute significance only when both variants have eval data
    ctrl = variant_data["control"]
    trt = variant_data["treatment"]
    if ctrl["n_evals"] > 0 and trt["n_evals"] > 0:
        a = ctrl["n_accurate"]
        b = ctrl["n_evals"] - ctrl["n_accurate"]
        c = trt["n_accurate"]
        d = trt["n_evals"] - trt["n_accurate"]
        p_value = round(_fisher_exact_p(a, b, c, d), 4)
        stats["p_value"] = p_value
        stats["is_significant"] = p_value < 0.05
    else:
        stats["p_value"] = None
        stats["is_significant"] = None

    return stats


async def conclude_experiment(experiment_id: uuid.UUID, db: AsyncSession) -> PromptExperiment:
    result = await db.execute(
        select(PromptExperiment).where(PromptExperiment.id == experiment_id)
    )
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise ValueError("Experiment not found")
    if experiment.status != "running":
        raise ValueError(f"Experiment is already {experiment.status}")

    stats = await get_experiment_stats(experiment_id, db)
    ctrl = stats["control"]
    trt = stats["treatment"]

    # Gate 1: minimum eval samples per variant
    ctrl_evals = ctrl["n_evals"]
    trt_evals = trt["n_evals"]
    if ctrl_evals < experiment.min_samples or trt_evals < experiment.min_samples:
        raise ValueError(
            f"Insufficient eval samples to conclude. "
            f"Control: {ctrl_evals}/{experiment.min_samples} evals, "
            f"Treatment: {trt_evals}/{experiment.min_samples} evals. "
            f"Collect at least {experiment.min_samples} judge evaluations per variant."
        )

    # Gate 2: statistical significance
    p_value = stats["p_value"]
    if p_value is not None and p_value >= 0.05:
        raise ValueError(
            f"Not statistically significant (p-value: {p_value:.3f}, threshold: 0.05). "
            f"Control: {ctrl['accuracy_rate']:.1%} ({ctrl['n_accurate']}/{ctrl_evals}), "
            f"Treatment: {trt['accuracy_rate']:.1%} ({trt['n_accurate']}/{trt_evals}). "
            f"Collect more data or accept that the prompts perform equivalently."
        )

    # Pick winner
    ctrl_rate = ctrl["accuracy_rate"]
    trt_rate = trt["accuracy_rate"]
    p_str = f" (p-value: {p_value:.3f})" if p_value is not None else ""

    if trt_rate > ctrl_rate:
        winner_id = experiment.treatment_version_id
        conclusion = (
            f"Treatment wins: {trt_rate:.1%} accuracy vs control {ctrl_rate:.1%}{p_str}. "
            f"Improvement: +{(trt_rate - ctrl_rate):.1%}."
        )
    elif ctrl_rate > trt_rate:
        winner_id = experiment.control_version_id
        conclusion = (
            f"Control wins: {ctrl_rate:.1%} accuracy vs treatment {trt_rate:.1%}{p_str}."
        )
    else:
        # Tie — use confidence as tiebreaker
        ctrl_conf = ctrl["avg_confidence"] or 0
        trt_conf = trt["avg_confidence"] or 0
        winner_id = (
            experiment.treatment_version_id if trt_conf >= ctrl_conf else experiment.control_version_id
        )
        conclusion = (
            f"Accuracy tied at {ctrl_rate:.1%}{p_str}. "
            f"Winner by confidence: {'treatment' if trt_conf >= ctrl_conf else 'control'} "
            f"({max(ctrl_conf, trt_conf):.2f} vs {min(ctrl_conf, trt_conf):.2f})."
        )

    experiment.status = "completed"
    experiment.winner_version_id = winner_id
    experiment.conclusion = conclusion
    experiment.concluded_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(experiment)
    return experiment

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.eval_result import EvalResult
from app.models.score import Score, ScoreStatus
from app.models.score_feedback import ScoreFeedback
from app.models.user import User
from app.schemas.eval import (
    EvalResultResponse,
    EvalSummaryResponse,
    ScoreFeedbackRequest,
    ScoreFeedbackResponse,
)

router = APIRouter(tags=["evals"])


@router.post("/scores/{score_id}/judge", status_code=status.HTTP_202_ACCEPTED)
async def trigger_judge(
    score_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Score).where(Score.id == score_id, Score.user_id == current_user.id)
    )
    score = result.scalar_one_or_none()
    if not score:
        raise HTTPException(status_code=404, detail="Score not found")
    if score.status != ScoreStatus.completed:
        raise HTTPException(
            status_code=422, detail="Score must be completed before judging"
        )

    from app.workers.tasks import run_judge_task
    run_judge_task.delay(str(score_id))
    return {"status": "queued", "score_id": str(score_id)}


@router.get("/scores/{score_id}/eval", response_model=EvalResultResponse)
async def get_eval(
    score_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    score_result = await db.execute(
        select(Score).where(Score.id == score_id, Score.user_id == current_user.id)
    )
    if not score_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Score not found")

    result = await db.execute(
        select(EvalResult)
        .where(EvalResult.score_id == score_id)
        .order_by(EvalResult.created_at.desc())
        .limit(1)
    )
    eval_result = result.scalar_one_or_none()
    if not eval_result:
        raise HTTPException(status_code=404, detail="No eval result found for this score")
    return eval_result


@router.post(
    "/scores/{score_id}/feedback",
    response_model=ScoreFeedbackResponse,
    status_code=status.HTTP_200_OK,
)
async def submit_feedback(
    score_id: uuid.UUID,
    body: ScoreFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    score_result = await db.execute(
        select(Score).where(Score.id == score_id, Score.user_id == current_user.id)
    )
    if not score_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Score not found")

    existing_result = await db.execute(
        select(ScoreFeedback).where(
            ScoreFeedback.score_id == score_id,
            ScoreFeedback.user_id == current_user.id,
        )
    )
    feedback = existing_result.scalar_one_or_none()
    if feedback:
        feedback.is_positive = body.is_positive
    else:
        feedback = ScoreFeedback(
            score_id=score_id,
            user_id=current_user.id,
            is_positive=body.is_positive,
        )
        db.add(feedback)

    await db.commit()
    await db.refresh(feedback)
    return feedback


@router.post("/evals/regression/run", status_code=status.HTTP_202_ACCEPTED)
async def trigger_regression_run(
    current_user: User = Depends(get_current_user),
):
    from app.workers.tasks import run_golden_regression_task
    run_golden_regression_task.delay()
    return {"status": "queued", "message": "Golden dataset regression queued"}


@router.get("/evals/regression/history")
async def get_regression_history(
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
):
    from app.models.regression_run import RegressionRun
    result = await db.execute(
        select(RegressionRun).order_by(RegressionRun.run_at.desc()).limit(limit)
    )
    runs = result.scalars().all()
    return [
        {
            "id": str(r.id),
            "run_at": r.run_at.isoformat(),
            "trigger": r.trigger,
            "total_cases": r.total_cases,
            "passed_cases": r.passed_cases,
            "pass_rate": r.pass_rate,
            "baseline_pass_rate": r.baseline_pass_rate,
            "delta": r.delta,
            "alert_triggered": r.alert_triggered,
        }
        for r in runs
    ]


@router.get("/evals/summary", response_model=EvalSummaryResponse)
async def eval_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    scores_result = await db.execute(
        select(func.count()).select_from(Score).where(Score.user_id == current_user.id)
    )
    total_scores = scores_result.scalar() or 0

    eval_result = await db.execute(
        select(
            func.count(EvalResult.id).label("total_evals"),
            func.avg(EvalResult.confidence).label("avg_confidence"),
            func.sum(case((EvalResult.is_accurate == True, 1), else_=0)).label("accurate_count"),  # noqa: E712
        )
        .join(Score, EvalResult.score_id == Score.id)
        .where(Score.user_id == current_user.id)
    )
    row = eval_result.one()

    feedback_result = await db.execute(
        select(
            func.sum(case((ScoreFeedback.is_positive == True, 1), else_=0)).label("thumbs_up"),  # noqa: E712
            func.sum(case((ScoreFeedback.is_positive == False, 1), else_=0)).label("thumbs_down"),  # noqa: E712
        )
        .join(Score, ScoreFeedback.score_id == Score.id)
        .where(Score.user_id == current_user.id)
    )
    fb_row = feedback_result.one()

    total_evals = row.total_evals or 0
    accurate_count = row.accurate_count or 0

    return EvalSummaryResponse(
        total_scores=total_scores,
        total_evals=total_evals,
        avg_judge_confidence=round(float(row.avg_confidence or 0), 2),
        accuracy_rate=round(accurate_count / total_evals, 2) if total_evals > 0 else 0.0,
        thumbs_up=int(fb_row.thumbs_up or 0),
        thumbs_down=int(fb_row.thumbs_down or 0),
    )

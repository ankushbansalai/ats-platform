import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.job import Job
from app.models.resume import Resume
from app.models.score import Score, ScoreStatus
from app.models.user import User
from app.schemas.score import ScoreCreate, ScoreResponse

router = APIRouter(prefix="/scores", tags=["scores"])


@router.post("", response_model=ScoreResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_score(
    body: ScoreCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job_result = await db.execute(
        select(Job).where(Job.id == body.job_id, Job.user_id == current_user.id)
    )
    if not job_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Job not found")

    resume_result = await db.execute(
        select(Resume).where(Resume.id == body.resume_id, Resume.user_id == current_user.id)
    )
    if not resume_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Resume not found")

    score = Score(
        job_id=body.job_id,
        resume_id=body.resume_id,
        user_id=current_user.id,
        status=ScoreStatus.pending,
    )
    db.add(score)
    await db.commit()
    await db.refresh(score)

    from app.workers.tasks import run_ats_pipeline_task
    task = run_ats_pipeline_task.delay(str(score.id))

    score.task_id = task.id
    await db.commit()
    await db.refresh(score)
    return score


@router.get("/{score_id}", response_model=ScoreResponse)
async def get_score(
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
    return score

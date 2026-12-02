import asyncio
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.resume import Resume
from app.models.score import Score, ScoreStatus
from app.models.job import Job
from app.services.ats_scorer import run_ats_pipeline
from app.workers.celery_app import celery_app


async def _run_pipeline(score_id: str) -> None:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Score).where(Score.id == uuid.UUID(score_id)))
        score = result.scalar_one_or_none()
        if not score:
            return

        score.status = ScoreStatus.processing
        await db.commit()

        try:
            job_result = await db.execute(select(Job).where(Job.id == score.job_id))
            job = job_result.scalar_one()

            resume_result = await db.execute(select(Resume).where(Resume.id == score.resume_id))
            resume = resume_result.scalar_one()

            ats_result = run_ats_pipeline(job.parsed_data, resume.enriched_data)

            score.status = ScoreStatus.completed
            score.result = ats_result
            score.completed_at = datetime.now(timezone.utc)
        except Exception as exc:
            score.status = ScoreStatus.failed
            score.error_message = str(exc)
            score.completed_at = datetime.now(timezone.utc)

        await db.commit()


@celery_app.task(name="run_ats_pipeline", bind=True, max_retries=3)
def run_ats_pipeline_task(self, score_id: str) -> None:
    try:
        asyncio.run(_run_pipeline(score_id))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=30)

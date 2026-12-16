import asyncio
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.models.eval_result import EvalResult
from app.models.prompt_version import PromptVersion
from app.models.resume import Resume
from app.models.score import Score, ScoreStatus
from app.models.score_variant import ScoreVariant
from app.models.job import Job
from app.services.ats_scorer import run_ats_pipeline
from app.services.gemini import MODEL
from app.services.llm_judge import judge_ats_result
from app.services.prompts import ATS_SYSTEM_PROMPT
from app.workers.celery_app import celery_app


def _make_session():
    """Fresh engine + session per task (NullPool avoids cross-loop connection reuse)."""
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _run_pipeline(score_id: str) -> None:
    async with _make_session()() as db:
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

            # Check if a prompt variant was assigned for this score
            variant_result = await db.execute(
                select(ScoreVariant).where(ScoreVariant.score_id == score.id)
            )
            score_variant = variant_result.scalar_one_or_none()

            if score_variant:
                pv_result = await db.execute(
                    select(PromptVersion).where(PromptVersion.id == score_variant.prompt_version_id)
                )
                prompt_version = pv_result.scalar_one()
                ats_system_prompt = prompt_version.system_prompt
            else:
                ats_system_prompt = ATS_SYSTEM_PROMPT

            ats_result = run_ats_pipeline(job.parsed_data, resume.enriched_data, ats_system_prompt)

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


async def _run_judge(score_id: str) -> None:
    async with _make_session()() as db:
        score_result = await db.execute(select(Score).where(Score.id == uuid.UUID(score_id)))
        score = score_result.scalar_one_or_none()
        if not score or score.status != ScoreStatus.completed or not score.result:
            return

        job_result = await db.execute(select(Job).where(Job.id == score.job_id))
        job = job_result.scalar_one()

        resume_result = await db.execute(select(Resume).where(Resume.id == score.resume_id))
        resume = resume_result.scalar_one()

        verdict = judge_ats_result(job.parsed_data, resume.enriched_data, score.result)

        eval_result = EvalResult(
            score_id=score.id,
            is_accurate=verdict["is_accurate"],
            score_assessment=verdict["score_assessment"],
            confidence=verdict["confidence"],
            matched_skills_verified=verdict["matched_skills_verified"],
            reasoning=verdict["reasoning"],
            suggested_score_min=verdict["suggested_score_range"]["min"],
            suggested_score_max=verdict["suggested_score_range"]["max"],
            judge_model=MODEL,
        )
        db.add(eval_result)
        await db.commit()


@celery_app.task(name="run_judge")
def run_judge_task(score_id: str) -> None:
    asyncio.run(_run_judge(score_id))


async def _run_golden_regression(trigger: str) -> None:
    from app.services.regression_runner import run_golden_regression
    async with _make_session()() as db:
        await run_golden_regression(db, trigger=trigger)


@celery_app.task(name="run_golden_regression")
def run_golden_regression_task() -> None:
    asyncio.run(_run_golden_regression("scheduled"))

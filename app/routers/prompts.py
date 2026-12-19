from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models.prompt_experiment import PromptExperiment
from app.models.prompt_version import PromptVersion
from app.models.user import User
from app.schemas.prompt import (
    ExperimentCreate,
    ExperimentResponse,
    PromptVersionCreate,
    PromptVersionResponse,
    VariantStats,
)
from app.services.prompt_registry import (
    conclude_experiment,
    get_experiment_stats,
)

router = APIRouter(prefix="/prompts", tags=["prompts"])


# ── Prompt Versions ──────────────────────────────────────────────────────────

@router.post("/versions", response_model=PromptVersionResponse, status_code=status.HTTP_201_CREATED)
async def create_version(
    body: PromptVersionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    version = PromptVersion(
        name=body.name,
        stage=body.stage,
        system_prompt=body.system_prompt,
        description=body.description,
        is_baseline=body.is_baseline,
    )
    db.add(version)
    await db.commit()
    await db.refresh(version)
    return version


@router.get("/versions", response_model=List[PromptVersionResponse])
async def list_versions(
    stage: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(PromptVersion).order_by(PromptVersion.created_at.desc())
    if stage:
        q = q.where(PromptVersion.stage == stage)
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/versions/{version_id}", response_model=PromptVersionResponse)
async def get_version(
    version_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(PromptVersion).where(PromptVersion.id == version_id))
    version = result.scalar_one_or_none()
    if not version:
        raise HTTPException(status_code=404, detail="Prompt version not found")
    return version


# ── Experiments ──────────────────────────────────────────────────────────────

@router.post("/experiments", response_model=ExperimentResponse, status_code=status.HTTP_201_CREATED)
async def create_experiment(
    body: ExperimentCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    for vid, label in [
        (body.control_version_id, "control"),
        (body.treatment_version_id, "treatment"),
    ]:
        r = await db.execute(select(PromptVersion).where(PromptVersion.id == vid))
        pv = r.scalar_one_or_none()
        if not pv:
            raise HTTPException(status_code=404, detail=f"{label} prompt version not found")
        if pv.stage != body.stage:
            raise HTTPException(
                status_code=422,
                detail=f"{label} version stage '{pv.stage}' does not match experiment stage '{body.stage}'",
            )

    if body.control_version_id == body.treatment_version_id:
        raise HTTPException(status_code=422, detail="control and treatment must be different versions")

    experiment = PromptExperiment(
        name=body.name,
        stage=body.stage,
        control_version_id=body.control_version_id,
        treatment_version_id=body.treatment_version_id,
        traffic_split=body.traffic_split,
        min_samples=body.min_samples,
    )
    db.add(experiment)
    await db.commit()
    await db.refresh(experiment)
    return experiment


@router.get("/experiments", response_model=List[ExperimentResponse])
async def list_experiments(
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(PromptExperiment).order_by(PromptExperiment.created_at.desc())
    if status:
        q = q.where(PromptExperiment.status == status)
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/experiments/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    experiment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PromptExperiment).where(PromptExperiment.id == experiment_id)
    )
    experiment = result.scalar_one_or_none()
    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")

    stats = await get_experiment_stats(experiment_id, db)
    response = ExperimentResponse.model_validate(experiment)
    response.stats = {k: VariantStats(**v) for k, v in stats.items() if k in ("control", "treatment")}
    response.p_value = stats.get("p_value")
    response.is_significant = stats.get("is_significant")
    return response


@router.post("/experiments/{experiment_id}/conclude", response_model=ExperimentResponse)
async def conclude(
    experiment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        experiment = await conclude_experiment(experiment_id, db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    stats = await get_experiment_stats(experiment_id, db)
    response = ExperimentResponse.model_validate(experiment)
    response.stats = {k: VariantStats(**v) for k, v in stats.items() if k in ("control", "treatment")}
    response.p_value = stats.get("p_value")
    response.is_significant = stats.get("is_significant")
    return response

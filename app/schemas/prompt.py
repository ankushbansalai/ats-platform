from __future__ import annotations

import uuid
from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel, field_validator


class PromptVersionCreate(BaseModel):
    name: str
    stage: str
    system_prompt: str
    description: Optional[str] = None
    is_baseline: bool = False

    @field_validator("stage")
    @classmethod
    def validate_stage(cls, v: str) -> str:
        if v not in {"normalize", "enrich", "score"}:
            raise ValueError("stage must be one of: normalize, enrich, score")
        return v


class PromptVersionResponse(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    system_prompt: str
    description: Optional[str]
    is_baseline: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ExperimentCreate(BaseModel):
    name: str
    stage: str
    control_version_id: uuid.UUID
    treatment_version_id: uuid.UUID
    traffic_split: float = 0.5
    min_samples: int = 10

    @field_validator("traffic_split")
    @classmethod
    def validate_split(cls, v: float) -> float:
        if not 0.0 < v < 1.0:
            raise ValueError("traffic_split must be between 0 and 1 exclusive")
        return v

    @field_validator("min_samples")
    @classmethod
    def validate_min_samples(cls, v: int) -> int:
        if v < 1:
            raise ValueError("min_samples must be at least 1")
        return v


class VariantStats(BaseModel):
    n_scores: int
    n_evals: int
    n_accurate: int = 0
    accuracy_rate: Optional[float]
    avg_confidence: Optional[float]


class ExperimentResponse(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    control_version_id: uuid.UUID
    treatment_version_id: uuid.UUID
    status: str
    traffic_split: float
    min_samples: int
    winner_version_id: Optional[uuid.UUID]
    conclusion: Optional[str]
    created_at: datetime
    concluded_at: Optional[datetime]
    stats: Optional[Dict[str, VariantStats]] = None
    p_value: Optional[float] = None
    is_significant: Optional[bool] = None

    model_config = {"from_attributes": True}


class ScoreVariantResponse(BaseModel):
    experiment_id: uuid.UUID
    variant: str
    prompt_version_id: uuid.UUID
    prompt_name: str

    model_config = {"from_attributes": True}

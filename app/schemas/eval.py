from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class EvalResultResponse(BaseModel):
    id: uuid.UUID
    score_id: uuid.UUID
    is_accurate: bool
    score_assessment: str
    confidence: float
    matched_skills_verified: bool
    reasoning: str
    suggested_score_min: int
    suggested_score_max: int
    judge_model: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ScoreFeedbackRequest(BaseModel):
    is_positive: bool


class ScoreFeedbackResponse(BaseModel):
    id: uuid.UUID
    score_id: uuid.UUID
    is_positive: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class EvalSummaryResponse(BaseModel):
    total_scores: int
    total_evals: int
    avg_judge_confidence: float
    accuracy_rate: float
    thumbs_up: int
    thumbs_down: int

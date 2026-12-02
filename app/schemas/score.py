from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from app.models.score import ScoreStatus


class ScoreCreate(BaseModel):
    job_id: uuid.UUID
    resume_id: uuid.UUID


class ScoreResponse(BaseModel):
    id: uuid.UUID
    status: ScoreStatus
    result: Optional[dict]
    created_at: datetime
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}

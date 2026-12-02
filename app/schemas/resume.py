from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ResumeResponse(BaseModel):
    id: uuid.UUID
    enriched_data: Optional[dict]
    created_at: datetime

    model_config = {"from_attributes": True}

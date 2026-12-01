from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class JobCreate(BaseModel):
    text: str = ""
    url: str = ""


class JobResponse(BaseModel):
    id: uuid.UUID
    source_url: Optional[str]
    parsed_data: Optional[dict]
    created_at: datetime

    model_config = {"from_attributes": True}

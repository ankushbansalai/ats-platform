from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PromptVersion(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    stage: Mapped[str] = mapped_column(String(50), nullable=False)  # normalize | enrich | score
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    control_experiments: Mapped[list["PromptExperiment"]] = relationship(  # noqa: F821
        "PromptExperiment", foreign_keys="PromptExperiment.control_version_id", back_populates="control_version"
    )
    treatment_experiments: Mapped[list["PromptExperiment"]] = relationship(  # noqa: F821
        "PromptExperiment", foreign_keys="PromptExperiment.treatment_version_id", back_populates="treatment_version"
    )
    score_variants: Mapped[list["ScoreVariant"]] = relationship(  # noqa: F821
        "ScoreVariant", back_populates="prompt_version"
    )

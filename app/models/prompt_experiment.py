from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PromptExperiment(Base):
    __tablename__ = "prompt_experiments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(50), nullable=False)
    control_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("prompt_versions.id"), nullable=False
    )
    treatment_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("prompt_versions.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    traffic_split: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    min_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    winner_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("prompt_versions.id"), nullable=True
    )
    conclusion: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    concluded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    control_version: Mapped["PromptVersion"] = relationship(  # noqa: F821
        "PromptVersion", foreign_keys=[control_version_id], back_populates="control_experiments"
    )
    treatment_version: Mapped["PromptVersion"] = relationship(  # noqa: F821
        "PromptVersion", foreign_keys=[treatment_version_id], back_populates="treatment_experiments"
    )
    winner_version: Mapped[Optional["PromptVersion"]] = relationship(  # noqa: F821
        "PromptVersion", foreign_keys=[winner_version_id]
    )
    score_variants: Mapped[list["ScoreVariant"]] = relationship(  # noqa: F821
        "ScoreVariant", back_populates="experiment"
    )

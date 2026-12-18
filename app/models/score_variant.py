from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ScoreVariant(Base):
    __tablename__ = "score_variants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    score_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("scores.id"), nullable=False
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("prompt_experiments.id"), nullable=False
    )
    variant: Mapped[str] = mapped_column(String(20), nullable=False)  # control | treatment
    prompt_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("prompt_versions.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("score_id", name="uq_score_variant_score"),)

    score: Mapped["Score"] = relationship("Score", back_populates="score_variant")  # noqa: F821
    experiment: Mapped["PromptExperiment"] = relationship(  # noqa: F821
        "PromptExperiment", back_populates="score_variants"
    )
    prompt_version: Mapped["PromptVersion"] = relationship(  # noqa: F821
        "PromptVersion", back_populates="score_variants"
    )

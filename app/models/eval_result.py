from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class EvalResult(Base):
    __tablename__ = "eval_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    score_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("scores.id"), nullable=False)
    is_accurate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    score_assessment: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    matched_skills_verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_score_min: Mapped[int] = mapped_column(Integer, nullable=False)
    suggested_score_max: Mapped[int] = mapped_column(Integer, nullable=False)
    judge_model: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    score: Mapped["Score"] = relationship("Score", back_populates="eval_results")  # noqa: F821

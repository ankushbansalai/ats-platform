from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, JSON, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ScoreStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class Score(Base):
    __tablename__ = "scores"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("jobs.id"), nullable=False)
    resume_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("resumes.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    status: Mapped[ScoreStatus] = mapped_column(
        Enum(ScoreStatus, name="score_status"), nullable=False, default=ScoreStatus.pending
    )
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    task_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped["Job"] = relationship("Job", back_populates="scores")  # noqa: F821
    resume: Mapped["Resume"] = relationship("Resume", back_populates="scores")  # noqa: F821
    user: Mapped["User"] = relationship("User", back_populates="scores")  # noqa: F821
    eval_results: Mapped[list["EvalResult"]] = relationship("EvalResult", back_populates="score")  # noqa: F821
    feedbacks: Mapped[list["ScoreFeedback"]] = relationship("ScoreFeedback", back_populates="score")  # noqa: F821
    score_variant: Mapped[Optional["ScoreVariant"]] = relationship("ScoreVariant", back_populates="score", uselist=False)  # noqa: F821

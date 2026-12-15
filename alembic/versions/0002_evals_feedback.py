"""evals and feedback tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS eval_results (
            id UUID NOT NULL PRIMARY KEY,
            score_id UUID NOT NULL REFERENCES scores(id),
            is_accurate BOOLEAN NOT NULL,
            score_assessment VARCHAR(20) NOT NULL,
            confidence FLOAT NOT NULL,
            matched_skills_verified BOOLEAN NOT NULL,
            reasoning TEXT NOT NULL,
            suggested_score_min INTEGER NOT NULL,
            suggested_score_max INTEGER NOT NULL,
            judge_model VARCHAR(100) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_eval_results_score_id ON eval_results (score_id)"
    ))

    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS score_feedback (
            id UUID NOT NULL PRIMARY KEY,
            score_id UUID NOT NULL REFERENCES scores(id),
            user_id UUID NOT NULL REFERENCES users(id),
            is_positive BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_score_feedback_user UNIQUE (score_id, user_id)
        )
    """))

    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_score_feedback_score_id ON score_feedback (score_id)"
    ))


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS score_feedback"))
    op.execute(sa.text("DROP TABLE IF EXISTS eval_results"))

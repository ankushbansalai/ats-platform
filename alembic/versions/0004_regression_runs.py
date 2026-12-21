"""golden dataset regression runs table

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS regression_runs (
            id UUID NOT NULL PRIMARY KEY,
            run_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            trigger VARCHAR(20) NOT NULL,
            total_cases INTEGER NOT NULL,
            passed_cases INTEGER NOT NULL,
            pass_rate FLOAT NOT NULL,
            baseline_pass_rate FLOAT,
            delta FLOAT,
            alert_triggered BOOLEAN NOT NULL DEFAULT FALSE,
            details JSONB NOT NULL DEFAULT '[]'::JSONB
        )
    """))

    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_regression_runs_run_at ON regression_runs (run_at DESC)"
    ))


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS regression_runs"))

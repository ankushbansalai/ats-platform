"""prompt versioning and AB experiments

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS prompt_versions (
            id UUID NOT NULL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            stage VARCHAR(50) NOT NULL,
            system_prompt TEXT NOT NULL,
            description TEXT,
            is_baseline BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_prompt_versions_stage ON prompt_versions (stage)"
    ))

    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS prompt_experiments (
            id UUID NOT NULL PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            stage VARCHAR(50) NOT NULL,
            control_version_id UUID NOT NULL REFERENCES prompt_versions(id),
            treatment_version_id UUID NOT NULL REFERENCES prompt_versions(id),
            status VARCHAR(20) NOT NULL DEFAULT 'running',
            traffic_split FLOAT NOT NULL DEFAULT 0.5,
            min_samples INTEGER NOT NULL DEFAULT 10,
            winner_version_id UUID REFERENCES prompt_versions(id),
            conclusion TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            concluded_at TIMESTAMPTZ
        )
    """))

    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_prompt_experiments_status ON prompt_experiments (status, stage)"
    ))

    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS score_variants (
            id UUID NOT NULL PRIMARY KEY,
            score_id UUID NOT NULL REFERENCES scores(id),
            experiment_id UUID NOT NULL REFERENCES prompt_experiments(id),
            variant VARCHAR(20) NOT NULL,
            prompt_version_id UUID NOT NULL REFERENCES prompt_versions(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_score_variant_score UNIQUE (score_id)
        )
    """))

    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_score_variants_experiment ON score_variants (experiment_id, variant)"
    ))


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS score_variants"))
    op.execute(sa.text("DROP TABLE IF EXISTS prompt_experiments"))
    op.execute(sa.text("DROP TABLE IF EXISTS prompt_versions"))

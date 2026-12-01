"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-21

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS users (
            id UUID NOT NULL PRIMARY KEY,
            email VARCHAR(255) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_users_email ON users (email)"))

    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS jobs (
            id UUID NOT NULL PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id),
            raw_text TEXT NOT NULL,
            source_url TEXT,
            parsed_data JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS resumes (
            id UUID NOT NULL PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id),
            raw_text TEXT NOT NULL,
            file_path TEXT,
            enriched_data JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))

    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE score_status AS ENUM ('pending', 'processing', 'completed', 'failed');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """))

    op.execute(sa.text("""
        CREATE TABLE IF NOT EXISTS scores (
            id UUID NOT NULL PRIMARY KEY,
            job_id UUID NOT NULL REFERENCES jobs(id),
            resume_id UUID NOT NULL REFERENCES resumes(id),
            user_id UUID NOT NULL REFERENCES users(id),
            status score_status NOT NULL DEFAULT 'pending',
            result JSONB,
            task_id VARCHAR(255),
            error_message TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            completed_at TIMESTAMPTZ
        )
    """))


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS scores"))
    op.execute(sa.text("DROP TYPE IF EXISTS score_status"))
    op.execute(sa.text("DROP TABLE IF EXISTS resumes"))
    op.execute(sa.text("DROP TABLE IF EXISTS jobs"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_users_email"))
    op.execute(sa.text("DROP TABLE IF EXISTS users"))

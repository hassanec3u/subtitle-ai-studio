"""Add translation_bible column to projects for 2-pass contextual translation.

Revision ID: 0002_add_translation_bible
Revises: 0001_initial_schema
Create Date: 2026-12-03 14:20:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_add_translation_bible"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("translation_bible", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("projects", "translation_bible")

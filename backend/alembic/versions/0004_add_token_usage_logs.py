"""Add token_usage_logs table for exact OpenAI token and cost analytics.

Revision ID: 0004_add_token_usage_logs
Revises: 0003_add_series_and_library
Create Date: 2026-12-06 00:55:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_add_token_usage_logs"
down_revision: Union[str, None] = "0003_add_series_and_library"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("token_usage_logs"):
        op.create_table(
            "token_usage_logs",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "project_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("projects.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "series_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("series.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "job_id",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey("processing_jobs.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("project_name_snapshot", sa.String(length=255), nullable=False, server_default=""),
            sa.Column("series_name_snapshot", sa.String(length=255), nullable=True),
            sa.Column("provider", sa.String(length=64), nullable=False, server_default="openai"),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column("operation", sa.String(length=32), nullable=False, server_default="batch_translation"),
            sa.Column("cues_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cached_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reasoning_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("cost_eur", sa.Float(), nullable=False, server_default="0"),
            sa.Column("cache_savings_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_estimated", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("token_usage_logs")}
    for idx_name, cols in [
        ("ix_token_usage_logs_project_id", ["project_id"]),
        ("ix_token_usage_logs_series_id", ["series_id"]),
        ("ix_token_usage_logs_job_id", ["job_id"]),
        ("ix_token_usage_logs_model", ["model"]),
        ("ix_token_usage_logs_operation", ["operation"]),
        ("ix_token_usage_logs_created_at", ["created_at"]),
    ]:
        if idx_name not in existing_indexes:
            op.create_index(idx_name, "token_usage_logs", cols)


def downgrade() -> None:
    op.drop_table("token_usage_logs")

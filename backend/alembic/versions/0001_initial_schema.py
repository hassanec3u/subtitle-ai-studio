"""Initial schema for Subtitle AI Studio.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-03 12:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source_file", sa.String(length=512), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False, server_default="srt"),
        sa.Column("source_language", sa.String(length=16), nullable=False, server_default="en"),
        sa.Column("target_language", sa.String(length=16), nullable=False, server_default="fr"),
        sa.Column("ai_provider", sa.String(length=64), nullable=False, server_default="gemini"),
        sa.Column("translation_style", sa.String(length=32), nullable=False, server_default="natural"),
        sa.Column("translation_register", sa.String(length=32), nullable=False, server_default="neutral"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_status", "projects", ["status"])
    op.create_index("ix_projects_updated_at", "projects", ["updated_at"])

    op.create_table(
        "subtitle_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.Integer(), nullable=False),
        sa.Column("end_time", sa.Integer(), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("translated_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="untranslated"),
        sa.UniqueConstraint("project_id", "sequence_number", name="uq_subtitle_project_seq"),
        sa.CheckConstraint("sequence_number >= 1", name="ck_subtitle_seq_positive"),
        sa.CheckConstraint("start_time >= 0", name="ck_subtitle_start_non_negative"),
        sa.CheckConstraint("end_time >= start_time", name="ck_subtitle_end_gte_start"),
    )
    op.create_index("ix_subtitle_entries_project_id", "subtitle_entries", ["project_id"])
    op.create_index("ix_subtitle_entries_project_time", "subtitle_entries", ["project_id", "start_time"])

    op.create_table(
        "ai_providers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("encrypted_api_key", sa.Text(), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider_name", name="uq_ai_providers_provider_name"),
    )
    op.create_index("ix_ai_providers_provider_name", "ai_providers", ["provider_name"], unique=True)

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name="ck_job_progress_range"),
    )
    op.create_index("ix_processing_jobs_project_id", "processing_jobs", ["project_id"])
    op.create_index("ix_processing_jobs_status", "processing_jobs", ["status"])
    op.create_index("ix_processing_jobs_created_at", "processing_jobs", ["created_at"])

    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("default_source_language", sa.String(length=16), nullable=False, server_default="en"),
        sa.Column("default_target_language", sa.String(length=16), nullable=False, server_default="fr"),
        sa.Column("default_ai_provider", sa.String(length=64), nullable=False, server_default="gemini"),
        sa.Column("default_translation_style", sa.String(length=32), nullable=False, server_default="natural"),
        sa.Column("default_translation_register", sa.String(length=32), nullable=False, server_default="neutral"),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("max_chars_per_line", sa.Integer(), nullable=False, server_default="42"),
        sa.Column("batch_size", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("autosave_interval_seconds", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_app_settings_singleton"),
        sa.CheckConstraint("max_chars_per_line >= 20 AND max_chars_per_line <= 120", name="ck_max_chars"),
        sa.CheckConstraint("batch_size >= 5 AND batch_size <= 100", name="ck_batch_size"),
        sa.CheckConstraint("autosave_interval_seconds >= 3 AND autosave_interval_seconds <= 300", name="ck_autosave"),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_index("ix_processing_jobs_created_at", table_name="processing_jobs")
    op.drop_index("ix_processing_jobs_status", table_name="processing_jobs")
    op.drop_index("ix_processing_jobs_project_id", table_name="processing_jobs")
    op.drop_table("processing_jobs")
    op.drop_index("ix_ai_providers_provider_name", table_name="ai_providers")
    op.drop_table("ai_providers")
    op.drop_index("ix_subtitle_entries_project_time", table_name="subtitle_entries")
    op.drop_index("ix_subtitle_entries_project_id", table_name="subtitle_entries")
    op.drop_table("subtitle_entries")
    op.drop_index("ix_projects_updated_at", table_name="projects")
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_table("projects")

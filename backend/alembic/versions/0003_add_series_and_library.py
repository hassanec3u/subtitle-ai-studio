"""Add series table and link projects to series + zero-copy external media library.

Revision ID: 0003_add_series_and_library
Revises: 0002_add_translation_bible
Create Date: 2026-12-05 17:20:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_add_series_and_library"
down_revision: Union[str, None] = "0002_add_translation_bible"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("series"):
        op.create_table(
            "series",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("source_language", sa.String(length=16), nullable=False, server_default="en"),
            sa.Column("target_language", sa.String(length=16), nullable=False, server_default="fr"),
            sa.Column("translation_style", sa.String(length=32), nullable=False, server_default="natural"),
            sa.Column("translation_register", sa.String(length=32), nullable=False, server_default="neutral"),
            sa.Column("translation_bible", sa.Text(), nullable=False, server_default=""),
            sa.Column("library_folder", sa.String(length=512), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )

    series_indexes = {idx["name"] for idx in inspector.get_indexes("series")}
    if "ix_series_updated_at" not in series_indexes:
        op.create_index("ix_series_updated_at", "series", ["updated_at"])

    project_columns = {col["name"] for col in inspector.get_columns("projects")}
    if "series_id" not in project_columns:
        op.add_column("projects", sa.Column("series_id", sa.Uuid(as_uuid=True), nullable=True))
    if "episode_number" not in project_columns:
        op.add_column("projects", sa.Column("episode_number", sa.Integer(), nullable=True))
    if "external_media_path" not in project_columns:
        op.add_column("projects", sa.Column("external_media_path", sa.String(length=1024), nullable=True))

    project_indexes = {idx["name"] for idx in inspector.get_indexes("projects")}
    if "ix_projects_series_id" not in project_indexes:
        op.create_index("ix_projects_series_id", "projects", ["series_id"])

    project_fks = {fk["name"] for fk in inspector.get_foreign_keys("projects")}
    if "fk_projects_series_id" not in project_fks:
        op.create_foreign_key(
            "fk_projects_series_id",
            "projects",
            "series",
            ["series_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    op.drop_constraint("fk_projects_series_id", "projects", type_="foreignkey")
    op.drop_index("ix_projects_series_id", table_name="projects")
    op.drop_column("projects", "external_media_path")
    op.drop_column("projects", "episode_number")
    op.drop_column("projects", "series_id")
    op.drop_index("ix_series_updated_at", table_name="series")
    op.drop_table("series")

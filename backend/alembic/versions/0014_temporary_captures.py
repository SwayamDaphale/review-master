"""Add temporary_captures table and capture_id on comparison_items.

Revision ID: 0014_temporary_captures
Revises: 0013_chat_conversations
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_temporary_captures"
down_revision = "0013_chat_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "temporary_captures",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ingestion_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("marketplace", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=64), nullable=True),
        sa.Column("source_url", sa.String(length=1024), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("brand", sa.String(length=255), nullable=True),
        sa.Column("variant_label", sa.String(length=255), nullable=True),
        sa.Column("category_key", sa.String(length=64), nullable=False),
        sa.Column("price_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("currency", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("classification_status", sa.String(length=32), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("snapshot_object_key", sa.String(length=512), nullable=False),
        sa.Column("snapshot_sha256", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["ingestion_job_id"], ["ingestion_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_temporary_captures_user_id", "temporary_captures", ["user_id"])
    op.create_index("ix_temporary_captures_ingestion_job_id", "temporary_captures", ["ingestion_job_id"])
    op.create_index("ix_temporary_captures_external_id", "temporary_captures", ["external_id"])
    op.create_index("ix_temporary_captures_status", "temporary_captures", ["status"])
    op.create_index("ix_temporary_captures_expires_at", "temporary_captures", ["expires_at"])
    op.create_index("ix_temporary_captures_user_status_exp", "temporary_captures", ["user_id", "status", "expires_at"])

    op.alter_column("comparison_items", "product_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column("comparison_items", sa.Column("capture_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index("ix_comparison_items_capture_id", "comparison_items", ["capture_id"])
    op.create_foreign_key(
        "fk_comparison_items_capture_id",
        "comparison_items",
        "temporary_captures",
        ["capture_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint("uq_comparison_items_session_capture", "comparison_items", ["session_id", "capture_id"])


def downgrade() -> None:
    op.drop_constraint("uq_comparison_items_session_capture", "comparison_items", type_="unique")
    op.drop_constraint("fk_comparison_items_capture_id", "comparison_items", type_="foreignkey")
    op.drop_index("ix_comparison_items_capture_id", table_name="comparison_items")
    op.drop_column("comparison_items", "capture_id")
    op.alter_column("comparison_items", "product_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    op.drop_index("ix_temporary_captures_user_status_exp", table_name="temporary_captures")
    op.drop_index("ix_temporary_captures_expires_at", table_name="temporary_captures")
    op.drop_index("ix_temporary_captures_status", table_name="temporary_captures")
    op.drop_index("ix_temporary_captures_external_id", table_name="temporary_captures")
    op.drop_index("ix_temporary_captures_ingestion_job_id", table_name="temporary_captures")
    op.drop_index("ix_temporary_captures_user_id", table_name="temporary_captures")
    op.drop_table("temporary_captures")


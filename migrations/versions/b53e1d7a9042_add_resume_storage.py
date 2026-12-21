"""Add private candidate resume records.

Revision ID: b53e1d7a9042
Revises: c4a7e2b19f30
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "b53e1d7a9042"
down_revision = "c4a7e2b19f30"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "candidate_resumes",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("original_filename", sa.String(length=180), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_name", sa.String(length=80), nullable=False),
        sa.Column("parse_status", sa.String(length=20), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "file_size BETWEEN 1 AND 5242880", name="ck_candidate_resumes_size"
        ),
        sa.CheckConstraint(
            "parse_status IN ('parsed', 'no_text')",
            name="ck_candidate_resumes_parse_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_name"),
    )
    op.create_index(
        "idx_candidate_resumes_user_created",
        "candidate_resumes",
        ["user_id", "created_at"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "idx_candidate_resumes_user_created", table_name="candidate_resumes"
    )
    op.drop_table("candidate_resumes")

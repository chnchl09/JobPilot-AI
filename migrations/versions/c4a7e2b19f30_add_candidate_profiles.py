"""Add candidate profile and job preferences.

Revision ID: c4a7e2b19f30
Revises: f75d61aeeb6a
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa


revision = "c4a7e2b19f30"
down_revision = "f75d61aeeb6a"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "candidate_profiles",
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("first_name", sa.String(length=80), nullable=False),
        sa.Column("last_name", sa.String(length=80), nullable=False),
        sa.Column("headline", sa.String(length=160), nullable=False),
        sa.Column("role_track", sa.String(length=20), nullable=False),
        sa.Column("target_roles", sa.JSON(), nullable=False),
        sa.Column("location", sa.String(length=160), nullable=False),
        sa.Column("work_mode", sa.String(length=20), nullable=False),
        sa.Column("years_experience", sa.Integer(), nullable=False),
        sa.Column("skills", sa.JSON(), nullable=False),
        sa.Column("teaching_subjects", sa.JSON(), nullable=False),
        sa.Column("preferred_locations", sa.JSON(), nullable=False),
        sa.Column("bio", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "role_track IN ('it', 'teaching', 'both')",
            name="ck_candidate_profiles_role_track",
        ),
        sa.CheckConstraint(
            "work_mode IN ('any', 'remote', 'hybrid', 'onsite')",
            name="ck_candidate_profiles_work_mode",
        ),
        sa.CheckConstraint(
            "years_experience BETWEEN 0 AND 60",
            name="ck_candidate_profiles_experience",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade():
    op.drop_table("candidate_profiles")

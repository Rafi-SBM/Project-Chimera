"""Store research feedback in the application database.

Revision ID: 0002_research_feedback
Revises: 0001_initial_schema
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0002_research_feedback"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_feedback",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("query", sa.Text(), nullable=True),
        sa.Column("persona", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_research_feedback_trace_id", "research_feedback", ["trace_id"], unique=True)
    op.create_index("ix_research_feedback_user_id", "research_feedback", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_research_feedback_user_id", table_name="research_feedback")
    op.drop_index("ix_research_feedback_trace_id", table_name="research_feedback")
    op.drop_table("research_feedback")

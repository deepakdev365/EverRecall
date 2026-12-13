"""Add comparison_runs table for POC Mode A vs Mode B token benchmarking.

Revision ID: 20261213_0002
Revises: 20261212_0001
Create Date: 2026-12-13 17:55:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261213_0002"
down_revision: Union[str, None] = "20261212_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "comparison_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("scenario_name", sa.String(length=200), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("baseline_input_tokens", sa.Integer(), nullable=False),
        sa.Column("baseline_output_tokens", sa.Integer(), nullable=False),
        sa.Column("baseline_total_tokens", sa.Integer(), nullable=False),
        sa.Column("baseline_usage_source", sa.String(length=32), nullable=False),
        sa.Column("baseline_latency_ms", sa.Float(), nullable=False),
        sa.Column("baseline_cost_usd", sa.Float(), nullable=True),
        sa.Column("baseline_message_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("baseline_response", sa.Text(), nullable=False),
        sa.Column("everrecall_input_tokens", sa.Integer(), nullable=False),
        sa.Column("everrecall_output_tokens", sa.Integer(), nullable=False),
        sa.Column("everrecall_total_tokens", sa.Integer(), nullable=False),
        sa.Column("everrecall_usage_source", sa.String(length=32), nullable=False),
        sa.Column("everrecall_retrieval_latency_ms", sa.Float(), nullable=False),
        sa.Column("everrecall_latency_ms", sa.Float(), nullable=False),
        sa.Column("everrecall_cost_usd", sa.Float(), nullable=True),
        sa.Column("retrieved_memory_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("reconstructed_context", sa.Text(), nullable=True),
        sa.Column("everrecall_response", sa.Text(), nullable=False),
        sa.Column("input_token_reduction_pct", sa.Float(), nullable=False),
        sa.Column("total_token_reduction_pct", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_comparison_runs_user_id", "comparison_runs", ["user_id"], unique=False)
    op.create_index("ix_comparison_runs_user_created", "comparison_runs", ["user_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("comparison_runs")

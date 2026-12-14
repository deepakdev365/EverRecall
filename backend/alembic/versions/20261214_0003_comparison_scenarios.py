"""Add scenario_type and retrieval_success columns to comparison_runs.

Revision ID: 20261214_0003
Revises: 20261213_0002
Create Date: 2026-12-14 08:35:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261214_0003"
down_revision: Union[str, None] = "20261213_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("comparison_runs") as batch_op:
        batch_op.add_column(
            sa.Column(
                "scenario_type",
                sa.String(length=32),
                nullable=False,
                server_default="same_conversation",
            )
        )
        batch_op.add_column(
            sa.Column(
                "retrieval_success",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("comparison_runs") as batch_op:
        batch_op.drop_column("retrieval_success")
        batch_op.drop_column("scenario_type")

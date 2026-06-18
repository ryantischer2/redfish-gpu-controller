"""Persist operation preview targets.

Revision ID: 0005_op_targets
Revises: 0004_resource_lookup
Create Date: 2026-06-18
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_op_targets"
down_revision = "0004_resource_lookup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "operation_confirmation_tokens",
        sa.Column(
            "operation_targets",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("operation_confirmation_tokens", "operation_targets")

"""operation confirmation token consumption

Revision ID: 0003_operation_confirmation_tokens
Revises: 0002_agent_redfish_graph
Create Date: 2026-06-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_operation_confirmation_tokens"
down_revision: str | None = "0002_agent_redfish_graph"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "operation_confirmation_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("operation", sa.String(80), nullable=False),
        sa.Column("endpoint_ids", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("token_fingerprint", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "consumed_by_job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="SET NULL"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint(
            "token_fingerprint",
            name="uq_operation_confirmation_token_fingerprint",
        ),
    )
    op.create_index(
        "ix_operation_confirmations_tenant_expires",
        "operation_confirmation_tokens",
        ["tenant_id", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_operation_confirmations_tenant_expires", table_name="operation_confirmation_tokens")
    op.drop_table("operation_confirmation_tokens")

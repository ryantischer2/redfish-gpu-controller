"""Add operation resource lookup index.

Revision ID: 0004_resource_lookup
Revises: 0003_op_confirm_tokens
Create Date: 2026-06-18
"""

from alembic import op

revision = "0004_resource_lookup"
down_revision = "0003_op_confirm_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_resource_nodes_operation_lookup",
        "resource_nodes",
        ["tenant_id", "endpoint_id", "schema_name"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_resource_nodes_operation_lookup", table_name="resource_nodes")

"""agent redfish graph and planning tables

Revision ID: 0002_agent_redfish_graph
Revises: 0001_initial
Create Date: 2026-06-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_agent_redfish_graph"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resource_nodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("uri", sa.String(1024), nullable=False),
        sa.Column("odata_type", sa.String(255)),
        sa.Column("name", sa.String(255)),
        sa.Column("description", sa.Text),
        sa.Column("schema_name", sa.String(160)),
        sa.Column("schema_version", sa.String(80)),
        sa.Column("resource_kind", sa.String(120), nullable=False, server_default="unknown"),
        sa.Column("status_state", sa.String(80)),
        sa.Column("status_health", sa.String(80)),
        sa.Column("etag", sa.String(255)),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("raw_json", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "endpoint_id", "uri", name="uq_resource_node_endpoint_uri"),
    )
    op.create_index("ix_resource_nodes_endpoint", "resource_nodes", ["tenant_id", "endpoint_id"])
    op.create_table(
        "resource_edges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("from_uri", sa.String(1024), nullable=False),
        sa.Column("relation_name", sa.String(255), nullable=False),
        sa.Column("to_uri", sa.String(1024), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id", "endpoint_id", "from_uri", "relation_name", "to_uri", name="uq_resource_edge"
        ),
    )
    op.create_index("ix_resource_edges_endpoint", "resource_edges", ["tenant_id", "endpoint_id"])
    op.create_table(
        "capability_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("discovered_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("redfish_version", sa.String(80)),
        sa.Column("service_root_uuid", sa.String(128)),
        sa.Column("vendor", sa.String(128)),
        sa.Column("model", sa.String(255)),
        sa.Column("manager_firmware_version", sa.String(120)),
        sa.Column("bios_version", sa.String(120)),
        sa.Column("resource_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("action_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("firmware_inventory_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("telemetry_metric_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("supported_service_names", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("schema_type_summary", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("capability_fingerprint", sa.String(64), nullable=False),
        sa.Column("raw_snapshot_hash", sa.String(64), nullable=False),
        sa.Column("unknown_actions", postgresql.JSONB, nullable=False, server_default="[]"),
    )
    op.create_index(
        "ix_capability_snapshots_endpoint", "capability_snapshots", ["tenant_id", "endpoint_id", "discovered_at"]
    )
    op.create_table(
        "capability_diffs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("before_snapshot_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("capability_snapshots.id")),
        sa.Column("after_snapshot_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("capability_snapshots.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("added_resources", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("removed_resources", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("changed_resources", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("added_actions", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("removed_actions", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("changed_action_parameters", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("added_firmware_components", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("removed_firmware_components", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("changed_firmware_versions", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("added_metrics", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("removed_metrics", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("added_oem_fields", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("removed_oem_fields", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("risk_level", sa.String(32), nullable=False, server_default="info"),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
    )
    op.create_table(
        "normalized_gpus",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("gpu_id", sa.String(160), nullable=False),
        sa.Column("redfish_uri", sa.String(1024), nullable=False),
        sa.Column("model", sa.String(255)),
        sa.Column("serial_number", sa.String(128)),
        sa.Column("firmware_version", sa.String(120)),
        sa.Column("health", sa.String(80)),
        sa.Column("state", sa.String(80)),
        sa.Column("power_limit_watts", sa.Float),
        sa.Column("average_power_watts", sa.Float),
        sa.Column("max_power_watts", sa.Float),
        sa.Column("min_power_watts", sa.Float),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "endpoint_id", "gpu_id", name="uq_gpu_endpoint_id"),
    )
    op.create_table(
        "firmware_inventory_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("component_id", sa.String(160), nullable=False),
        sa.Column("component_class", sa.String(80), nullable=False, server_default="unknown"),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("version", sa.String(120)),
        sa.Column("software_id", sa.String(160)),
        sa.Column("updateable", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("related_item_uri", sa.String(1024)),
        sa.Column("source_uri", sa.String(1024), nullable=False),
        sa.Column("raw_json", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("discovered_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "endpoint_id", "component_id", name="uq_firmware_component"),
    )
    op.create_index("ix_firmware_component_class", "firmware_inventory_records", ["tenant_id", "component_class"])
    op.create_table(
        "firmware_update_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("target_selector", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("target_device_ids", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("component_class", sa.String(80), nullable=False),
        sa.Column("target_version", sa.String(120), nullable=False),
        sa.Column("firmware_image_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("firmware_artifacts.id")),
        sa.Column("image_checksum", sa.String(160)),
        sa.Column("apply_time", sa.String(80), nullable=False),
        sa.Column("maintenance_window_id", sa.String(128)),
        sa.Column("approval_required", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("risk_summary", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("execution_summary", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_firmware_plans_tenant_status", "firmware_update_plans", ["tenant_id", "status"])
    op.create_table(
        "firmware_update_plan_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("firmware_update_plans.id", ondelete="CASCADE")),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("endpoints.id", ondelete="CASCADE")),
        sa.Column("component_id", sa.String(160)),
        sa.Column("current_version", sa.String(120)),
        sa.Column("target_version", sa.String(120), nullable=False),
        sa.Column("target_uri", sa.String(1024)),
        sa.Column("eligibility_status", sa.String(32), nullable=False, server_default="blocked"),
        sa.Column("eligibility_reasons", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("task_uri", sa.String(1024)),
        sa.Column("task_state", sa.String(80)),
        sa.Column("task_status", sa.String(80)),
        sa.Column("percent_complete", sa.Integer),
        sa.Column("before_snapshot_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("capability_snapshots.id")),
        sa.Column("after_snapshot_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("capability_snapshots.id")),
        sa.Column("error_message", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "dashboard_definitions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE")),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("visibility", sa.String(32), nullable=False, server_default="private"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("definition", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("is_draft", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    for table_name in [
        "dashboard_definitions",
        "firmware_update_plan_items",
        "firmware_update_plans",
        "firmware_inventory_records",
        "normalized_gpus",
        "capability_diffs",
        "capability_snapshots",
        "resource_edges",
        "resource_nodes",
    ]:
        op.drop_table(table_name)


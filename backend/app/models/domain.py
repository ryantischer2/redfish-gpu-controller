import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TenantStatus(str, enum.Enum):
    active = "active"
    suspended = "suspended"


class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class EndpointStatus(str, enum.Enum):
    unknown = "unknown"
    reachable = "reachable"
    degraded = "degraded"
    unreachable = "unreachable"


class FirmwarePlanStatus(str, enum.Enum):
    draft = "draft"
    awaiting_approval = "awaiting_approval"
    approved = "approved"
    running = "running"
    completed = "completed"
    failed = "failed"
    canceled = "canceled"


class PlanItemEligibility(str, enum.Enum):
    eligible = "eligible"
    skipped = "skipped"
    blocked = "blocked"
    warning = "warning"


class Tenant(Base, TimestampMixin):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    status: Mapped[TenantStatus] = mapped_column(
        Enum(TenantStatus, native_enum=False), default=TenantStatus.active
    )
    retention_policy: Mapped[dict] = mapped_column(JSONB, default=dict)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255))
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class TenantMembership(Base, TimestampMixin):
    __tablename__ = "tenant_memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_membership_tenant_user"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    roles: Mapped[list[str]] = mapped_column(JSONB, default=list)
    group_permissions: Mapped[dict] = mapped_column(JSONB, default=dict)


class OidcProvider(Base, TimestampMixin):
    __tablename__ = "oidc_providers"
    __table_args__ = (UniqueConstraint("tenant_id", "issuer", name="uq_oidc_tenant_issuer"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    issuer: Mapped[str] = mapped_column(String(1024), nullable=False)
    client_id: Mapped[str] = mapped_column(String(512), nullable=False)
    encrypted_client_secret: Mapped[str] = mapped_column(Text, nullable=False)
    claim_mapping: Mapped[dict] = mapped_column(JSONB, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class EndpointGroup(Base, TimestampMixin):
    __tablename__ = "endpoint_groups"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_group_tenant_name"),
        Index("ix_endpoint_groups_tenant", "tenant_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(32), default="manual")
    labels: Mapped[dict] = mapped_column(JSONB, default=dict)


class Endpoint(Base, TimestampMixin):
    __tablename__ = "endpoints"
    __table_args__ = (
        UniqueConstraint("tenant_id", "redfish_uuid", name="uq_endpoint_tenant_uuid"),
        UniqueConstraint("tenant_id", "hostname", name="uq_endpoint_tenant_hostname"),
        Index("ix_endpoints_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=443)
    scheme: Mapped[str] = mapped_column(String(8), default="https")
    redfish_uuid: Mapped[str | None] = mapped_column(String(128))
    serial_number: Mapped[str | None] = mapped_column(String(128))
    vendor: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[EndpointStatus] = mapped_column(
        Enum(EndpointStatus, native_enum=False), default=EndpointStatus.unknown
    )
    verify_tls: Mapped[bool] = mapped_column(Boolean, default=True)
    capabilities: Mapped[dict] = mapped_column(JSONB, default=dict)
    inventory: Mapped[dict] = mapped_column(JSONB, default=dict)
    labels: Mapped[dict] = mapped_column(JSONB, default=dict)

    groups: Mapped[list[EndpointGroup]] = relationship(secondary="endpoint_group_memberships")


class EndpointGroupMembership(Base):
    __tablename__ = "endpoint_group_memberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "endpoint_id", "group_id", name="uq_endpoint_group_member"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("endpoints.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("endpoint_groups.id", ondelete="CASCADE"), primary_key=True
    )


class Credential(Base, TimestampMixin):
    __tablename__ = "credentials"
    __table_args__ = (Index("ix_credentials_tenant_priority", "tenant_id", "priority"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("endpoint_groups.id"))
    endpoint_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("endpoints.id"))
    priority: Mapped[int] = mapped_column(Integer, default=100)
    encrypted_username: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_password: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class TrustBundle(Base, TimestampMixin):
    __tablename__ = "trust_bundles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("endpoint_groups.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    pem_bundle: Mapped[str] = mapped_column(Text, nullable=False)
    allow_insecure: Mapped[bool] = mapped_column(Boolean, default=False)


class Job(Base, TimestampMixin):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_tenant_status", "tenant_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    job_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False), default=JobStatus.queued
    )
    progress: Mapped[int] = mapped_column(Integer, default=0)
    parameters: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class OperationConfirmationToken(Base):
    __tablename__ = "operation_confirmation_tokens"
    __table_args__ = (
        UniqueConstraint("token_fingerprint", name="uq_operation_confirmation_token_fingerprint"),
        Index("ix_operation_confirmations_tenant_expires", "tenant_id", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    endpoint_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    operation_targets: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    token_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_by_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(128))
    sensitivity: Mapped[str] = mapped_column(String(32), default="normal")
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    result: Mapped[str] = mapped_column(String(32), default="succeeded")
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MetricSample(Base):
    __tablename__ = "metric_samples"
    __table_args__ = (Index("ix_metric_endpoint_time", "tenant_id", "endpoint_id", "observed_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    metric_name: Mapped[str] = mapped_column(String(160), nullable=False)
    value: Mapped[float] = mapped_column(nullable=False)
    unit: Mapped[str | None] = mapped_column(String(40))
    labels: Mapped[dict] = mapped_column(JSONB, default=dict)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)


class EventLog(Base):
    __tablename__ = "event_logs"
    __table_args__ = (Index("ix_event_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("endpoints.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(160), nullable=False)
    severity: Mapped[str | None] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, server_default=func.now())


class FirmwareArtifact(Base, TimestampMixin):
    __tablename__ = "firmware_artifacts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str | None] = mapped_column(String(120))
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_uri: Mapped[str] = mapped_column(Text, nullable=False)
    compatibility: Mapped[dict] = mapped_column(JSONB, default=dict)


class ResourceNode(Base):
    __tablename__ = "resource_nodes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "endpoint_id", "uri", name="uq_resource_node_endpoint_uri"),
        Index("ix_resource_nodes_endpoint", "tenant_id", "endpoint_id"),
        Index("ix_resource_nodes_operation_lookup", "tenant_id", "endpoint_id", "schema_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    odata_type: Mapped[str | None] = mapped_column(String(255))
    name: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    schema_name: Mapped[str | None] = mapped_column(String(160))
    schema_version: Mapped[str | None] = mapped_column(String(80))
    resource_kind: Mapped[str] = mapped_column(String(120), default="unknown")
    status_state: Mapped[str | None] = mapped_column(String(80))
    status_health: Mapped[str | None] = mapped_column(String(80))
    etag: Mapped[str | None] = mapped_column(String(255))
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ResourceEdge(Base):
    __tablename__ = "resource_edges"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "endpoint_id",
            "from_uri",
            "relation_name",
            "to_uri",
            name="uq_resource_edge",
        ),
        Index("ix_resource_edges_endpoint", "tenant_id", "endpoint_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    from_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    relation_name: Mapped[str] = mapped_column(String(255), nullable=False)
    to_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CapabilitySnapshot(Base):
    __tablename__ = "capability_snapshots"
    __table_args__ = (Index("ix_capability_snapshots_endpoint", "tenant_id", "endpoint_id", "discovered_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    redfish_version: Mapped[str | None] = mapped_column(String(80))
    service_root_uuid: Mapped[str | None] = mapped_column(String(128))
    vendor: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(255))
    manager_firmware_version: Mapped[str | None] = mapped_column(String(120))
    bios_version: Mapped[str | None] = mapped_column(String(120))
    resource_count: Mapped[int] = mapped_column(Integer, default=0)
    action_count: Mapped[int] = mapped_column(Integer, default=0)
    firmware_inventory_count: Mapped[int] = mapped_column(Integer, default=0)
    telemetry_metric_count: Mapped[int] = mapped_column(Integer, default=0)
    supported_service_names: Mapped[list[str]] = mapped_column(JSONB, default=list)
    schema_type_summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    capability_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    unknown_actions: Mapped[list[dict]] = mapped_column(JSONB, default=list)


class CapabilityDiff(Base):
    __tablename__ = "capability_diffs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    before_snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("capability_snapshots.id"))
    after_snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("capability_snapshots.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    added_resources: Mapped[list[str]] = mapped_column(JSONB, default=list)
    removed_resources: Mapped[list[str]] = mapped_column(JSONB, default=list)
    changed_resources: Mapped[list[str]] = mapped_column(JSONB, default=list)
    added_actions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    removed_actions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    changed_action_parameters: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    added_firmware_components: Mapped[list[str]] = mapped_column(JSONB, default=list)
    removed_firmware_components: Mapped[list[str]] = mapped_column(JSONB, default=list)
    changed_firmware_versions: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    added_metrics: Mapped[list[str]] = mapped_column(JSONB, default=list)
    removed_metrics: Mapped[list[str]] = mapped_column(JSONB, default=list)
    added_oem_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    removed_oem_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    risk_level: Mapped[str] = mapped_column(String(32), default="info")
    summary: Mapped[str] = mapped_column(Text, default="")


class NormalizedGpu(Base, TimestampMixin):
    __tablename__ = "normalized_gpus"
    __table_args__ = (UniqueConstraint("tenant_id", "endpoint_id", "gpu_id", name="uq_gpu_endpoint_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    gpu_id: Mapped[str] = mapped_column(String(160), nullable=False)
    redfish_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    model: Mapped[str | None] = mapped_column(String(255))
    serial_number: Mapped[str | None] = mapped_column(String(128))
    firmware_version: Mapped[str | None] = mapped_column(String(120))
    health: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    power_limit_watts: Mapped[float | None] = mapped_column()
    average_power_watts: Mapped[float | None] = mapped_column()
    max_power_watts: Mapped[float | None] = mapped_column()
    min_power_watts: Mapped[float | None] = mapped_column()
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FirmwareInventoryRecord(Base):
    __tablename__ = "firmware_inventory_records"
    __table_args__ = (
        UniqueConstraint("tenant_id", "endpoint_id", "component_id", name="uq_firmware_component"),
        Index("ix_firmware_component_class", "tenant_id", "component_class"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    component_id: Mapped[str] = mapped_column(String(160), nullable=False)
    component_class: Mapped[str] = mapped_column(String(80), default="unknown")
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str | None] = mapped_column(String(120))
    software_id: Mapped[str | None] = mapped_column(String(160))
    updateable: Mapped[bool] = mapped_column(Boolean, default=False)
    related_item_uri: Mapped[str | None] = mapped_column(String(1024))
    source_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    raw_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FirmwareUpdatePlan(Base, TimestampMixin):
    __tablename__ = "firmware_update_plans"
    __table_args__ = (Index("ix_firmware_plans_tenant_status", "tenant_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[FirmwarePlanStatus] = mapped_column(
        Enum(FirmwarePlanStatus, native_enum=False), default=FirmwarePlanStatus.draft
    )
    target_selector: Mapped[dict] = mapped_column(JSONB, default=dict)
    target_device_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    component_class: Mapped[str] = mapped_column(String(80), nullable=False)
    target_version: Mapped[str] = mapped_column(String(120), nullable=False)
    firmware_image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("firmware_artifacts.id"))
    image_checksum: Mapped[str | None] = mapped_column(String(160))
    apply_time: Mapped[str] = mapped_column(String(80), nullable=False)
    maintenance_window_id: Mapped[str | None] = mapped_column(String(128))
    approval_required: Mapped[bool] = mapped_column(Boolean, default=True)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    risk_summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    execution_summary: Mapped[dict] = mapped_column(JSONB, default=dict)


class FirmwareUpdatePlanItem(Base, TimestampMixin):
    __tablename__ = "firmware_update_plan_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firmware_update_plans.id", ondelete="CASCADE"))
    endpoint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("endpoints.id", ondelete="CASCADE"))
    component_id: Mapped[str | None] = mapped_column(String(160))
    current_version: Mapped[str | None] = mapped_column(String(120))
    target_version: Mapped[str] = mapped_column(String(120), nullable=False)
    target_uri: Mapped[str | None] = mapped_column(String(1024))
    eligibility_status: Mapped[PlanItemEligibility] = mapped_column(
        Enum(PlanItemEligibility, native_enum=False), default=PlanItemEligibility.blocked
    )
    eligibility_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    task_uri: Mapped[str | None] = mapped_column(String(1024))
    task_state: Mapped[str | None] = mapped_column(String(80))
    task_status: Mapped[str | None] = mapped_column(String(80))
    percent_complete: Mapped[int | None] = mapped_column(Integer)
    before_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("capability_snapshots.id"))
    after_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("capability_snapshots.id"))
    error_message: Mapped[str | None] = mapped_column(Text)


class AgentPlan(Base, TimestampMixin):
    __tablename__ = "agent_plans"
    __table_args__ = (Index("ix_agent_plans_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(120), nullable=False)
    safe_to_execute: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    response: Mapped[str] = mapped_column(Text, nullable=False)
    tool_calls: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    policy: Mapped[dict | None] = mapped_column(JSONB)


class DashboardDefinition(Base, TimestampMixin):
    __tablename__ = "dashboard_definitions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    visibility: Mapped[str] = mapped_column(String(32), default="private")
    version: Mapped[int] = mapped_column(Integer, default=1)
    definition: Mapped[dict] = mapped_column(JSONB, default=dict)
    is_draft: Mapped[bool] = mapped_column(Boolean, default=True)

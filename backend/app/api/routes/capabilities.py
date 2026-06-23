import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import exists, false, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, auth_context_dep, require_permission, session_dep, tenant_id_dep
from app.models import (
    CapabilityDiff,
    CapabilitySnapshot,
    Endpoint,
    EndpointGroupMembership,
    FirmwareInventoryRecord,
    NormalizedGpu,
    ResourceNode,
)

router = APIRouter()


class CapabilitySnapshotRead(BaseModel):
    id: uuid.UUID
    discovered_at: datetime
    redfish_version: str | None
    vendor: str | None
    model: str | None
    resource_count: int
    action_count: int
    firmware_inventory_count: int
    telemetry_metric_count: int
    supported_service_names: list[str]
    unknown_actions: list[dict]
    capability_fingerprint: str


class ResourceNodeRead(BaseModel):
    uri: str
    odata_type: str | None
    name: str | None
    resource_kind: str
    status_health: str | None
    last_seen_at: datetime


class GpuInventoryRead(BaseModel):
    id: uuid.UUID
    endpoint_id: uuid.UUID
    gpu_id: str
    redfish_uri: str
    model: str | None
    serial_number: str | None
    firmware_version: str | None
    health: str | None
    state: str | None
    power_limit_watts: float | None
    average_power_watts: float | None
    max_power_watts: float | None
    min_power_watts: float | None
    components: list[str]
    last_seen_at: datetime


class CapabilityDiffRead(BaseModel):
    id: uuid.UUID
    endpoint_id: uuid.UUID
    risk_level: str
    summary: str
    added_resources: list
    removed_resources: list
    changed_resources: list
    added_actions: list
    removed_actions: list
    added_metrics: list
    removed_metrics: list
    added_oem_fields: list
    removed_oem_fields: list


@router.get("/endpoints/{endpoint_id}/capability-snapshots", response_model=list[CapabilitySnapshotRead])
async def list_capability_snapshots(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("capability:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[CapabilitySnapshotRead]:
    await _require_endpoint_in_scope(session, tenant_id, endpoint_id, auth_context)
    result = await session.scalars(
        select(CapabilitySnapshot)
        .where(CapabilitySnapshot.tenant_id == tenant_id, CapabilitySnapshot.endpoint_id == endpoint_id)
        .order_by(CapabilitySnapshot.discovered_at.desc())
        .limit(limit)
    )
    return [
        CapabilitySnapshotRead(
            id=snapshot.id,
            discovered_at=snapshot.discovered_at,
            redfish_version=snapshot.redfish_version,
            vendor=snapshot.vendor,
            model=snapshot.model,
            resource_count=snapshot.resource_count,
            action_count=snapshot.action_count,
            firmware_inventory_count=snapshot.firmware_inventory_count,
            telemetry_metric_count=snapshot.telemetry_metric_count,
            supported_service_names=snapshot.supported_service_names,
            unknown_actions=snapshot.unknown_actions,
            capability_fingerprint=snapshot.capability_fingerprint,
        )
        for snapshot in result
    ]


@router.get("/endpoints/{endpoint_id}/resources", response_model=list[ResourceNodeRead])
async def list_resource_nodes(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("capability:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[ResourceNodeRead]:
    await _require_endpoint_in_scope(session, tenant_id, endpoint_id, auth_context)
    result = await session.scalars(
        select(ResourceNode)
        .where(ResourceNode.tenant_id == tenant_id, ResourceNode.endpoint_id == endpoint_id)
        .order_by(ResourceNode.uri)
        .limit(limit)
    )
    return [
        ResourceNodeRead(
            uri=node.uri,
            odata_type=node.odata_type,
            name=node.name,
            resource_kind=node.resource_kind,
            status_health=node.status_health,
            last_seen_at=node.last_seen_at,
        )
        for node in result
    ]


@router.get("/gpu-inventory", response_model=list[GpuInventoryRead])
async def list_gpu_inventory(
    _permission: None = Depends(require_permission("capability:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=500, ge=1, le=5000),
) -> list[GpuInventoryRead]:
    statement = select(NormalizedGpu).where(NormalizedGpu.tenant_id == tenant_id)
    if auth_context.endpoint_group_ids is not None:
        if not auth_context.endpoint_group_ids:
            statement = statement.where(false())
        else:
            statement = statement.where(
                exists(
                    select(EndpointGroupMembership.endpoint_id).where(
                        EndpointGroupMembership.tenant_id == tenant_id,
                        EndpointGroupMembership.endpoint_id == NormalizedGpu.endpoint_id,
                        EndpointGroupMembership.group_id.in_(auth_context.endpoint_group_ids),
                    )
                )
            )
    result = await session.scalars(
        statement.order_by(NormalizedGpu.endpoint_id, NormalizedGpu.gpu_id).limit(limit)
    )
    gpus = list(result)
    if not gpus:
        return []

    endpoint_ids = {gpu.endpoint_id for gpu in gpus}
    firmware_result = await session.scalars(
        select(FirmwareInventoryRecord).where(
            FirmwareInventoryRecord.tenant_id == tenant_id,
            FirmwareInventoryRecord.endpoint_id.in_(endpoint_ids),
        )
    )
    firmware_by_endpoint: dict[uuid.UUID, list[FirmwareInventoryRecord]] = {}
    for record in firmware_result:
        firmware_by_endpoint.setdefault(record.endpoint_id, []).append(record)

    return [
        GpuInventoryRead(
            id=gpu.id,
            endpoint_id=gpu.endpoint_id,
            gpu_id=gpu.gpu_id,
            redfish_uri=gpu.redfish_uri,
            model=gpu.model,
            serial_number=gpu.serial_number,
            firmware_version=gpu.firmware_version,
            health=gpu.health,
            state=gpu.state,
            power_limit_watts=gpu.power_limit_watts,
            average_power_watts=gpu.average_power_watts,
            max_power_watts=gpu.max_power_watts,
            min_power_watts=gpu.min_power_watts,
            components=[
                record.component_id
                for record in firmware_by_endpoint.get(gpu.endpoint_id, [])
                if record.component_class in {"gpu_tray", "nvlink_switch", "bmc", "bios", "erot"}
            ][:8],
            last_seen_at=gpu.last_seen_at,
        )
        for gpu in gpus
    ]


@router.get("/capability-diffs/{diff_id}", response_model=CapabilityDiffRead)
async def get_capability_diff(
    diff_id: uuid.UUID,
    _permission: None = Depends(require_permission("capability:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> CapabilityDiffRead:
    diff = await session.get(CapabilityDiff, diff_id)
    if not diff or diff.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="capability diff not found")
    await _require_endpoint_in_scope(session, tenant_id, diff.endpoint_id, auth_context)
    return CapabilityDiffRead(
        id=diff.id,
        endpoint_id=diff.endpoint_id,
        risk_level=diff.risk_level,
        summary=diff.summary,
        added_resources=diff.added_resources,
        removed_resources=diff.removed_resources,
        changed_resources=diff.changed_resources,
        added_actions=diff.added_actions,
        removed_actions=diff.removed_actions,
        added_metrics=diff.added_metrics,
        removed_metrics=diff.removed_metrics,
        added_oem_fields=diff.added_oem_fields,
        removed_oem_fields=diff.removed_oem_fields,
    )


async def _require_endpoint_in_scope(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    auth_context: AuthContext,
) -> None:
    if auth_context.endpoint_group_ids is None:
        return
    if not auth_context.endpoint_group_ids:
        raise HTTPException(status_code=404, detail="endpoint not found")
    endpoint_exists = await session.scalar(
        select(Endpoint.id)
        .where(
            Endpoint.tenant_id == tenant_id,
            Endpoint.id == endpoint_id,
            exists(
                select(EndpointGroupMembership.endpoint_id).where(
                    EndpointGroupMembership.tenant_id == tenant_id,
                    EndpointGroupMembership.endpoint_id == Endpoint.id,
                    EndpointGroupMembership.group_id.in_(auth_context.endpoint_group_ids),
                )
            ),
        )
        .limit(1)
    )
    if endpoint_exists is None:
        raise HTTPException(status_code=404, detail="endpoint not found")

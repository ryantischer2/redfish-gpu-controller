import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission, session_dep, tenant_id_dep
from app.models import CapabilityDiff, CapabilitySnapshot, FirmwareInventoryRecord, NormalizedGpu, ResourceNode

router = APIRouter()


@router.get("/endpoints/{endpoint_id}/capability-snapshots")
async def list_capability_snapshots(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("capability:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict]:
    result = await session.scalars(
        select(CapabilitySnapshot)
        .where(CapabilitySnapshot.tenant_id == tenant_id, CapabilitySnapshot.endpoint_id == endpoint_id)
        .order_by(CapabilitySnapshot.discovered_at.desc())
        .limit(min(limit, 100))
    )
    return [
        {
            "id": snapshot.id,
            "discovered_at": snapshot.discovered_at,
            "redfish_version": snapshot.redfish_version,
            "vendor": snapshot.vendor,
            "model": snapshot.model,
            "resource_count": snapshot.resource_count,
            "action_count": snapshot.action_count,
            "firmware_inventory_count": snapshot.firmware_inventory_count,
            "telemetry_metric_count": snapshot.telemetry_metric_count,
            "supported_service_names": snapshot.supported_service_names,
            "unknown_actions": snapshot.unknown_actions,
            "capability_fingerprint": snapshot.capability_fingerprint,
        }
        for snapshot in result
    ]


@router.get("/endpoints/{endpoint_id}/resources")
async def list_resource_nodes(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("capability:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict]:
    result = await session.scalars(
        select(ResourceNode)
        .where(ResourceNode.tenant_id == tenant_id, ResourceNode.endpoint_id == endpoint_id)
        .order_by(ResourceNode.uri)
        .limit(min(limit, 1000))
    )
    return [
        {
            "uri": node.uri,
            "odata_type": node.odata_type,
            "name": node.name,
            "resource_kind": node.resource_kind,
            "status_health": node.status_health,
            "last_seen_at": node.last_seen_at,
        }
        for node in result
    ]


@router.get("/gpu-inventory")
async def list_gpu_inventory(
    _permission: None = Depends(require_permission("capability:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=500, ge=1, le=5000),
) -> list[dict]:
    result = await session.scalars(
        select(NormalizedGpu)
        .where(NormalizedGpu.tenant_id == tenant_id)
        .order_by(NormalizedGpu.endpoint_id, NormalizedGpu.gpu_id)
        .limit(limit)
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
        {
            "id": gpu.id,
            "endpoint_id": gpu.endpoint_id,
            "gpu_id": gpu.gpu_id,
            "redfish_uri": gpu.redfish_uri,
            "model": gpu.model,
            "serial_number": gpu.serial_number,
            "firmware_version": gpu.firmware_version,
            "health": gpu.health,
            "state": gpu.state,
            "power_limit_watts": gpu.power_limit_watts,
            "average_power_watts": gpu.average_power_watts,
            "max_power_watts": gpu.max_power_watts,
            "min_power_watts": gpu.min_power_watts,
            "components": [
                record.component_id
                for record in firmware_by_endpoint.get(gpu.endpoint_id, [])
                if record.component_class in {"gpu_tray", "nvlink_switch", "bmc", "bios", "erot"}
            ][:8],
            "last_seen_at": gpu.last_seen_at,
        }
        for gpu in gpus
    ]


@router.get("/capability-diffs/{diff_id}")
async def get_capability_diff(
    diff_id: uuid.UUID,
    _permission: None = Depends(require_permission("capability:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> dict:
    diff = await session.get(CapabilityDiff, diff_id)
    if not diff or diff.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="capability diff not found")
    return {
        "id": diff.id,
        "endpoint_id": diff.endpoint_id,
        "risk_level": diff.risk_level,
        "summary": diff.summary,
        "added_resources": diff.added_resources,
        "removed_resources": diff.removed_resources,
        "changed_resources": diff.changed_resources,
        "added_actions": diff.added_actions,
        "removed_actions": diff.removed_actions,
        "added_metrics": diff.added_metrics,
        "removed_metrics": diff.removed_metrics,
        "added_oem_fields": diff.added_oem_fields,
        "removed_oem_fields": diff.removed_oem_fields,
    }

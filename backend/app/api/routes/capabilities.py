import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import session_dep, tenant_id_dep
from app.models import CapabilityDiff, CapabilitySnapshot, ResourceNode

router = APIRouter()


@router.get("/endpoints/{endpoint_id}/capability-snapshots")
async def list_capability_snapshots(
    endpoint_id: uuid.UUID,
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 20,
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
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 200,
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


@router.get("/capability-diffs/{diff_id}")
async def get_capability_diff(
    diff_id: uuid.UUID,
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


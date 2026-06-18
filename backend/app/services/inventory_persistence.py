import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CapabilitySnapshot,
    Endpoint,
    FirmwareInventoryRecord,
    MetricSample,
    NormalizedGpu,
    ResourceEdge,
    ResourceNode,
)
from app.plugins.generic_redfish import GenericRedfishPlugin
from app.plugins.nvidia_gpu import NvidiaGpuRedfishPlugin
from app.redfish.explorer import ExplorationResult
from app.redfish.graph import stable_hash


async def persist_exploration_result(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint: Endpoint,
    result: ExplorationResult,
) -> CapabilitySnapshot:
    resources = {uri: resource.payload for uri, resource in result.resources.items()}
    await _upsert_resource_nodes(session, tenant_id=tenant_id, endpoint_id=endpoint.id, result=result)
    await _replace_resource_edges(session, tenant_id=tenant_id, endpoint_id=endpoint.id, result=result)
    snapshot = await _create_capability_snapshot(
        session,
        tenant_id=tenant_id,
        endpoint=endpoint,
        result=result,
        resources=resources,
    )
    await _persist_normalized_inventory(session, tenant_id=tenant_id, endpoint_id=endpoint.id, resources=resources)
    endpoint.inventory = {
        **(endpoint.inventory or {}),
        "resource_count": len(result.resources),
        "capability_snapshot_id": str(snapshot.id),
    }
    endpoint.capabilities = {
        **(endpoint.capabilities or {}),
        "resource_graph": bool(result.resources),
        "firmware_inventory": snapshot.firmware_inventory_count > 0,
        "telemetry_metrics": snapshot.telemetry_metric_count > 0,
    }
    return snapshot


async def _upsert_resource_nodes(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    result: ExplorationResult,
) -> None:
    now = datetime.now(UTC)
    existing_by_uri = {
        node.uri: node
        for node in await session.scalars(
            select(ResourceNode).where(ResourceNode.tenant_id == tenant_id, ResourceNode.endpoint_id == endpoint_id)
        )
    }
    for uri, resource in result.resources.items():
        payload = resource.payload
        node = existing_by_uri.get(uri)
        if node is None:
            node = ResourceNode(
                tenant_id=tenant_id,
                endpoint_id=endpoint_id,
                uri=uri,
                payload_hash=resource.payload_hash,
            )
            session.add(node)
        node.odata_type = payload.get("@odata.type")
        node.name = payload.get("Name")
        node.description = payload.get("Description")
        node.schema_name = _schema_name(payload)
        node.schema_version = _schema_version(payload)
        node.resource_kind = _resource_kind(uri, payload)
        node.status_state = (payload.get("Status") or {}).get("State")
        node.status_health = (payload.get("Status") or {}).get("Health")
        node.etag = resource.etag
        node.payload_hash = resource.payload_hash
        node.raw_json = payload
        node.last_seen_at = now


async def _replace_resource_edges(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    result: ExplorationResult,
) -> None:
    await session.execute(
        delete(ResourceEdge).where(ResourceEdge.tenant_id == tenant_id, ResourceEdge.endpoint_id == endpoint_id)
    )
    for from_uri, link in result.edges:
        session.add(
            ResourceEdge(
                tenant_id=tenant_id,
                endpoint_id=endpoint_id,
                from_uri=from_uri,
                relation_name=link.relation_name,
                to_uri=link.uri,
            )
        )


async def _create_capability_snapshot(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint: Endpoint,
    result: ExplorationResult,
    resources: dict[str, dict],
) -> CapabilitySnapshot:
    service_root = resources.get("/redfish/v1/") or resources.get("/redfish/v1") or {}
    firmware_records = _plugin_firmware_records(resources)
    telemetry_records = _plugin_telemetry_records(resources)
    snapshot = CapabilitySnapshot(
        tenant_id=tenant_id,
        endpoint_id=endpoint.id,
        redfish_version=service_root.get("RedfishVersion"),
        service_root_uuid=service_root.get("UUID") or endpoint.redfish_uuid,
        vendor=service_root.get("Vendor") or endpoint.vendor,
        model=service_root.get("Product") or endpoint.model,
        manager_firmware_version=_first_value(resources, "FirmwareVersion"),
        bios_version=_first_value(resources, "BiosVersion") or _first_value(resources, "BIOSVersion"),
        resource_count=len(result.resources),
        action_count=len(result.action_names),
        firmware_inventory_count=len(firmware_records),
        telemetry_metric_count=len(telemetry_records),
        supported_service_names=sorted(uri for uri in resources if uri.count("/") <= 3),
        schema_type_summary=result.schema_type_summary,
        capability_fingerprint=result.fingerprint,
        raw_snapshot_hash=stable_hash(resources),
        unknown_actions=[{"name": action} for action in result.action_names if "Oem" in action or "Nvidia" in action],
    )
    session.add(snapshot)
    await session.flush()
    return snapshot


async def _persist_normalized_inventory(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    resources: dict[str, dict],
) -> None:
    plugins = _matching_plugins(resources)
    await session.execute(
        delete(NormalizedGpu).where(NormalizedGpu.tenant_id == tenant_id, NormalizedGpu.endpoint_id == endpoint_id)
    )
    await session.execute(
        delete(FirmwareInventoryRecord).where(
            FirmwareInventoryRecord.tenant_id == tenant_id,
            FirmwareInventoryRecord.endpoint_id == endpoint_id,
        )
    )

    gpu_metrics = _gpu_metrics_by_component(resources)
    seen_firmware_components: set[str] = set()
    for plugin in plugins:
        for record in plugin.normalize_inventory(resources):
            if record.record_type != "gpu":
                continue
            metrics = gpu_metrics.get(record.component_id, {})
            values = record.values
            session.add(
                NormalizedGpu(
                    tenant_id=tenant_id,
                    endpoint_id=endpoint_id,
                    gpu_id=record.component_id,
                    redfish_uri=record.source_uri,
                    model=values.get("model"),
                    serial_number=values.get("serial_number"),
                    firmware_version=values.get("firmware_version"),
                    health=values.get("health"),
                    state=values.get("state"),
                    power_limit_watts=metrics.get("power_limit_watts"),
                    average_power_watts=metrics.get("average_power_watts"),
                    max_power_watts=metrics.get("max_power_watts"),
                    min_power_watts=metrics.get("min_power_watts"),
                )
            )
        for firmware in plugin.normalize_firmware(resources):
            if firmware.component_id in seen_firmware_components:
                continue
            seen_firmware_components.add(firmware.component_id)
            session.add(
                FirmwareInventoryRecord(
                    tenant_id=tenant_id,
                    endpoint_id=endpoint_id,
                    component_id=firmware.component_id,
                    component_class=firmware.component_class,
                    display_name=firmware.display_name,
                    version=firmware.version,
                    updateable=firmware.updateable,
                    source_uri=firmware.source_uri,
                    raw_json=firmware.raw,
                )
            )
        for metric in plugin.normalize_telemetry(resources):
            session.add(
                MetricSample(
                    tenant_id=tenant_id,
                    endpoint_id=endpoint_id,
                    metric_name=metric.metric_name,
                    value=metric.value,
                    unit=metric.unit,
                    labels={
                        "component_type": metric.component_type,
                        "component_id": metric.component_id,
                        "raw_metric_name": metric.raw_metric_name,
                        "source_uri": metric.source_uri,
                    },
                    observed_at=datetime.now(UTC),
                )
            )


def _matching_plugins(resources: dict[str, dict]):
    plugins = [NvidiaGpuRedfishPlugin(), GenericRedfishPlugin()]
    return [plugin for plugin in sorted(plugins, key=lambda candidate: candidate.priority) if plugin.matches(resources)]


def _plugin_firmware_records(resources: dict[str, dict]):
    records = []
    for plugin in _matching_plugins(resources):
        records.extend(plugin.normalize_firmware(resources))
    return records


def _plugin_telemetry_records(resources: dict[str, dict]):
    records = []
    for plugin in _matching_plugins(resources):
        records.extend(plugin.normalize_telemetry(resources))
    return records


def _gpu_metrics_by_component(resources: dict[str, dict]) -> dict[str, dict[str, float]]:
    metrics_by_component: dict[str, dict[str, float]] = {}
    for metric in _plugin_telemetry_records(resources):
        if metric.component_type != "gpu":
            continue
        metrics_by_component.setdefault(metric.component_id, {})[metric.metric_name] = metric.value
    return metrics_by_component


def _schema_name(payload: dict) -> str | None:
    odata_type = payload.get("@odata.type")
    if not isinstance(odata_type, str):
        return None
    return odata_type.split(".")[0].lstrip("#")


def _schema_version(payload: dict) -> str | None:
    odata_type = payload.get("@odata.type")
    if not isinstance(odata_type, str) or ".v" not in odata_type:
        return None
    return odata_type.split(".")[1].lstrip("v")


def _resource_kind(uri: str, payload: dict) -> str:
    odata_type = str(payload.get("@odata.type") or "").lower()
    if "processor" in odata_type or "/Processors/" in uri:
        return "processor"
    if "firmwareinventory" in odata_type or "/FirmwareInventory/" in uri:
        return "firmware_inventory"
    if "softwareinventory" in odata_type or "/SoftwareInventory/" in uri:
        return "software_inventory"
    if "computersystem" in odata_type or "/Systems/" in uri:
        return "system"
    if "manager" in odata_type or "/Managers/" in uri:
        return "manager"
    if "chassis" in odata_type or "/Chassis/" in uri:
        return "chassis"
    return "unknown"


def _first_value(resources: dict[str, dict], key: str) -> str | None:
    for payload in resources.values():
        value = payload.get(key)
        if value:
            return str(value)
    return None

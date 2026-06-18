from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class InventoryRecord:
    record_type: str
    component_id: str
    source_uri: str
    values: dict


@dataclass(frozen=True)
class FirmwareRecord:
    component_id: str
    component_class: str
    display_name: str
    version: str | None
    source_uri: str
    updateable: bool
    raw: dict


@dataclass(frozen=True)
class TelemetryMetric:
    component_type: str
    component_id: str
    metric_name: str
    raw_metric_name: str
    value: float
    unit: str | None
    source_uri: str


@dataclass(frozen=True)
class CapabilityRecord:
    name: str
    supported: bool
    source_uri: str
    details: dict


@dataclass(frozen=True)
class ReadinessCheck:
    name: str
    passed: bool
    severity: str
    message: str


class RedfishVendorPlugin(Protocol):
    name: str
    priority: int

    def matches(self, resources: dict[str, dict]) -> bool: ...

    def normalize_inventory(self, resources: dict[str, dict]) -> list[InventoryRecord]: ...

    def normalize_firmware(self, resources: dict[str, dict]) -> list[FirmwareRecord]: ...

    def normalize_telemetry(self, resources: dict[str, dict]) -> list[TelemetryMetric]: ...

    def normalize_capabilities(self, resources: dict[str, dict]) -> list[CapabilityRecord]: ...

    def firmware_readiness_checks(self, plan: dict, resources: dict[str, dict]) -> list[ReadinessCheck]: ...


import re

from app.plugins.base import CapabilityRecord, FirmwareRecord, InventoryRecord, ReadinessCheck, TelemetryMetric


NVIDIA_MARKERS = ("nvidia", "dgx", "hgx", "gb200", "gb300", "b200", "h100", "h200", "igx")


class NvidiaGpuRedfishPlugin:
    name = "nvidia_gpu"
    priority = 10

    def matches(self, resources: dict[str, dict]) -> bool:
        haystack = " ".join(_flatten_text(payload) for payload in resources.values()).lower()
        return any(marker in haystack for marker in NVIDIA_MARKERS)

    def normalize_inventory(self, resources: dict[str, dict]) -> list[InventoryRecord]:
        records: list[InventoryRecord] = []
        for uri, payload in resources.items():
            component_id = str(payload.get("Id") or uri.rsplit("/", 1)[-1])
            if _looks_like_gpu_processor(uri, payload):
                metrics = payload.get("EnvironmentMetrics") or {}
                records.append(
                    InventoryRecord(
                        record_type="gpu",
                        component_id=component_id,
                        source_uri=uri,
                        values={
                            "model": payload.get("Model") or payload.get("ProcessorArchitecture"),
                            "serial_number": payload.get("SerialNumber"),
                            "firmware_version": payload.get("FirmwareVersion"),
                            "health": (payload.get("Status") or {}).get("Health"),
                            "state": (payload.get("Status") or {}).get("State"),
                            "environment_metrics": metrics,
                        },
                    )
                )
            elif any(token in component_id.lower() for token in ["hgx", "nvswitch", "bluefield", "connectx"]):
                records.append(
                    InventoryRecord(
                        record_type="nvidia_component",
                        component_id=component_id,
                        source_uri=uri,
                        values={"name": payload.get("Name"), "raw_type": payload.get("@odata.type")},
                    )
                )
        return records

    def normalize_firmware(self, resources: dict[str, dict]) -> list[FirmwareRecord]:
        records: list[FirmwareRecord] = []
        for uri, payload in resources.items():
            if "/FirmwareInventory/" not in uri and "/SoftwareInventory/" not in uri:
                continue
            component_id = str(payload.get("Id") or uri.rsplit("/", 1)[-1])
            records.append(
                FirmwareRecord(
                    component_id=component_id,
                    component_class=map_firmware_component_class(component_id),
                    display_name=str(payload.get("Name") or component_id),
                    version=payload.get("Version"),
                    source_uri=uri,
                    updateable=bool(payload.get("Updateable", False)),
                    raw=payload,
                )
            )
        return records

    def normalize_telemetry(self, resources: dict[str, dict]) -> list[TelemetryMetric]:
        metrics: list[TelemetryMetric] = []
        for uri, payload in resources.items():
            metric_values = payload.get("MetricValues")
            if isinstance(metric_values, list):
                for item in metric_values:
                    metric = _metric_from_value(uri, item)
                    if metric:
                        metrics.append(metric)
            for raw_name, raw_value in payload.items():
                if _looks_like_nvidia_power_metric(raw_name):
                    metrics.append(
                        TelemetryMetric(
                            component_type="gpu",
                            component_id=_component_id_from_metric(raw_name),
                            metric_name=_normalize_metric_name(raw_name),
                            raw_metric_name=raw_name,
                            value=float(raw_value),
                            unit="W",
                            source_uri=uri,
                        )
                    )
        return metrics

    def normalize_capabilities(self, resources: dict[str, dict]) -> list[CapabilityRecord]:
        return [
            CapabilityRecord(
                name="nvidia_gpu_inventory",
                supported=any(_looks_like_gpu_processor(uri, payload) for uri, payload in resources.items()),
                source_uri="/redfish/v1/Systems",
                details={},
            ),
            CapabilityRecord(
                name="nvidia_firmware_inventory",
                supported=any("/FirmwareInventory/" in uri for uri in resources),
                source_uri="/redfish/v1/UpdateService/FirmwareInventory",
                details={},
            ),
            CapabilityRecord(
                name="nvidia_gpu_telemetry",
                supported=any("gpuPower" in str(payload) or "MetricValues" in payload for payload in resources.values()),
                source_uri="/redfish/v1/TelemetryService",
                details={},
            ),
        ]

    def firmware_readiness_checks(self, plan: dict, resources: dict[str, dict]) -> list[ReadinessCheck]:
        component_class = plan.get("component_class")
        firmware_records = self.normalize_firmware(resources)
        matching_components = [record for record in firmware_records if record.component_class == component_class]
        return [
            ReadinessCheck(
                name="nvidia_platform_detected",
                passed=self.matches(resources),
                severity="blocker",
                message="Detected resources must match an NVIDIA GPU platform.",
            ),
            ReadinessCheck(
                name="target_component_exists",
                passed=bool(matching_components),
                severity="blocker",
                message=f"FirmwareInventory must expose a {component_class} target.",
            ),
            ReadinessCheck(
                name="inventory_fresh",
                passed=bool(resources),
                severity="blocker",
                message="Firmware inventory must be refreshed before planning.",
            ),
        ]


def map_firmware_component_class(component_id: str) -> str:
    name = component_id.lower()
    patterns = [
        (r"^hgx|gpu|tray|baseboard", "gpu_tray"),
        (r"erot", "erot"),
        (r"hostbmc|bmc", "bmc"),
        (r"hostbios|bios", "bios"),
        (r"cpld", "cpld"),
        (r"pcieswitch", "pcie_switch"),
        (r"pcieretimer", "pcie_retimer"),
        (r"psu", "psu"),
        (r"nvswitch|nvlink", "nvlink_switch"),
        (r"hmc", "hmc"),
        (r"bluefield|connectx|nic", "nic"),
    ]
    for pattern, component_class in patterns:
        if re.search(pattern, name):
            return component_class
    return "unknown"


def _looks_like_gpu_processor(uri: str, payload: dict) -> bool:
    text = f"{uri} {payload.get('Id', '')} {payload.get('Name', '')} {payload.get('ProcessorType', '')}".lower()
    return "gpu" in text or "sxm" in text


def _flatten_text(payload: object) -> str:
    if isinstance(payload, dict):
        return " ".join(_flatten_text(value) for value in payload.values())
    if isinstance(payload, list):
        return " ".join(_flatten_text(value) for value in payload)
    return str(payload)


def _metric_from_value(uri: str, item: dict) -> TelemetryMetric | None:
    raw_name = str(item.get("MetricId") or item.get("MetricProperty") or "")
    if not raw_name:
        return None
    value = item.get("MetricValue")
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    return TelemetryMetric(
        component_type="gpu" if "gpu" in raw_name.lower() else "unknown",
        component_id=_component_id_from_metric(raw_name),
        metric_name=_normalize_metric_name(raw_name),
        raw_metric_name=raw_name,
        value=numeric_value,
        unit=item.get("MetricValueUnit") or item.get("Units"),
        source_uri=uri,
    )


def _normalize_metric_name(raw_name: str) -> str:
    name = raw_name.lower()
    if "avg" in name and "power" in name:
        return "average_power_watts"
    if "limit" in name and "power" in name:
        return "power_limit_watts"
    if "max" in name and "power" in name:
        return "max_power_watts"
    if "min" in name and "power" in name:
        return "min_power_watts"
    return re.sub(r"[^a-z0-9]+", "_", name).strip("_")


def _component_id_from_metric(raw_name: str) -> str:
    gpu_match = re.search(r"\bGPU[_\-/ ]?(\d+)", raw_name, re.IGNORECASE)
    if gpu_match:
        return f"GPU_{gpu_match.group(1)}"
    nvidia_power_match = re.search(r"gpuPower(?:Capabilities)?(?:_avg|Limit|Min|Max)?[_-]?(\d+)$", raw_name, re.IGNORECASE)
    if nvidia_power_match:
        return f"GPU_{nvidia_power_match.group(1)}"
    generic_index = re.search(r"[_-](\d+)$", raw_name)
    return f"GPU_{generic_index.group(1)}" if generic_index else "unknown"


def _looks_like_nvidia_power_metric(raw_name: str) -> bool:
    return bool(
        re.match(
            r"^gpuPower(?:_avg|Limit|CapabilitiesMin|CapabilitiesMax|Min|Max)?[_-]?\d+$",
            raw_name,
            re.IGNORECASE,
        )
    )

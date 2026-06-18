from app.plugins.base import CapabilityRecord, FirmwareRecord, InventoryRecord, ReadinessCheck, TelemetryMetric


class GenericRedfishPlugin:
    name = "generic_redfish"
    priority = 1000

    def matches(self, resources: dict[str, dict]) -> bool:
        return bool(resources)

    def normalize_inventory(self, resources: dict[str, dict]) -> list[InventoryRecord]:
        records: list[InventoryRecord] = []
        for uri, payload in resources.items():
            if any(kind in uri for kind in ["/Systems/", "/Managers/", "/Chassis/"]):
                records.append(
                    InventoryRecord(
                        record_type="redfish_resource",
                        component_id=str(payload.get("Id") or uri.rsplit("/", 1)[-1]),
                        source_uri=uri,
                        values={
                            "name": payload.get("Name"),
                            "model": payload.get("Model"),
                            "serial_number": payload.get("SerialNumber"),
                            "health": (payload.get("Status") or {}).get("Health"),
                            "state": (payload.get("Status") or {}).get("State"),
                        },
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
                    component_class="unknown",
                    display_name=str(payload.get("Name") or component_id),
                    version=payload.get("Version"),
                    source_uri=uri,
                    updateable=bool(payload.get("Updateable", False)),
                    raw=payload,
                )
            )
        return records

    def normalize_telemetry(self, resources: dict[str, dict]) -> list[TelemetryMetric]:
        return []

    def normalize_capabilities(self, resources: dict[str, dict]) -> list[CapabilityRecord]:
        return [
            CapabilityRecord(
                name=service.strip("/"),
                supported=service in resources,
                source_uri=service,
                details={},
            )
            for service in [
                "/redfish/v1/Systems",
                "/redfish/v1/Managers",
                "/redfish/v1/Chassis",
                "/redfish/v1/UpdateService",
                "/redfish/v1/TaskService",
                "/redfish/v1/EventService",
                "/redfish/v1/TelemetryService",
            ]
        ]

    def firmware_readiness_checks(self, plan: dict, resources: dict[str, dict]) -> list[ReadinessCheck]:
        return [
            ReadinessCheck(
                name="generic_target_known",
                passed=bool(plan.get("component_class")),
                severity="blocker",
                message="Target component class must be resolved before firmware planning.",
            )
        ]


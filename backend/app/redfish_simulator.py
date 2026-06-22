from __future__ import annotations

from copy import deepcopy
from typing import Any

from fastapi import Body, FastAPI, HTTPException

app = FastAPI(title="Redfish Controller Simulator", version="0.1.0")

SERVICE_ROOT_UUID = "9f94d4c6-9f30-493f-9fcb-1f62ad5c2f001"
SYSTEM_URI = "/redfish/v1/Systems/HGX_Baseboard_0"
ALLOWABLE_RESET_TYPES = {"On", "ForceOff", "GracefulShutdown", "GracefulRestart", "ForceRestart"}


def collection(uri: str, members: list[str], name: str) -> dict[str, Any]:
    return {
        "@odata.id": uri,
        "@odata.type": "#Collection.Collection",
        "Name": name,
        "Members@odata.count": len(members),
        "Members": [{"@odata.id": member} for member in members],
    }


RESOURCES: dict[str, dict[str, Any]] = {
    "/redfish/v1/": {
        "@odata.id": "/redfish/v1/",
        "@odata.type": "#ServiceRoot.v1_16_0.ServiceRoot",
        "Id": "RootService",
        "Name": "Redfish Simulator Service",
        "RedfishVersion": "1.16.0",
        "UUID": SERVICE_ROOT_UUID,
        "Vendor": "NVIDIA",
        "Product": "NVIDIA DGX H100",
        "HostName": "sim-dgx-h100-01",
        "Systems": {"@odata.id": "/redfish/v1/Systems"},
        "Chassis": {"@odata.id": "/redfish/v1/Chassis"},
        "Managers": {"@odata.id": "/redfish/v1/Managers"},
        "UpdateService": {"@odata.id": "/redfish/v1/UpdateService"},
        "TelemetryService": {"@odata.id": "/redfish/v1/TelemetryService"},
        "EventService": {"@odata.id": "/redfish/v1/EventService"},
        "AccountService": {"@odata.id": "/redfish/v1/AccountService"},
        "SessionService": {"@odata.id": "/redfish/v1/SessionService"},
        "TaskService": {"@odata.id": "/redfish/v1/TaskService"},
        "Oem": {"NVIDIA": {"Platform": "DGX", "GpuTrayCount": 1}},
    },
    "/redfish/v1/Systems": collection("/redfish/v1/Systems", [SYSTEM_URI], "Computer Systems"),
    SYSTEM_URI: {
        "@odata.id": SYSTEM_URI,
        "@odata.type": "#ComputerSystem.v1_20_0.ComputerSystem",
        "Id": "HGX_Baseboard_0",
        "Name": "NVIDIA HGX Baseboard",
        "Manufacturer": "NVIDIA",
        "Model": "DGX H100",
        "SerialNumber": "SIMDGXH1000001",
        "UUID": SERVICE_ROOT_UUID,
        "PowerState": "On",
        "Status": {"State": "Enabled", "Health": "OK"},
        "Processors": {"@odata.id": f"{SYSTEM_URI}/Processors"},
        "Bios": {"@odata.id": f"{SYSTEM_URI}/Bios"},
        "EthernetInterfaces": {"@odata.id": f"{SYSTEM_URI}/EthernetInterfaces"},
        "Links": {
            "ManagedBy": [{"@odata.id": "/redfish/v1/Managers/BMC_0"}],
            "Chassis": [{"@odata.id": "/redfish/v1/Chassis/HGX_Baseboard_0"}],
        },
        "Actions": {
            "#ComputerSystem.Reset": {
                "target": f"{SYSTEM_URI}/Actions/ComputerSystem.Reset",
                "ResetType@Redfish.AllowableValues": sorted(ALLOWABLE_RESET_TYPES),
            }
        },
        "Oem": {"NVIDIA": {"GpuCount": 8, "Fabric": "NVLink"}},
    },
    f"{SYSTEM_URI}/Processors": collection(
        f"{SYSTEM_URI}/Processors",
        [f"{SYSTEM_URI}/Processors/GPU_{index}" for index in range(8)],
        "Processors",
    ),
    f"{SYSTEM_URI}/Bios": {
        "@odata.id": f"{SYSTEM_URI}/Bios",
        "@odata.type": "#Bios.v1_2_0.Bios",
        "Id": "Bios",
        "Name": "BIOS",
        "AttributeRegistry": "NvidiaBiosAttributeRegistry.v1_0_0",
        "Attributes": {"BootMode": "Uefi", "SriovGlobalEnable": "Enabled"},
        "@Redfish.Settings": {"SettingsObject": {"@odata.id": f"{SYSTEM_URI}/Bios/Settings"}},
    },
    f"{SYSTEM_URI}/Bios/Settings": {
        "@odata.id": f"{SYSTEM_URI}/Bios/Settings",
        "@odata.type": "#Bios.v1_2_0.Bios",
        "Id": "BiosSettings",
        "Name": "BIOS Pending Settings",
        "Attributes": {"BootMode": "Uefi", "SriovGlobalEnable": "Enabled"},
    },
    f"{SYSTEM_URI}/EthernetInterfaces": collection(
        f"{SYSTEM_URI}/EthernetInterfaces",
        [f"{SYSTEM_URI}/EthernetInterfaces/NIC_0"],
        "Ethernet Interfaces",
    ),
    f"{SYSTEM_URI}/EthernetInterfaces/NIC_0": {
        "@odata.id": f"{SYSTEM_URI}/EthernetInterfaces/NIC_0",
        "@odata.type": "#EthernetInterface.v1_12_0.EthernetInterface",
        "Id": "NIC_0",
        "Name": "Management Ethernet",
        "MACAddress": "02:42:ac:11:00:02",
        "Status": {"State": "Enabled", "Health": "OK"},
    },
    "/redfish/v1/Chassis": collection(
        "/redfish/v1/Chassis",
        ["/redfish/v1/Chassis/HGX_Baseboard_0"],
        "Chassis",
    ),
    "/redfish/v1/Chassis/HGX_Baseboard_0": {
        "@odata.id": "/redfish/v1/Chassis/HGX_Baseboard_0",
        "@odata.type": "#Chassis.v1_24_0.Chassis",
        "Id": "HGX_Baseboard_0",
        "Name": "NVIDIA HGX Baseboard Chassis",
        "ChassisType": "Module",
        "Manufacturer": "NVIDIA",
        "Model": "HGX H100 8-GPU",
        "Status": {"State": "Enabled", "Health": "OK"},
    },
    "/redfish/v1/Managers": collection(
        "/redfish/v1/Managers",
        ["/redfish/v1/Managers/BMC_0"],
        "Managers",
    ),
    "/redfish/v1/Managers/BMC_0": {
        "@odata.id": "/redfish/v1/Managers/BMC_0",
        "@odata.type": "#Manager.v1_20_0.Manager",
        "Id": "BMC_0",
        "Name": "Host BMC",
        "ManagerType": "BMC",
        "FirmwareVersion": "24.05.1",
        "Status": {"State": "Enabled", "Health": "OK"},
    },
    "/redfish/v1/UpdateService": {
        "@odata.id": "/redfish/v1/UpdateService",
        "@odata.type": "#UpdateService.v1_14_0.UpdateService",
        "Id": "UpdateService",
        "Name": "Update Service",
        "ServiceEnabled": True,
        "FirmwareInventory": {"@odata.id": "/redfish/v1/UpdateService/FirmwareInventory"},
        "SoftwareInventory": {"@odata.id": "/redfish/v1/UpdateService/SoftwareInventory"},
    },
    "/redfish/v1/UpdateService/FirmwareInventory": collection(
        "/redfish/v1/UpdateService/FirmwareInventory",
        [
            "/redfish/v1/UpdateService/FirmwareInventory/HGX_0",
            "/redfish/v1/UpdateService/FirmwareInventory/HostBMC_0",
            "/redfish/v1/UpdateService/FirmwareInventory/HostBIOS_0",
            "/redfish/v1/UpdateService/FirmwareInventory/EROT_BMC_0",
            "/redfish/v1/UpdateService/FirmwareInventory/NVSwitch_0",
        ],
        "Firmware Inventory",
    ),
    "/redfish/v1/UpdateService/SoftwareInventory": collection(
        "/redfish/v1/UpdateService/SoftwareInventory",
        [],
        "Software Inventory",
    ),
    "/redfish/v1/TelemetryService": {
        "@odata.id": "/redfish/v1/TelemetryService",
        "@odata.type": "#TelemetryService.v1_3_0.TelemetryService",
        "Id": "TelemetryService",
        "Name": "Telemetry Service",
        "ServiceEnabled": True,
        "MetricReports": {"@odata.id": "/redfish/v1/TelemetryService/MetricReports"},
    },
    "/redfish/v1/TelemetryService/MetricReports": collection(
        "/redfish/v1/TelemetryService/MetricReports",
        ["/redfish/v1/TelemetryService/MetricReports/GPU"],
        "Metric Reports",
    ),
    "/redfish/v1/TelemetryService/MetricReports/GPU": {
        "@odata.id": "/redfish/v1/TelemetryService/MetricReports/GPU",
        "@odata.type": "#MetricReport.v1_6_0.MetricReport",
        "Id": "GPU",
        "Name": "GPU Metrics",
        "MetricValues": [
            {
                "MetricId": "GPU_0_PowerWatts",
                "MetricValue": "412",
                "MetricValueUnit": "W",
            },
            {
                "MetricId": "GPU_1_PowerWatts",
                "MetricValue": "398",
                "MetricValueUnit": "W",
            },
        ],
        "gpuPower_avg_0": 412.0,
        "gpuPowerLimit_0": 700,
    },
    "/redfish/v1/EventService": {
        "@odata.id": "/redfish/v1/EventService",
        "@odata.type": "#EventService.v1_10_0.EventService",
        "Id": "EventService",
        "Name": "Event Service",
        "ServiceEnabled": True,
    },
    "/redfish/v1/AccountService": {
        "@odata.id": "/redfish/v1/AccountService",
        "@odata.type": "#AccountService.v1_17_0.AccountService",
        "Id": "AccountService",
        "Name": "Account Service",
        "ServiceEnabled": True,
    },
    "/redfish/v1/SessionService": {
        "@odata.id": "/redfish/v1/SessionService",
        "@odata.type": "#SessionService.v1_2_0.SessionService",
        "Id": "SessionService",
        "Name": "Session Service",
        "ServiceEnabled": True,
        "Sessions": {"@odata.id": "/redfish/v1/SessionService/Sessions"},
    },
    "/redfish/v1/TaskService": {
        "@odata.id": "/redfish/v1/TaskService",
        "@odata.type": "#TaskService.v1_3_0.TaskService",
        "Id": "TaskService",
        "Name": "Task Service",
        "ServiceEnabled": True,
        "Tasks": {"@odata.id": "/redfish/v1/TaskService/Tasks"},
    },
    "/redfish/v1/TaskService/Tasks": collection(
        "/redfish/v1/TaskService/Tasks",
        ["/redfish/v1/TaskService/Tasks/Reset-1"],
        "Tasks",
    ),
    "/redfish/v1/TaskService/Tasks/Reset-1": {
        "@odata.id": "/redfish/v1/TaskService/Tasks/Reset-1",
        "@odata.type": "#Task.v1_7_0.Task",
        "Id": "Reset-1",
        "Name": "Simulated Reset",
        "TaskState": "Completed",
        "TaskStatus": "OK",
        "PercentComplete": 100,
    },
}

for index in range(8):
    RESOURCES[f"{SYSTEM_URI}/Processors/GPU_{index}"] = {
        "@odata.id": f"{SYSTEM_URI}/Processors/GPU_{index}",
        "@odata.type": "#Processor.v1_20_0.Processor",
        "Id": f"GPU_{index}",
        "Name": f"NVIDIA H100 SXM GPU {index}",
        "ProcessorType": "GPU",
        "Manufacturer": "NVIDIA",
        "Model": "NVIDIA H100 80GB HBM3",
        "FirmwareVersion": "96.00.99.00.01",
        "Status": {"State": "Enabled", "Health": "OK"},
        "Oem": {"NVIDIA": {"SXM": index, "MemoryGiB": 80}},
    }

for component_id, version in {
    "HGX_0": "1.7.0",
    "HostBMC_0": "24.05.1",
    "HostBIOS_0": "2.4.3",
    "EROT_BMC_0": "01.05.07",
    "NVSwitch_0": "3.2.1",
}.items():
    RESOURCES[f"/redfish/v1/UpdateService/FirmwareInventory/{component_id}"] = {
        "@odata.id": f"/redfish/v1/UpdateService/FirmwareInventory/{component_id}",
        "@odata.type": "#SoftwareInventory.v1_10_0.SoftwareInventory",
        "Id": component_id,
        "Name": component_id.replace("_", " "),
        "Version": version,
        "Status": {"State": "Enabled", "Health": "OK"},
    }


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/redfish/v1")
@app.get("/redfish/v1/")
async def service_root() -> dict[str, Any]:
    return deepcopy(RESOURCES["/redfish/v1/"])


@app.post(f"{SYSTEM_URI}/Actions/ComputerSystem.Reset")
async def reset_system(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    reset_type = payload.get("ResetType", "GracefulRestart")
    if reset_type not in ALLOWABLE_RESET_TYPES:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "Base.1.18.PropertyValueNotInList",
                    "message": "ResetType is not an allowable value.",
                    "@Message.ExtendedInfo": [
                        {
                            "MessageId": "Base.1.18.PropertyValueNotInList",
                            "MessageArgs": ["ResetType", str(reset_type)],
                        }
                    ],
                }
            },
        )
    return {
        "@odata.id": "/redfish/v1/TaskService/Tasks/Reset-1",
        "Id": "Reset-1",
        "Name": "Simulated Reset",
        "TaskState": "Completed",
        "ResetType": reset_type,
    }


@app.get("/redfish/v1/{resource_path:path}")
async def get_resource(resource_path: str) -> dict[str, Any]:
    uri = f"/redfish/v1/{resource_path}".rstrip("/")
    payload = RESOURCES.get(uri)
    if payload is None:
        raise HTTPException(status_code=404, detail="Redfish resource not found")
    return deepcopy(payload)

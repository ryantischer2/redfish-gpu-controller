from app.plugins.nvidia_gpu import NvidiaGpuRedfishPlugin, map_firmware_component_class


def test_nvidia_plugin_matches_dgx_like_payload() -> None:
    resources = {
        "/redfish/v1/": {"Product": "NVIDIA DGX H100", "RedfishVersion": "1.16.0"},
        "/redfish/v1/Systems/HGX_Baseboard_0/Processors/GPU_0": {
            "Id": "GPU_0",
            "Name": "NVIDIA H100 GPU",
            "ProcessorType": "GPU",
        },
    }

    assert NvidiaGpuRedfishPlugin().matches(resources)


def test_nvidia_firmware_component_mapping() -> None:
    assert map_firmware_component_class("HGX_0") == "gpu_tray"
    assert map_firmware_component_class("HostBMC_0") == "bmc"
    assert map_firmware_component_class("HostBIOS_0") == "bios"
    assert map_firmware_component_class("EROT_BMC_0") == "erot"
    assert map_firmware_component_class("NVSwitch_0") == "nvlink_switch"


def test_nvidia_power_metrics_normalize_numbered_gpu_fields() -> None:
    resources = {
        "/redfish/v1/TelemetryService/MetricReports/GPU": {
            "gpuPower_avg_0": 412.5,
            "gpuPowerLimit_0": 700,
            "gpuPowerCapabilitiesMin_1": 150,
            "gpuPowerCapabilitiesMax_1": 800,
        }
    }

    metrics = NvidiaGpuRedfishPlugin().normalize_telemetry(resources)

    assert {(metric.component_id, metric.metric_name, metric.value) for metric in metrics} == {
        ("GPU_0", "average_power_watts", 412.5),
        ("GPU_0", "power_limit_watts", 700.0),
        ("GPU_1", "min_power_watts", 150.0),
        ("GPU_1", "max_power_watts", 800.0),
    }


def test_nvidia_metric_values_normalize_gpu_component_id() -> None:
    resources = {
        "/redfish/v1/TelemetryService/MetricReports/GPU": {
            "MetricValues": [
                {
                    "MetricId": "GPU_7_PowerWatts",
                    "MetricValue": "521",
                    "MetricValueUnit": "W",
                }
            ]
        }
    }

    metric = NvidiaGpuRedfishPlugin().normalize_telemetry(resources)[0]

    assert metric.component_id == "GPU_7"
    assert metric.metric_name == "gpu_7_powerwatts"

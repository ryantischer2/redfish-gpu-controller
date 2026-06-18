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


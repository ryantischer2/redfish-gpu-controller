import pytest

from app.services.redfish_operations import RedfishOperationPlanningError, build_operation_requests


SYSTEM_RESOURCE = {
    "@odata.type": "#ComputerSystem.v1_20_0.ComputerSystem",
    "Actions": {
        "#ComputerSystem.Reset": {
            "target": "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset",
            "ResetType@Redfish.AllowableValues": ["On", "ForceOff", "PowerCycle"],
        }
    },
    "Bios": {"@odata.id": "/redfish/v1/Systems/1/Bios"},
}


def test_power_cycle_uses_discovered_reset_action_and_allowable_value() -> None:
    requests = build_operation_requests(
        operation="power_cycle",
        parameters={},
        resources={"/redfish/v1/Systems/1": SYSTEM_RESOURCE},
    )

    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].uri == "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset"
    assert requests[0].body == {"ResetType": "PowerCycle"}


def test_operation_planning_rejects_escaped_action_target() -> None:
    system_resource = {
        "@odata.type": "#ComputerSystem.v1_20_0.ComputerSystem",
        "Actions": {
            "#ComputerSystem.Reset": {
                "target": "/redfish/v1/Systems/1/../../admin",
                "ResetType@Redfish.AllowableValues": ["PowerCycle"],
            }
        },
    }

    with pytest.raises(RedfishOperationPlanningError, match="dot segments"):
        build_operation_requests(
            operation="power_cycle",
            parameters={},
            resources={"/redfish/v1/Systems/1": system_resource},
        )


def test_boot_override_requires_explicit_target_parameter() -> None:
    with pytest.raises(RedfishOperationPlanningError, match="parameters.target"):
        build_operation_requests(
            operation="boot_override",
            parameters={},
            resources={"/redfish/v1/Systems/1": SYSTEM_RESOURCE},
        )


def test_bios_settings_uses_discovered_settings_resource() -> None:
    requests = build_operation_requests(
        operation="bios_settings",
        parameters={
            "attributes": {"ProcTurboMode": "Enabled"},
            "settings_uri": "/redfish/v1/Managers/1/../../admin",
        },
        resources={"/redfish/v1/Systems/1": SYSTEM_RESOURCE},
    )

    assert requests[0].method == "PATCH"
    assert requests[0].uri == "/redfish/v1/Systems/1/Bios/Settings"
    assert requests[0].body == {"Attributes": {"ProcTurboMode": "Enabled"}}


def test_virtual_media_attach_uses_insert_media_action() -> None:
    resources = {
        "/redfish/v1/Managers/1/VirtualMedia/CD": {
            "@odata.type": "#VirtualMedia.v1_6_0.VirtualMedia",
            "Actions": {
                "#VirtualMedia.InsertMedia": {
                    "target": "/redfish/v1/Managers/1/VirtualMedia/CD/Actions/VirtualMedia.InsertMedia"
                }
            },
        }
    }

    requests = build_operation_requests(
        operation="virtual_media_attach",
        parameters={"image": "https://example.test/boot.iso"},
        resources=resources,
    )

    assert requests[0].method == "POST"
    assert requests[0].uri == "/redfish/v1/Managers/1/VirtualMedia/CD/Actions/VirtualMedia.InsertMedia"
    assert requests[0].body == {
        "Image": "https://example.test/boot.iso",
        "Inserted": True,
        "WriteProtected": True,
    }

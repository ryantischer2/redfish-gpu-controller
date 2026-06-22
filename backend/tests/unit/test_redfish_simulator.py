from fastapi.testclient import TestClient

from app.redfish_simulator import app


def test_simulator_service_root_exposes_capabilities() -> None:
    client = TestClient(app)

    response = client.get("/redfish/v1/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["RedfishVersion"] == "1.16.0"
    assert payload["Product"] == "NVIDIA DGX H100"
    assert payload["Systems"]["@odata.id"] == "/redfish/v1/Systems"
    assert payload["TelemetryService"]["@odata.id"] == "/redfish/v1/TelemetryService"


def test_simulator_exposes_gpu_processor_and_reset_action() -> None:
    client = TestClient(app)

    system = client.get("/redfish/v1/Systems/HGX_Baseboard_0").json()
    gpu = client.get("/redfish/v1/Systems/HGX_Baseboard_0/Processors/GPU_0").json()
    reset = client.post(
        "/redfish/v1/Systems/HGX_Baseboard_0/Actions/ComputerSystem.Reset",
        json={"ResetType": "GracefulRestart"},
    ).json()

    assert system["Actions"]["#ComputerSystem.Reset"]["target"].endswith("ComputerSystem.Reset")
    assert gpu["ProcessorType"] == "GPU"
    assert gpu["Manufacturer"] == "NVIDIA"
    assert reset["TaskState"] == "Completed"
    assert reset["ResetType"] == "GracefulRestart"


def test_simulator_rejects_invalid_reset_type() -> None:
    client = TestClient(app)

    response = client.post(
        "/redfish/v1/Systems/HGX_Baseboard_0/Actions/ComputerSystem.Reset",
        json={"ResetType": "PushReallyHard"},
    )

    assert response.status_code == 400
    assert response.json()["detail"]["error"]["code"] == "Base.1.18.PropertyValueNotInList"

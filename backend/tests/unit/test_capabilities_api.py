import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import session_dep
from app.api.routes.capabilities import router as capabilities_router
from app.core.config import get_settings
from app.models import CapabilityDiff, CapabilitySnapshot


def test_capability_snapshot_route_serializes_read_model_and_validates_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    snapshot = CapabilitySnapshot(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        endpoint_id=endpoint_id,
        discovered_at=datetime(2026, 6, 23, tzinfo=UTC),
        redfish_version="1.16.0",
        vendor="NVIDIA",
        model="DGX",
        resource_count=12,
        action_count=4,
        firmware_inventory_count=8,
        telemetry_metric_count=24,
        supported_service_names=["Managers", "Systems", "UpdateService"],
        schema_type_summary={"ComputerSystem": 1},
        capability_fingerprint="a" * 64,
        raw_snapshot_hash="b" * 64,
        unknown_actions=[{"uri": "/redfish/v1/Managers/BMC/Actions/Oem.Reset"}],
    )
    app = FastAPI()
    app.include_router(capabilities_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return [snapshot]

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "capability:read",
    }

    ok_response = client.get(f"/api/v1/endpoints/{endpoint_id}/capability-snapshots?limit=1", headers=headers)

    assert ok_response.status_code == 200
    body = ok_response.json()
    assert body[0]["id"] == str(snapshot.id)
    assert body[0]["vendor"] == "NVIDIA"
    assert body[0]["supported_service_names"] == ["Managers", "Systems", "UpdateService"]
    assert body[0]["unknown_actions"][0]["uri"].endswith("Oem.Reset")
    assert "raw_snapshot_hash" not in body[0]
    for invalid_limit in ("0", "-1", "101"):
        response = client.get(f"/api/v1/endpoints/{endpoint_id}/capability-snapshots?limit={invalid_limit}", headers=headers)
        assert response.status_code == 422
    get_settings.cache_clear()


def test_capability_diff_route_rejects_cross_tenant_diff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    diff = CapabilityDiff(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        endpoint_id=uuid.uuid4(),
        before_snapshot_id=uuid.uuid4(),
        after_snapshot_id=uuid.uuid4(),
        added_resources=["/redfish/v1/TelemetryService"],
        removed_resources=[],
        changed_resources=[],
        added_actions=[],
        removed_actions=[],
        changed_action_parameters=[],
        added_firmware_components=[],
        removed_firmware_components=[],
        changed_firmware_versions=[],
        added_metrics=["GPUUtilization"],
        removed_metrics=[],
        added_oem_fields=[],
        removed_oem_fields=[],
        risk_level="warning",
        summary="New telemetry metric detected",
    )
    app = FastAPI()
    app.include_router(capabilities_router, prefix="/api/v1")

    class FakeSession:
        async def get(self, _model, key):
            if key == diff.id:
                return diff
            return None

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "capability:read",
    }

    response = client.get(f"/api/v1/capability-diffs/{diff.id}", headers=headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "capability diff not found"
    get_settings.cache_clear()

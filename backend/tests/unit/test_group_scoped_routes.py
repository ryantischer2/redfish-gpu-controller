import json
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import AuthContext, auth_context_dep, session_dep
from app.api.routes.agent import router as agent_router
from app.api.routes.capabilities import router as capabilities_router
from app.api.routes.endpoints import router as endpoints_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.tenants import router as tenants_router
from app.core.config import get_settings
from app.models import (
    AuditLog,
    CapabilitySnapshot,
    Endpoint,
    FirmwareInventoryRecord,
    FirmwareUpdatePlan,
    Job,
    NormalizedGpu,
)
from app.models.domain import EndpointStatus, FirmwarePlanStatus, JobStatus

NOW = datetime(2026, 6, 24, tzinfo=UTC)


class FakeScalarResult:
    def __init__(self, values: list):
        self._values = values

    def __iter__(self):
        return iter(self._values)

    def first(self):
        return self._values[0] if self._values else None

    def all(self) -> list:
        return self._values


class ScopedRouteSession:
    def __init__(
        self,
        *,
        endpoints: dict[uuid.UUID, Endpoint] | None = None,
        scalar_values: list[object] | None = None,
        scalar_results: list[list] | None = None,
        assert_scoped_query: bool = False,
    ) -> None:
        self.endpoints = endpoints or {}
        self.scalar_values = list(scalar_values or [])
        self.scalar_results = list(scalar_results or [])
        self.assert_scoped_query = assert_scoped_query

    async def get(self, model, key):
        if model is Endpoint:
            return self.endpoints.get(key)
        return None

    async def scalar(self, statement):
        del statement
        return self.scalar_values.pop(0) if self.scalar_values else None

    async def scalars(self, statement):
        if self.assert_scoped_query:
            rendered = str(statement)
            if "normalized_gpus" in rendered or "firmware_update_plans" in rendered:
                assert "endpoint_group_memberships" in rendered
        return FakeScalarResult(self.scalar_results.pop(0) if self.scalar_results else [])


def scoped_headers(tenant_id: uuid.UUID, permission: str) -> dict[str, str]:
    return {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": permission,
    }


def scoped_context(tenant_id: uuid.UUID, group_id: uuid.UUID, permission: str) -> AuthContext:
    return AuthContext(
        tenant_id=tenant_id,
        actor_user_id=uuid.uuid4(),
        roles=("operator",),
        permissions=frozenset({permission}),
        endpoint_group_ids=frozenset({group_id}),
    )


def app_with_session(
    router,
    *,
    session: ScopedRouteSession,
    tenant_id: uuid.UUID,
    group_id: uuid.UUID,
    permission: str,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    async def fake_session_dep():
        yield session

    async def fake_auth_context_dep():
        return scoped_context(tenant_id, group_id, permission)

    app.dependency_overrides[session_dep] = fake_session_dep
    app.dependency_overrides[auth_context_dep] = fake_auth_context_dep
    return app


@pytest.fixture(autouse=True)
def dev_header_auth(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_group_scoped_endpoint_detail_hides_out_of_scope_endpoint() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    endpoint = Endpoint(
        id=endpoint_id,
        tenant_id=tenant_id,
        hostname="hidden-bmc",
        address="10.0.0.10",
        scheme="https",
        port=443,
        verify_tls=True,
        status=EndpointStatus.reachable,
        capabilities={},
        inventory={},
        labels={},
        created_at=NOW,
        updated_at=NOW,
    )
    session = ScopedRouteSession(endpoints={endpoint_id: endpoint}, scalar_values=[None])
    app = app_with_session(
        endpoints_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="endpoint:read",
    )

    response = TestClient(app).get(
        f"/api/v1/endpoints/{endpoint_id}",
        headers=scoped_headers(tenant_id, "endpoint:read"),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "endpoint not found"


def test_group_scoped_endpoint_detail_allows_endpoint_in_scope() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    endpoint = Endpoint(
        id=endpoint_id,
        tenant_id=tenant_id,
        hostname="visible-bmc",
        address="10.0.0.11",
        scheme="https",
        port=443,
        verify_tls=True,
        status=EndpointStatus.reachable,
        capabilities={"systems": True},
        inventory={},
        labels={},
        created_at=NOW,
        updated_at=NOW,
    )
    session = ScopedRouteSession(endpoints={endpoint_id: endpoint}, scalar_values=[endpoint_id])
    app = app_with_session(
        endpoints_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="endpoint:read",
    )

    response = TestClient(app).get(
        f"/api/v1/endpoints/{endpoint_id}",
        headers=scoped_headers(tenant_id, "endpoint:read"),
    )

    assert response.status_code == 200
    assert response.json()["hostname"] == "visible-bmc"


def test_group_scoped_capability_snapshots_hide_out_of_scope_endpoint() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    session = ScopedRouteSession(scalar_values=[None])
    app = app_with_session(
        capabilities_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="capability:read",
    )

    response = TestClient(app).get(
        f"/api/v1/endpoints/{endpoint_id}/capability-snapshots",
        headers=scoped_headers(tenant_id, "capability:read"),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "endpoint not found"


def test_group_scoped_capability_snapshots_return_visible_endpoint_data() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    snapshot = CapabilitySnapshot(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        endpoint_id=endpoint_id,
        discovered_at=NOW,
        redfish_version="1.16.0",
        vendor="NVIDIA",
        model="DGX",
        resource_count=4,
        action_count=2,
        firmware_inventory_count=1,
        telemetry_metric_count=3,
        supported_service_names=["Systems"],
        schema_type_summary={},
        capability_fingerprint="a" * 64,
        raw_snapshot_hash="b" * 64,
        unknown_actions=[],
    )
    session = ScopedRouteSession(scalar_values=[endpoint_id], scalar_results=[[snapshot]])
    app = app_with_session(
        capabilities_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="capability:read",
    )

    response = TestClient(app).get(
        f"/api/v1/endpoints/{endpoint_id}/capability-snapshots",
        headers=scoped_headers(tenant_id, "capability:read"),
    )

    assert response.status_code == 200
    assert response.json()[0]["vendor"] == "NVIDIA"


def test_group_scoped_gpu_inventory_route_applies_scope() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    gpu = NormalizedGpu(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        endpoint_id=endpoint_id,
        gpu_id="GPU-0",
        redfish_uri="/redfish/v1/Chassis/HGX_0",
        model="H100",
        serial_number="GPU123",
        firmware_version="1.2.3",
        health="OK",
        state="Enabled",
        power_limit_watts=700,
        average_power_watts=400,
        max_power_watts=650,
        min_power_watts=100,
        last_seen_at=NOW,
    )
    firmware = FirmwareInventoryRecord(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        endpoint_id=endpoint_id,
        component_id="HGX_0",
        component_class="gpu_tray",
        display_name="HGX",
        source_uri="/redfish/v1/UpdateService/FirmwareInventory/HGX_0",
    )
    session = ScopedRouteSession(
        scalar_results=[[gpu], [firmware]],
        assert_scoped_query=True,
    )
    app = app_with_session(
        capabilities_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="capability:read",
    )

    response = TestClient(app).get(
        "/api/v1/gpu-inventory",
        headers=scoped_headers(tenant_id, "capability:read"),
    )

    assert response.status_code == 200
    body = response.json()
    assert [item["endpoint_id"] for item in body] == [str(endpoint_id)]
    assert body[0]["components"] == ["HGX_0"]


def test_group_scoped_firmware_plan_route_applies_scope() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    plan = FirmwareUpdatePlan(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        requested_by_user_id=uuid.uuid4(),
        status=FirmwarePlanStatus.awaiting_approval,
        target_device_ids=[str(endpoint_id)],
        component_class="gpu_tray",
        target_version="Q3",
        apply_time="maintenance_window",
        approval_required=True,
        risk_summary={"severity": "warning"},
        updated_at=NOW,
    )
    session = ScopedRouteSession(scalar_results=[[plan]], assert_scoped_query=True)
    app = app_with_session(
        agent_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="firmware:plan:read",
    )

    response = TestClient(app).get(
        "/api/v1/firmware/plans",
        headers=scoped_headers(tenant_id, "firmware:plan:read"),
    )

    assert response.status_code == 200
    assert response.json()[0]["target_device_ids"] == [str(endpoint_id)]


def test_group_scoped_job_route_hides_out_of_scope_jobs() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    visible_endpoint_id = uuid.uuid4()
    hidden_endpoint_id = uuid.uuid4()
    visible_job = Job(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        job_type="redfish.operation.advisory",
        status=JobStatus.succeeded,
        progress=100,
        parameters={"endpoint_ids": [str(visible_endpoint_id)]},
        result={},
        created_at=NOW,
        updated_at=NOW,
    )
    hidden_job = Job(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        job_type="redfish.operation.advisory",
        status=JobStatus.succeeded,
        progress=100,
        parameters={"endpoint_ids": [str(hidden_endpoint_id)]},
        result={},
        created_at=NOW,
        updated_at=NOW,
    )
    session = ScopedRouteSession(scalar_results=[[visible_job, hidden_job], [visible_endpoint_id]])
    app = app_with_session(
        jobs_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="job:read",
    )

    response = TestClient(app).get("/api/v1/jobs", headers=scoped_headers(tenant_id, "job:read"))

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [str(visible_job.id)]


def test_group_scoped_audit_route_hides_out_of_scope_logs() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    visible_endpoint_id = uuid.uuid4()
    hidden_endpoint_id = uuid.uuid4()
    visible_log = AuditLog(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        action="job.operation.create",
        resource_type="job",
        resource_id="visible",
        result="succeeded",
        sensitivity="normal",
        after={"endpoint_ids": [str(visible_endpoint_id)]},
        created_at=NOW,
    )
    hidden_log = AuditLog(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        action="job.operation.create",
        resource_type="job",
        resource_id="hidden",
        result="succeeded",
        sensitivity="normal",
        after={"endpoint_ids": [str(hidden_endpoint_id)]},
        created_at=NOW,
    )
    session = ScopedRouteSession(scalar_results=[[visible_log, hidden_log], [visible_endpoint_id]])
    app = app_with_session(
        tenants_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="audit:read",
    )

    response = TestClient(app).get("/api/v1/audit-logs", headers=scoped_headers(tenant_id, "audit:read"))

    assert response.status_code == 200
    assert [item["resource_id"] for item in response.json()] == ["visible"]


def test_audit_route_redacts_sensitive_payload_values() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    visible_endpoint_id = uuid.uuid4()
    raw_image_url = "https://redfish:image-pass@images.example.test/boot.iso?token=raw-token"
    raw_pem = "-----BEGIN CERTIFICATE-----\nraw-certificate\n-----END CERTIFICATE-----"
    audit_log = AuditLog(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        action="job.operation.create",
        resource_type="job",
        resource_id="visible",
        result="succeeded",
        sensitivity="secret",
        before={"password": "old-password"},
        after={
            "endpoint_ids": [str(visible_endpoint_id)],
            "image": raw_image_url,
            "confirmation_token": "approve-operation",
            "parameters": {
                "execution_parameters_encrypted": "ciphertext",
                "pem_bundle": raw_pem,
            },
        },
        created_at=NOW,
    )
    session = ScopedRouteSession(scalar_results=[[audit_log], [visible_endpoint_id]])
    app = app_with_session(
        tenants_router,
        session=session,
        tenant_id=tenant_id,
        group_id=group_id,
        permission="audit:read",
    )

    response = TestClient(app).get("/api/v1/audit-logs", headers=scoped_headers(tenant_id, "audit:read"))

    assert response.status_code == 200
    [payload] = response.json()
    rendered = json.dumps(payload)
    assert str(visible_endpoint_id) in rendered
    assert "redfish:image-pass" not in rendered
    assert "raw-token" not in rendered
    assert "approve-operation" not in rendered
    assert "old-password" not in rendered
    assert "ciphertext" not in rendered
    assert "raw-certificate" not in rendered
    assert payload["after"]["image"]["redacted"] is True
    assert payload["after"]["image"]["hostname"] == "images.example.test"

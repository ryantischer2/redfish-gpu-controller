import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.api.deps import AuthContext
from app.api.deps import session_dep
from app.api.routes.agent import (
    FirmwareArtifactCreate,
    _artifact_audit_payload,
    _artifact_response,
    _dashboard_response,
    _firmware_plan_list_query,
    _plan_response,
    _require_unscoped_firmware_artifact_access,
    router as agent_router,
)
from app.core.config import get_settings
from app.models import DashboardDefinition, FirmwareArtifact, FirmwareUpdatePlan
from app.models.domain import FirmwarePlanStatus
from app.services.dashboard_service import DashboardValidationError, create_dashboard_draft, validate_dashboard_definition


def test_dashboard_draft_uses_allowed_datasets() -> None:
    draft = create_dashboard_draft("Create a GPU firmware compliance dashboard", "user")

    validate_dashboard_definition(draft)
    assert draft["widgets"][0]["dataset"] == "firmware_compliance"


def test_dashboard_validator_rejects_unknown_dataset() -> None:
    with pytest.raises(DashboardValidationError):
        validate_dashboard_definition(
            {
                "widgets": [
                    {
                        "type": "table",
                        "title": "Unsafe",
                        "dataset": "raw_sql",
                    }
                ]
            }
        )


def test_dashboard_response_includes_draft_definition() -> None:
    dashboard = DashboardDefinition(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        owner_user_id=uuid.uuid4(),
        name="GPU Firmware",
        visibility="team",
        version=2,
        definition={"widgets": [{"id": "firmware", "title": "Firmware Compliance"}]},
        is_draft=True,
        updated_at=datetime(2026, 6, 22, tzinfo=UTC),
    )

    response = _dashboard_response(dashboard)

    assert response.id == dashboard.id
    assert response.name == "GPU Firmware"
    assert response.visibility == "team"
    assert response.definition["widgets"][0]["title"] == "Firmware Compliance"
    assert response.is_draft is True


def test_dashboard_draft_list_uses_read_permission_and_create_uses_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    dashboard = DashboardDefinition(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        owner_user_id=uuid.uuid4(),
        name="GPU Firmware",
        visibility="team",
        version=1,
        definition={"widgets": [{"id": "firmware", "title": "Firmware Compliance"}]},
        is_draft=True,
        updated_at=datetime(2026, 6, 22, tzinfo=UTC),
    )
    app = FastAPI()
    app.include_router(agent_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return [dashboard]

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    read_headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "dashboard:read",
    }

    list_response = client.get("/api/v1/dashboards/drafts?limit=1", headers=read_headers)
    create_response = client.post(
        "/api/v1/dashboards/drafts",
        json={"user_request": "GPU firmware report", "owner": "viewer", "visibility": "private"},
        headers=read_headers,
    )

    assert list_response.status_code == 200
    assert list_response.json()[0]["id"] == str(dashboard.id)
    assert create_response.status_code == 403
    for invalid_limit in ("0", "-1", "201"):
        response = client.get(f"/api/v1/dashboards/drafts?limit={invalid_limit}", headers=read_headers)
        assert response.status_code == 422
    get_settings.cache_clear()


def test_firmware_plan_response_includes_read_model_fields() -> None:
    plan = FirmwareUpdatePlan(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        requested_by_user_id=uuid.uuid4(),
        status=FirmwarePlanStatus.awaiting_approval,
        target_device_ids=["endpoint-1", "endpoint-2"],
        component_class="gpu_tray",
        target_version="Q3-baseline",
        apply_time="maintenance_window",
        approval_required=True,
        risk_summary={"severity": "warning", "required_actions": ["approve plan"]},
        updated_at=datetime(2026, 6, 22, tzinfo=UTC),
    )

    response = _plan_response(plan)

    assert response.id == plan.id
    assert response.status == FirmwarePlanStatus.awaiting_approval.value
    assert response.component_class == "gpu_tray"
    assert response.target_device_ids == ["endpoint-1", "endpoint-2"]
    assert response.risk_summary["severity"] == "warning"
    assert response.updated_at == plan.updated_at


def test_firmware_plan_list_query_applies_endpoint_group_scope() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()

    statement = _firmware_plan_list_query(
        tenant_id=tenant_id,
        endpoint_group_ids=frozenset({group_id}),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "EXISTS" in rendered
    assert "firmware_update_plan_items" in rendered
    assert "endpoint_group_memberships" in rendered
    assert "NOT (EXISTS" in rendered
    assert str(group_id) in rendered


def test_empty_endpoint_group_scope_lists_no_firmware_plans() -> None:
    tenant_id = uuid.uuid4()

    statement = _firmware_plan_list_query(
        tenant_id=tenant_id,
        endpoint_group_ids=frozenset(),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "false" in rendered.lower()


def test_group_scoped_membership_cannot_access_tenant_firmware_artifacts() -> None:
    with pytest.raises(HTTPException) as exc:
        _require_unscoped_firmware_artifact_access(
            AuthContext(
                tenant_id=uuid.uuid4(),
                actor_user_id=uuid.uuid4(),
                permissions=frozenset({"firmware:artifact:write"}),
                endpoint_group_ids=frozenset({uuid.uuid4()}),
            )
        )

    assert exc.value.status_code == 403


def test_firmware_artifact_response_includes_source_metadata() -> None:
    source_uri = "https://token:secret@firmware.example.invalid/dgx.bin?sig=abc123"
    artifact = FirmwareArtifact(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        name="DGX GPU tray bundle",
        version="24.09.1",
        source_type="external_url",
        source_uri=source_uri,
        compatibility={
            "component_class": "gpu_tray",
            "source_uri": source_uri,
            "constraints": [{"url": "https://secret.example.invalid/blob.bin"}],
        },
        updated_at=datetime(2026, 6, 22, tzinfo=UTC),
    )

    response = _artifact_response(artifact).model_dump()

    assert response["id"] == artifact.id
    assert response["name"] == "DGX GPU tray bundle"
    assert response["source_type"] == "external_url"
    assert response["source_summary"] == "external URL artifact"
    assert "source_uri" not in response
    assert source_uri not in str(response)
    assert response["compatibility"]["component_class"] == "gpu_tray"
    assert response["compatibility"]["source_uri"] == "[redacted]"
    assert response["compatibility"]["constraints"][0]["url"] == "[redacted]"


def test_firmware_artifact_audit_payload_redacts_source_uri() -> None:
    source_uri = "pv://tenant-secure-volume/dgx.bin"
    payload = FirmwareArtifactCreate(
        name="DGX GPU tray bundle",
        version="24.09.1",
        source_type="persistent_volume",
        source_uri=source_uri,
        compatibility={"component_class": "gpu_tray", "repository_url": "https://secret.example.invalid"},
    )

    audit_payload = _artifact_audit_payload(payload)

    assert audit_payload["source_summary"] == "persistent volume artifact"
    assert "source_uri" not in audit_payload
    assert source_uri not in str(audit_payload)
    assert audit_payload["compatibility"]["repository_url"] == "[redacted]"


def test_firmware_artifact_route_validates_limit_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    artifact = FirmwareArtifact(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name="DGX GPU tray bundle",
        version="24.09.1",
        source_type="external_url",
        source_uri="https://firmware.example.invalid/dgx.bin",
        compatibility={"component_class": "gpu_tray"},
        updated_at=datetime(2026, 6, 22, tzinfo=UTC),
    )
    app = FastAPI()
    app.include_router(agent_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return [artifact]

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "firmware:artifact:read",
    }

    ok_response = client.get("/api/v1/firmware/artifacts?limit=1", headers=headers)

    assert ok_response.status_code == 200
    assert ok_response.json()[0]["compatibility"]["component_class"] == "gpu_tray"
    assert "source_uri" not in ok_response.json()[0]
    for invalid_limit in ("0", "-1", "501"):
        response = client.get(f"/api/v1/firmware/artifacts?limit={invalid_limit}", headers=headers)
        assert response.status_code == 422
    get_settings.cache_clear()

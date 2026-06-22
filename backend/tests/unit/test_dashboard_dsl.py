import uuid
from datetime import UTC, datetime

import pytest

from app.api.routes.agent import _artifact_response, _dashboard_response, _plan_response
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

    assert response["id"] == dashboard.id
    assert response["name"] == "GPU Firmware"
    assert response["visibility"] == "team"
    assert response["definition"]["widgets"][0]["title"] == "Firmware Compliance"
    assert response["is_draft"] is True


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

    assert response["id"] == plan.id
    assert response["status"] == FirmwarePlanStatus.awaiting_approval
    assert response["component_class"] == "gpu_tray"
    assert response["target_device_ids"] == ["endpoint-1", "endpoint-2"]
    assert response["risk_summary"]["severity"] == "warning"
    assert response["updated_at"] == plan.updated_at


def test_firmware_artifact_response_includes_source_metadata() -> None:
    artifact = FirmwareArtifact(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        name="DGX GPU tray bundle",
        version="24.09.1",
        source_type="external_url",
        source_uri="https://firmware.example.invalid/dgx.bin",
        compatibility={"component_class": "gpu_tray"},
        updated_at=datetime(2026, 6, 22, tzinfo=UTC),
    )

    response = _artifact_response(artifact)

    assert response["id"] == artifact.id
    assert response["name"] == "DGX GPU tray bundle"
    assert response["source_type"] == "external_url"
    assert response["source_uri"].startswith("https://")
    assert response["compatibility"]["component_class"] == "gpu_tray"

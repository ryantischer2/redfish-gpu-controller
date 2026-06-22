import uuid
from datetime import UTC, datetime

import pytest

from app.api.routes.agent import _dashboard_response
from app.models import DashboardDefinition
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

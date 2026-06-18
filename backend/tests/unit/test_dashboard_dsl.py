import pytest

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


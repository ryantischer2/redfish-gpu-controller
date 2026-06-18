from typing import Any


ALLOWED_DATASETS = {
    "devices",
    "gpu_inventory",
    "firmware_inventory",
    "firmware_baselines",
    "firmware_compliance",
    "firmware_update_plans",
    "firmware_update_tasks",
    "device_health",
    "redfish_events",
    "redfish_tasks",
    "redfish_capabilities",
    "capability_changes",
    "telemetry_metrics",
    "audit_log",
}

ALLOWED_WIDGET_TYPES = {
    "number",
    "table",
    "bar_chart",
    "line_chart",
    "pie_chart",
    "status_grid",
    "firmware_compliance_matrix",
    "device_list",
    "event_timeline",
    "task_progress_list",
    "capability_diff_viewer",
}

ALLOWED_OPERATORS = {"=", "!=", "<", "<=", ">", ">=", "contains", "in"}


class DashboardValidationError(ValueError):
    pass


def create_dashboard_draft(user_request: str, owner: str, visibility: str = "private") -> dict[str, Any]:
    lower = user_request.lower()
    widgets: list[dict[str, Any]] = []
    if "firmware" in lower:
        widgets.append(
            {
                "type": "firmware_compliance_matrix",
                "title": "Firmware Compliance",
                "dataset": "firmware_compliance",
                "group_by": ["environment", "component_class"],
            }
        )
    if "power" in lower or "gpu" in lower:
        widgets.append(
            {
                "type": "line_chart",
                "title": "GPU Average Power",
                "dataset": "telemetry_metrics",
                "metric": "average_power_watts",
                "group_by": ["device_id", "component_id"],
                "time_range": "24h",
            }
        )
    if not widgets:
        widgets.append(
            {
                "type": "device_list",
                "title": "Devices",
                "dataset": "devices",
                "columns": ["hostname", "site", "model", "health", "last_seen_at"],
            }
        )
    draft = {
        "name": "Draft Dashboard",
        "description": user_request,
        "owner": owner,
        "visibility": visibility,
        "filters": [
            {"name": "site", "type": "multi_select", "source": "device.site"},
            {"name": "environment", "type": "multi_select", "source": "device.environment"},
        ],
        "widgets": widgets,
    }
    validate_dashboard_definition(draft)
    return draft


def validate_dashboard_definition(definition: dict[str, Any]) -> None:
    widgets = definition.get("widgets")
    if not isinstance(widgets, list) or not widgets:
        raise DashboardValidationError("dashboard must contain widgets")
    for widget in widgets:
        widget_type = widget.get("type")
        if widget_type not in ALLOWED_WIDGET_TYPES:
            raise DashboardValidationError(f"widget type is not allowed: {widget_type}")
        dataset = widget.get("dataset")
        if dataset and dataset not in ALLOWED_DATASETS:
            raise DashboardValidationError(f"dataset is not allowed: {dataset}")
        for clause in widget.get("where", []):
            if clause.get("operator") not in ALLOWED_OPERATORS:
                raise DashboardValidationError(f"operator is not allowed: {clause.get('operator')}")


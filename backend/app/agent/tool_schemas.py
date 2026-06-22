from typing import Any, Literal

from pydantic import BaseModel, Field


class SearchInventoryRequest(BaseModel):
    vendor: str | None = None
    platform_class: str | None = None
    environment: str | None = None
    site: str | None = None
    rack: str | None = None
    health: str | None = None
    tags: list[str] = []


class FirmwareSearchRequest(BaseModel):
    component_class: str | None = None
    component_name: str | None = None
    operator: Literal["=", "!=", "<", "<=", ">", ">="] | None = None
    version: str | None = None
    baseline_id: str | None = None
    vendor: str | None = None
    platform_class: str | None = None
    environment: str | None = None
    site: str | None = None


class ExploreDeviceRequest(BaseModel):
    device_id: str
    mode: Literal["light", "full", "post_update"] = "light"


class CompareCapabilitiesRequest(BaseModel):
    device_id: str
    before_snapshot_id: str | None = None
    after_snapshot_id: str | None = None
    time_range: str | None = None


class CreateFirmwareUpdatePlanRequest(BaseModel):
    target_device_ids: list[str] = Field(min_length=1)
    component_class: str
    target_version: str
    firmware_image_id: str
    apply_time: Literal["immediate", "on_reset", "maintenance_window"]
    maintenance_window_id: str | None = None
    allow_downgrade: bool = False
    allow_force_update: bool = False


class ApproveFirmwareUpdatePlanRequest(BaseModel):
    plan_id: str
    approval_comment: str | None = None


class StartFirmwareUpdatePlanRequest(BaseModel):
    plan_id: str


class GetFirmwareUpdateStatusRequest(BaseModel):
    plan_id: str


class CreateDashboardDraftRequest(BaseModel):
    user_request: str
    owner: str
    visibility: Literal["private", "team", "global"] = "private"


class SaveDashboardRequest(BaseModel):
    draft_id: str
    name: str


class RunReportRequest(BaseModel):
    report_id: str
    parameters: dict[str, Any] = {}
    output_format: Literal["html", "pdf", "csv", "json"] = "html"


class PolicyDecision(BaseModel):
    allowed: bool
    requires_approval: bool
    severity: Literal["info", "warning", "blocker"]
    reasons: list[str]
    required_actions: list[str] = []


class AgentMessageRequest(BaseModel):
    message: str
    tenant_id: str | None = None
    user_id: str | None = None


class PlannedToolCall(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    risk: Literal["read", "write", "firmware", "dashboard"] = "read"


class AgentPlanResponse(BaseModel):
    intent: str
    safe_to_execute: bool
    requires_approval: bool
    response: str
    tool_calls: list[PlannedToolCall]
    policy: PolicyDecision | None = None

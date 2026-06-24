import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import false, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.planner import plan_user_message
from app.agent.tool_schemas import (
    AgentMessageRequest,
    AgentPlanResponse,
    CreateDashboardDraftRequest,
    CreateFirmwareUpdatePlanRequest,
)
from app.api.deps import AuthContext, actor_user_id_dep, auth_context_dep, require_permission, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.models import (
    AgentPlan,
    DashboardDefinition,
    EndpointGroupMembership,
    FirmwareArtifact,
    FirmwareUpdatePlan,
    FirmwareUpdatePlanItem,
)
from app.services.audit import record_audit
from app.services.dashboard_service import DashboardValidationError, create_dashboard_draft
from app.services.endpoint_scope import apply_endpoint_group_scope
from app.services.firmware_planner import create_firmware_plan

router = APIRouter()


class FirmwareArtifactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    version: str | None = Field(default=None, max_length=120)
    source_type: Literal["external_url", "persistent_volume"] = "external_url"
    source_uri: str = Field(min_length=1)
    compatibility: dict = Field(default_factory=dict)


class FirmwareArtifactRead(BaseModel):
    id: uuid.UUID
    name: str
    version: str | None
    source_type: str
    source_summary: str
    compatibility: dict
    updated_at: datetime


class FirmwarePlanRead(BaseModel):
    id: uuid.UUID
    status: str
    component_class: str
    target_version: str
    target_device_ids: list[str]
    apply_time: str
    approval_required: bool
    risk_summary: dict
    updated_at: datetime


class DashboardDraftRead(BaseModel):
    id: uuid.UUID
    name: str
    visibility: str
    version: int
    definition: dict
    is_draft: bool
    updated_at: datetime


class DashboardDraftCreateResponse(BaseModel):
    id: uuid.UUID
    definition: dict
    validation: dict


class AgentPlanRead(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    message: str
    intent: str
    safe_to_execute: bool
    requires_approval: bool
    response: str
    tool_calls: list[dict]
    policy: dict | None = None
    created_at: datetime


@router.post("/agent/plan", response_model=AgentPlanResponse)
async def create_agent_plan(
    payload: AgentMessageRequest,
    _permission: None = Depends(require_permission("agent:plan:create")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> AgentPlanResponse:
    if not get_settings().agent_enabled:
        raise HTTPException(status_code=403, detail="agent is disabled")
    _reject_agent_context_mismatch(payload, tenant_id, actor_user_id)
    response = plan_user_message(payload.message)
    plan = AgentPlan(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        message=payload.message,
        intent=response.intent,
        safe_to_execute=response.safe_to_execute,
        requires_approval=response.requires_approval,
        response=response.response,
        tool_calls=[tool.model_dump(mode="json") for tool in response.tool_calls],
        policy=response.policy.model_dump(mode="json") if response.policy else None,
    )
    session.add(plan)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="agent.plan.create",
        resource_type="agent_plan",
        resource_id=str(plan.id),
        after={
            "message_length": len(payload.message),
            "intent": response.intent,
            "safe_to_execute": response.safe_to_execute,
            "requires_approval": response.requires_approval,
            "tool_names": [tool.tool_name for tool in response.tool_calls],
            "policy": response.policy.model_dump(mode="json") if response.policy else None,
        },
    )
    await session.commit()
    return response


@router.get("/agent/plans", response_model=list[AgentPlanRead])
async def list_agent_plans(
    _permission: None = Depends(require_permission("agent:plan:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=25, ge=1, le=100),
) -> list[AgentPlanRead]:
    if not get_settings().agent_enabled:
        raise HTTPException(status_code=403, detail="agent is disabled")
    statement = select(AgentPlan).where(AgentPlan.tenant_id == tenant_id)
    if not _can_read_tenant_agent_history(auth_context):
        if auth_context.actor_user_id is None:
            return []
        statement = statement.where(AgentPlan.actor_user_id == auth_context.actor_user_id)
    result = await session.scalars(
        statement.order_by(AgentPlan.created_at.desc(), AgentPlan.id.desc()).limit(limit)
    )
    return [_agent_plan_response(plan) for plan in result]


@router.post("/firmware/plans", response_model=FirmwarePlanRead)
async def create_firmware_update_plan(
    payload: CreateFirmwareUpdatePlanRequest,
    _permission: None = Depends(require_permission("firmware:plan:create")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> FirmwarePlanRead:
    try:
        plan = await create_firmware_plan(
            session,
            tenant_id=tenant_id,
            requested_by_user_id=actor_user_id,
            request=payload,
            endpoint_group_ids=auth_context.endpoint_group_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="firmware.plan.create",
        resource_type="firmware_update_plan",
        resource_id=str(plan.id),
        sensitivity="high_risk",
        after={"request": payload.model_dump(mode="json"), "policy": plan.risk_summary},
    )
    await session.commit()
    await session.refresh(plan)
    return _plan_response(plan)


@router.get("/firmware/artifacts", response_model=list[FirmwareArtifactRead])
async def list_firmware_artifacts(
    _permission: None = Depends(require_permission("firmware:artifact:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[FirmwareArtifactRead]:
    _require_unscoped_firmware_artifact_access(auth_context)
    result = await session.scalars(
        select(FirmwareArtifact)
        .where(FirmwareArtifact.tenant_id == tenant_id)
        .order_by(FirmwareArtifact.updated_at.desc(), FirmwareArtifact.name)
        .limit(limit)
    )
    return [_artifact_response(artifact) for artifact in result]


@router.post("/firmware/artifacts", response_model=FirmwareArtifactRead)
async def create_firmware_artifact(
    payload: FirmwareArtifactCreate,
    _permission: None = Depends(require_permission("firmware:artifact:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> FirmwareArtifactRead:
    _require_unscoped_firmware_artifact_access(auth_context)
    artifact = FirmwareArtifact(tenant_id=tenant_id, **payload.model_dump())
    session.add(artifact)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="firmware.artifact.create",
        resource_type="firmware_artifact",
        resource_id=str(artifact.id),
        sensitivity="high_risk",
        after=_artifact_audit_payload(payload),
    )
    await session.commit()
    await session.refresh(artifact)
    return _artifact_response(artifact)


@router.get("/firmware/plans", response_model=list[FirmwarePlanRead])
async def list_firmware_update_plans(
    _permission: None = Depends(require_permission("firmware:plan:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[FirmwarePlanRead]:
    result = await session.scalars(
        _firmware_plan_list_query(
            tenant_id=tenant_id,
            endpoint_group_ids=auth_context.endpoint_group_ids,
        )
        .order_by(FirmwareUpdatePlan.updated_at.desc())
        .limit(limit)
    )
    return [_plan_response(plan) for plan in result]


@router.post("/dashboards/drafts", response_model=DashboardDraftCreateResponse)
async def create_dashboard_definition_draft(
    payload: CreateDashboardDraftRequest,
    _permission: None = Depends(require_permission("dashboard:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> DashboardDraftCreateResponse:
    if not get_settings().dashboard_builder_enabled:
        raise HTTPException(status_code=403, detail="dashboard builder is disabled")
    try:
        definition = create_dashboard_draft(payload.user_request, payload.owner, payload.visibility)
    except DashboardValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    dashboard = DashboardDefinition(
        tenant_id=tenant_id,
        owner_user_id=actor_user_id,
        name=definition["name"],
        visibility=payload.visibility,
        definition=definition,
        is_draft=True,
    )
    session.add(dashboard)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="dashboard.draft.create",
        resource_type="dashboard_definition",
        resource_id=str(dashboard.id),
        after={"definition": definition},
    )
    await session.commit()
    return DashboardDraftCreateResponse(id=dashboard.id, definition=definition, validation={"ok": True})


@router.get("/dashboards/drafts", response_model=list[DashboardDraftRead])
async def list_dashboard_definition_drafts(
    _permission: None = Depends(require_permission("dashboard:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[DashboardDraftRead]:
    result = await session.scalars(
        select(DashboardDefinition)
        .where(DashboardDefinition.tenant_id == tenant_id, DashboardDefinition.is_draft.is_(True))
        .order_by(DashboardDefinition.updated_at.desc())
        .limit(limit)
    )
    return [_dashboard_response(dashboard) for dashboard in result]


def _plan_response(plan: FirmwareUpdatePlan) -> FirmwarePlanRead:
    return FirmwarePlanRead(
        id=plan.id,
        status=plan.status.value if hasattr(plan.status, "value") else str(plan.status),
        component_class=plan.component_class,
        target_version=plan.target_version,
        target_device_ids=plan.target_device_ids,
        apply_time=plan.apply_time,
        approval_required=plan.approval_required,
        risk_summary=plan.risk_summary,
        updated_at=plan.updated_at,
    )


def _firmware_plan_list_query(
    *,
    tenant_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
):
    statement = select(FirmwareUpdatePlan).where(FirmwareUpdatePlan.tenant_id == tenant_id)
    if endpoint_group_ids is None:
        return statement
    if not endpoint_group_ids:
        return statement.where(false())
    item_scope = select(FirmwareUpdatePlanItem.plan_id).where(
        FirmwareUpdatePlanItem.tenant_id == tenant_id,
        FirmwareUpdatePlanItem.plan_id == FirmwareUpdatePlan.id,
    )
    item_scope = apply_endpoint_group_scope(
        item_scope,
        tenant_id=tenant_id,
        endpoint_id_column=FirmwareUpdatePlanItem.endpoint_id,
        endpoint_group_ids=endpoint_group_ids,
    )
    out_of_scope_items = select(FirmwareUpdatePlanItem.plan_id).where(
        FirmwareUpdatePlanItem.tenant_id == tenant_id,
        FirmwareUpdatePlanItem.plan_id == FirmwareUpdatePlan.id,
        ~select(EndpointGroupMembership.endpoint_id)
        .where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.endpoint_id == FirmwareUpdatePlanItem.endpoint_id,
            EndpointGroupMembership.group_id.in_(endpoint_group_ids),
        )
        .exists(),
    )
    return statement.where(item_scope.exists(), ~out_of_scope_items.exists())


def _require_unscoped_firmware_artifact_access(auth_context: AuthContext) -> None:
    if auth_context.endpoint_group_ids is not None:
        raise HTTPException(
            status_code=403,
            detail="group-scoped membership cannot access tenant-level firmware artifacts",
        )


def _dashboard_response(dashboard: DashboardDefinition) -> DashboardDraftRead:
    return DashboardDraftRead(
        id=dashboard.id,
        name=dashboard.name,
        visibility=dashboard.visibility,
        version=dashboard.version,
        definition=dashboard.definition,
        is_draft=dashboard.is_draft,
        updated_at=dashboard.updated_at,
    )


def _artifact_response(artifact: FirmwareArtifact) -> FirmwareArtifactRead:
    return FirmwareArtifactRead(
        id=artifact.id,
        name=artifact.name,
        version=artifact.version,
        source_type=artifact.source_type,
        source_summary=_artifact_source_summary(artifact.source_type),
        compatibility=_sanitize_artifact_compatibility(artifact.compatibility),
        updated_at=artifact.updated_at,
    )


def _artifact_audit_payload(payload: FirmwareArtifactCreate) -> dict:
    return {
        "name": payload.name,
        "version": payload.version,
        "source_type": payload.source_type,
        "source_summary": _artifact_source_summary(payload.source_type),
        "compatibility": _sanitize_artifact_compatibility(payload.compatibility),
    }


def _artifact_source_summary(source_type: str) -> str:
    if source_type == "persistent_volume":
        return "persistent volume artifact"
    return "external URL artifact"


def _sanitize_artifact_compatibility(value: object) -> object:
    if isinstance(value, dict):
        sanitized = {}
        for key, item in value.items():
            if _is_sensitive_artifact_key(str(key)):
                sanitized[str(key)] = "[redacted]"
            else:
                sanitized[str(key)] = _sanitize_artifact_compatibility(item)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_artifact_compatibility(item) for item in value]
    if isinstance(value, str) and _looks_like_sensitive_artifact_value(value):
        return "[redacted]"
    return value


def _is_sensitive_artifact_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    sensitive_terms = (
        "credential",
        "password",
        "path",
        "secret",
        "source_uri",
        "token",
        "uri",
        "url",
    )
    return any(term in normalized for term in sensitive_terms)


def _looks_like_sensitive_artifact_value(value: str) -> bool:
    normalized = value.lower()
    return (
        "://" in normalized
        or normalized.startswith("/")
        or normalized.startswith("pv:")
        or "token=" in normalized
        or "sig=" in normalized
        or "signature=" in normalized
    )


def _agent_plan_response(plan: AgentPlan) -> AgentPlanRead:
    return AgentPlanRead(
        id=plan.id,
        actor_user_id=plan.actor_user_id,
        message=_agent_plan_message_summary(plan),
        intent=plan.intent,
        safe_to_execute=plan.safe_to_execute,
        requires_approval=plan.requires_approval,
        response=plan.response,
        tool_calls=_agent_plan_tool_summaries(plan.tool_calls),
        policy=plan.policy,
        created_at=plan.created_at,
    )


def _can_read_tenant_agent_history(auth_context: AuthContext) -> bool:
    return (
        auth_context.is_platform_admin
        or "*" in auth_context.permissions
        or "tenant_admin" in auth_context.roles
    ) and auth_context.endpoint_group_ids is None


def _agent_plan_message_summary(plan: AgentPlan) -> str:
    return f"{plan.intent.replace('_', ' ')} request ({len(plan.message)} characters)"


def _agent_plan_tool_summaries(tool_calls: object) -> list[dict]:
    if not isinstance(tool_calls, list):
        return []
    summaries: list[dict] = []
    for tool_call in tool_calls:
        if not isinstance(tool_call, dict):
            continue
        summary = {"tool_name": str(tool_call.get("tool_name") or "unknown_tool")}
        risk = tool_call.get("risk")
        if isinstance(risk, str) and risk:
            summary["risk"] = risk
        summaries.append(summary)
    return summaries


def _reject_agent_context_mismatch(
    payload: AgentMessageRequest,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
) -> None:
    if payload.tenant_id and payload.tenant_id != str(tenant_id):
        raise HTTPException(status_code=403, detail="request tenant_id does not match authenticated tenant")
    if payload.user_id and payload.user_id != (str(actor_user_id) if actor_user_id else None):
        raise HTTPException(status_code=403, detail="request user_id does not match authenticated user")

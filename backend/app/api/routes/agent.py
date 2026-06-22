import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.planner import plan_user_message
from app.agent.tool_schemas import (
    AgentMessageRequest,
    AgentPlanResponse,
    CreateDashboardDraftRequest,
    CreateFirmwareUpdatePlanRequest,
)
from app.api.deps import actor_user_id_dep, require_permission, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.models import DashboardDefinition, FirmwareUpdatePlan
from app.services.audit import record_audit
from app.services.dashboard_service import DashboardValidationError, create_dashboard_draft
from app.services.firmware_planner import create_firmware_plan

router = APIRouter()


@router.post("/agent/plan", response_model=AgentPlanResponse)
async def create_agent_plan(
    payload: AgentMessageRequest,
    _permission: None = Depends(require_permission("capability:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> AgentPlanResponse:
    if not get_settings().agent_enabled:
        raise HTTPException(status_code=403, detail="agent is disabled")
    response = plan_user_message(payload.message)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="agent.plan.create",
        resource_type="agent_plan",
        resource_id=response.intent,
        after={
            "message": payload.message,
            "intent": response.intent,
            "tool_calls": [tool.model_dump(mode="json") for tool in response.tool_calls],
        },
    )
    await session.commit()
    return response


@router.post("/firmware/plans")
async def create_firmware_update_plan(
    payload: CreateFirmwareUpdatePlanRequest,
    _permission: None = Depends(require_permission("firmware:plan:create")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> dict:
    try:
        plan = await create_firmware_plan(
            session,
            tenant_id=tenant_id,
            requested_by_user_id=actor_user_id,
            request=payload,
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


@router.get("/firmware/plans")
async def list_firmware_update_plans(
    _permission: None = Depends(require_permission("firmware:plan:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 100,
) -> list[dict]:
    result = await session.scalars(
        select(FirmwareUpdatePlan)
        .where(FirmwareUpdatePlan.tenant_id == tenant_id)
        .order_by(FirmwareUpdatePlan.updated_at.desc())
        .limit(min(limit, 500))
    )
    return [_plan_response(plan) for plan in result]


@router.post("/dashboards/drafts")
async def create_dashboard_definition_draft(
    payload: CreateDashboardDraftRequest,
    _permission: None = Depends(require_permission("dashboard:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> dict:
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
    return {"id": dashboard.id, "definition": definition, "validation": {"ok": True}}


@router.get("/dashboards/drafts")
async def list_dashboard_definition_drafts(
    _permission: None = Depends(require_permission("dashboard:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 50,
) -> list[dict]:
    result = await session.scalars(
        select(DashboardDefinition)
        .where(DashboardDefinition.tenant_id == tenant_id, DashboardDefinition.is_draft.is_(True))
        .order_by(DashboardDefinition.updated_at.desc())
        .limit(min(limit, 200))
    )
    return [_dashboard_response(dashboard) for dashboard in result]


def _plan_response(plan: FirmwareUpdatePlan) -> dict:
    return {
        "id": plan.id,
        "status": plan.status,
        "component_class": plan.component_class,
        "target_version": plan.target_version,
        "target_device_ids": plan.target_device_ids,
        "apply_time": plan.apply_time,
        "approval_required": plan.approval_required,
        "risk_summary": plan.risk_summary,
        "updated_at": plan.updated_at,
    }


def _dashboard_response(dashboard: DashboardDefinition) -> dict:
    return {
        "id": dashboard.id,
        "name": dashboard.name,
        "visibility": dashboard.visibility,
        "version": dashboard.version,
        "definition": dashboard.definition,
        "is_draft": dashboard.is_draft,
        "updated_at": dashboard.updated_at,
    }

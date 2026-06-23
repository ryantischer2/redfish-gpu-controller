import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tool_schemas import CreateFirmwareUpdatePlanRequest
from app.models import FirmwareArtifact, FirmwareUpdatePlan, FirmwareUpdatePlanItem
from app.models.domain import FirmwarePlanStatus, PlanItemEligibility
from app.services.endpoint_scope import visible_endpoint_ids
from app.services.policy_engine import evaluate_firmware_plan_policy


async def create_firmware_plan(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    requested_by_user_id: uuid.UUID | None,
    request: CreateFirmwareUpdatePlanRequest,
    endpoint_group_ids: frozenset[uuid.UUID] | None = None,
) -> FirmwareUpdatePlan:
    target_ids = [uuid.UUID(device_id) for device_id in request.target_device_ids]
    visible_target_ids = await visible_endpoint_ids(
        session,
        tenant_id=tenant_id,
        endpoint_ids=target_ids,
        endpoint_group_ids=endpoint_group_ids,
    )
    if visible_target_ids != set(target_ids):
        raise ValueError("one or more firmware plan targets are not visible in this tenant scope")

    if not _looks_like_uuid(request.firmware_image_id):
        raise ValueError("firmware image id must be an artifact UUID")
    firmware_image_id = uuid.UUID(request.firmware_image_id)
    artifact = await session.get(FirmwareArtifact, firmware_image_id)
    if not artifact or artifact.tenant_id != tenant_id:
        raise ValueError("firmware image is not in this tenant")

    plan_data = request.model_dump(mode="json")
    policy = evaluate_firmware_plan_policy(plan_data)
    plan = FirmwareUpdatePlan(
        tenant_id=tenant_id,
        requested_by_user_id=requested_by_user_id,
        status=FirmwarePlanStatus.awaiting_approval if policy.allowed else FirmwarePlanStatus.draft,
        target_selector={},
        target_device_ids=request.target_device_ids,
        component_class=request.component_class,
        target_version=request.target_version,
        firmware_image_id=firmware_image_id,
        apply_time=request.apply_time,
        maintenance_window_id=request.maintenance_window_id,
        approval_required=policy.requires_approval,
        risk_summary=policy.model_dump(),
    )
    session.add(plan)
    await session.flush()
    for device_id in target_ids:
        session.add(
            FirmwareUpdatePlanItem(
                tenant_id=tenant_id,
                plan_id=plan.id,
                endpoint_id=device_id,
                target_version=request.target_version,
                eligibility_status=PlanItemEligibility.eligible if policy.allowed else PlanItemEligibility.blocked,
                eligibility_reasons=policy.reasons,
            )
        )
    return plan


def _looks_like_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False

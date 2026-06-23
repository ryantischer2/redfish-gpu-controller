import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import exists, false, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    actor_user_id_dep,
    auth_context_dep,
    has_permission,
    require_permission,
    session_dep,
    tenant_id_dep,
)
from app.core.config import get_settings
from app.models import Endpoint, EndpointGroup, EndpointGroupMembership, Job
from app.schemas.jobs import DiscoveryJobCreate, JobRead, OperationJobCreate, OperationJobPreview
from app.services.audit import record_audit
from app.services.endpoint_scope import visible_endpoint_ids
from app.services.jobs import create_job
from app.services.operation_confirmation import (
    InvalidOperationConfirmation,
    consume_operation_confirmation,
    create_operation_confirmation_token,
    store_operation_confirmation,
    token_fingerprint,
    verify_operation_confirmation_token,
)
from app.services.operation_parameters import persisted_operation_parameters, public_job_parameters
from app.services.operation_resources import resource_payloads_for_operation
from app.services.operation_safety import evaluate_operation_safety, operation_safety_payload
from app.services.redfish_operations import (
    RedfishOperationPlanningError,
    build_operation_requests,
    operation_target_plan,
)
from app.workers.tasks import discovery_scan, redfish_operation

router = APIRouter()


@router.get("/jobs", response_model=list[JobRead])
async def list_jobs(
    _permission: None = Depends(require_permission("job:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[Job]:
    result = await session.scalars(
        select(Job).where(Job.tenant_id == tenant_id).order_by(Job.created_at.desc()).limit(500)
    )
    visible_jobs = await _jobs_visible_to_context(
        session,
        tenant_id=tenant_id,
        jobs=list(result),
        auth_context=auth_context,
    )
    return visible_jobs[:limit]


@router.post("/jobs/discovery", response_model=JobRead)
async def create_discovery_job(
    payload: DiscoveryJobCreate,
    _permission: None = Depends(require_permission("discovery:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
    authorization: str | None = Header(default=None),
    x_permissions: str | None = Header(default=None),
) -> Job:
    settings = get_settings()
    if payload.allow_insecure_tls and not _request_has_permission(
        "trust:insecure",
        authorization=authorization,
        x_permissions=x_permissions,
        auth_context=auth_context,
    ):
        raise HTTPException(status_code=403, detail="missing permission: trust:insecure")
    if payload.assign_group_ids:
        _require_groups_in_scope(auth_context, payload.assign_group_ids)
        groups = await session.scalars(
            select(EndpointGroup).where(
                EndpointGroup.tenant_id == tenant_id,
                EndpointGroup.id.in_(payload.assign_group_ids),
            )
        )
        if {group.id for group in groups} != set(payload.assign_group_ids):
            raise HTTPException(status_code=404, detail="one or more groups were not found in tenant")
    elif auth_context.endpoint_group_ids is not None:
        raise HTTPException(status_code=403, detail="group-scoped discovery must assign only allowed groups")

    job = await create_job(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        job_type="discovery.subnet_scan",
        parameters=payload.model_dump(mode="json"),
    )
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="job.discovery.create",
        resource_type="job",
        resource_id=str(job.id),
        after=payload.model_dump(mode="json"),
    )
    await session.commit()
    await session.refresh(job)
    if settings.job_dispatch_enabled:
        try:
            discovery_scan.delay(str(job.id))
        except Exception as exc:  # Celery brokers are optional for local smoke tests.
            job.error = f"dispatch failed: {exc.__class__.__name__}"
            await session.commit()
            await session.refresh(job)
    return job


@router.post("/jobs/operations", response_model=JobRead)
async def create_operation_job(
    payload: OperationJobCreate,
    _permission: None = Depends(require_permission("redfish:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Job:
    await _audit_and_require_operation_permission(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        auth_context=auth_context,
        payload=payload,
    )
    endpoint_result = await session.scalars(_operation_endpoint_query(tenant_id, payload, auth_context))
    endpoints = list(endpoint_result)
    found_endpoint_ids = {endpoint.id for endpoint in endpoints}
    if found_endpoint_ids != set(payload.endpoint_ids):
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason="one or more endpoints were not found in tenant",
            details={
                "requested_endpoint_ids": [str(endpoint_id) for endpoint_id in payload.endpoint_ids],
                "found_endpoint_ids": [str(endpoint_id) for endpoint_id in sorted(found_endpoint_ids, key=str)],
            },
        )
        await session.commit()
        raise HTTPException(status_code=404, detail="one or more endpoints were not found in tenant")

    safety = evaluate_operation_safety(payload.operation, endpoints)
    if not safety.allowed:
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason="missing required capabilities",
            details=operation_safety_payload(safety),
        )
        await session.commit()
        raise HTTPException(status_code=400, detail=operation_safety_payload(safety))

    try:
        confirmation = verify_operation_confirmation_token(
            secret=get_settings().jwt_secret,
            token=payload.confirmation_token,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            operation=payload.operation,
            endpoint_ids=payload.endpoint_ids,
            execution_enabled=get_settings().redfish_operation_execution_enabled,
        )
    except InvalidOperationConfirmation as exc:
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason=str(exc),
            details={"operation": payload.operation, "endpoint_count": len(payload.endpoint_ids)},
        )
        await session.commit()
        raise HTTPException(
            status_code=400,
            detail=f"high-risk operation requires a valid confirmation token: {exc}",
        ) from exc
    try:
        consumed_confirmation = await consume_operation_confirmation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            operation=payload.operation,
            endpoint_ids=payload.endpoint_ids,
            token=payload.confirmation_token or "",
        )
    except InvalidOperationConfirmation as exc:
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason=str(exc),
            details={"operation": payload.operation, "endpoint_count": len(payload.endpoint_ids)},
        )
        await session.commit()
        raise HTTPException(
            status_code=400,
            detail=f"high-risk operation requires a consumed preview token: {exc}",
        ) from exc

    operation_targets = consumed_confirmation.operation_targets or []
    settings = get_settings()
    mode = "execution-enabled" if settings.redfish_operation_execution_enabled else "advisory"
    safe_parameters = payload.model_dump(mode="json", exclude={"confirmation_token", "parameters"})
    safe_parameters["parameters"] = persisted_operation_parameters(
        operation=payload.operation,
        parameters=payload.parameters,
        execution_enabled=settings.redfish_operation_execution_enabled,
    )
    job_type = f"redfish.operation.{payload.operation}" if mode == "execution-enabled" else "redfish.operation.advisory"
    safe_parameters["mode"] = mode
    safe_parameters["policy"] = {
        "advisory_only": mode == "advisory",
        "execution_enabled": mode == "execution-enabled",
        "capability_check": operation_safety_payload(safety),
    }
    safe_parameters["confirmation"] = {
        "token_fingerprint": token_fingerprint(payload.confirmation_token or ""),
        "expires_at": confirmation.expires_at.isoformat(),
    }
    safe_parameters["operation_targets"] = operation_targets

    job = await create_job(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        job_type=job_type,
        parameters=safe_parameters,
    )
    await session.flush()
    consumed_confirmation.consumed_by_job_id = job.id
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="job.operation.create",
        resource_type="job",
        resource_id=str(job.id),
        sensitivity="high_risk",
        after=public_job_parameters(safe_parameters),
    )
    await session.commit()
    await session.refresh(job)
    if settings.job_dispatch_enabled and settings.redfish_operation_execution_enabled:
        try:
            redfish_operation.delay(str(job.id))
        except Exception as exc:  # Celery brokers are optional for local smoke tests.
            job.error = f"dispatch failed: {exc.__class__.__name__}"
            await session.commit()
            await session.refresh(job)
    return job


@router.post("/jobs/operations/preview", response_model=OperationJobPreview)
async def preview_operation_job(
    payload: OperationJobCreate,
    _permission: None = Depends(require_permission("redfish:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> OperationJobPreview:
    await _audit_and_require_operation_permission(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        auth_context=auth_context,
        payload=payload,
    )
    endpoint_result = await session.scalars(_operation_endpoint_query(tenant_id, payload, auth_context))
    endpoints = list(endpoint_result)
    found_endpoint_ids = {endpoint.id for endpoint in endpoints}
    if found_endpoint_ids != set(payload.endpoint_ids):
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason="one or more endpoints were not found in tenant",
            details={
                "requested_endpoint_ids": [str(endpoint_id) for endpoint_id in payload.endpoint_ids],
                "found_endpoint_ids": [str(endpoint_id) for endpoint_id in sorted(found_endpoint_ids, key=str)],
            },
        )
        await session.commit()
        raise HTTPException(status_code=404, detail="one or more endpoints were not found in tenant")

    safety = evaluate_operation_safety(payload.operation, endpoints)
    if not safety.allowed:
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason="missing required capabilities",
            details=operation_safety_payload(safety),
        )
        await session.commit()
        raise HTTPException(status_code=400, detail=operation_safety_payload(safety))

    settings = get_settings()
    try:
        operation_targets = []
        for endpoint in endpoints:
            resources = await resource_payloads_for_operation(
                session,
                tenant_id=tenant_id,
                endpoint_id=endpoint.id,
                operation=payload.operation,
            )
            requests = build_operation_requests(
                operation=payload.operation,
                parameters=payload.parameters,
                resources=resources,
            )
            operation_targets.append((str(endpoint.id), requests))
        operation_target_records = operation_target_plan(operation_targets)
    except RedfishOperationPlanningError as exc:
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason="operation target planning failed",
            details={"error": str(exc)},
        )
        await session.commit()
        raise HTTPException(status_code=400, detail=f"operation target planning failed: {exc}") from exc
    token, expires_at = create_operation_confirmation_token(
        secret=settings.jwt_secret,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        operation=payload.operation,
        endpoint_ids=payload.endpoint_ids,
        execution_enabled=settings.redfish_operation_execution_enabled,
    )
    await store_operation_confirmation(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        operation=payload.operation,
        endpoint_ids=payload.endpoint_ids,
        token=token,
        expires_at=expires_at,
        operation_targets=operation_target_records,
    )
    preview = OperationJobPreview(
        operation=payload.operation,
        endpoint_ids=payload.endpoint_ids,
        advisory_only=not settings.redfish_operation_execution_enabled,
        execution_enabled=settings.redfish_operation_execution_enabled,
        confirmation_token=token,
        expires_at=expires_at,
        required_permissions=["redfish:write", f"redfish:operation:{payload.operation}"],
        required_capabilities=safety.required_capabilities,
        policy={
            "requires_preview": True,
            "requires_confirmation": True,
            "mode": "advisory" if not settings.redfish_operation_execution_enabled else "execution-enabled",
            "capability_check": operation_safety_payload(safety),
        },
    )
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="job.operation.preview",
        resource_type="operation",
        resource_id=payload.operation,
        sensitivity="high_risk",
        after={
            "operation": payload.operation,
            "endpoint_count": len(payload.endpoint_ids),
            "token_fingerprint": token_fingerprint(token),
            "expires_at": expires_at.isoformat(),
            "advisory_only": preview.advisory_only,
        },
    )
    await session.commit()
    return preview


async def _audit_denied_operation(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    payload: OperationJobCreate,
    reason: str,
    details: dict,
) -> None:
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="job.operation.denied",
        resource_type="operation",
        resource_id=payload.operation,
        sensitivity="high_risk",
        after={
            "operation": payload.operation,
            "endpoint_ids": [str(endpoint_id) for endpoint_id in payload.endpoint_ids],
            "reason": reason,
            "details": details,
        },
        result="denied",
    )


async def _audit_and_require_operation_permission(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    auth_context: AuthContext,
    payload: OperationJobCreate,
) -> None:
    operation = payload.operation
    permission = f"redfish:operation:{operation}"
    if not has_permission(auth_context.permissions, permission):
        await _audit_denied_operation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=payload,
            reason=f"missing permission: {permission}",
            details={"required_permission": permission},
        )
        await session.commit()
        raise HTTPException(status_code=403, detail=f"missing permission: {permission}")


def _operation_endpoint_query(
    tenant_id: uuid.UUID,
    payload: OperationJobCreate,
    auth_context: AuthContext,
):
    statement = select(Endpoint).where(Endpoint.tenant_id == tenant_id, Endpoint.id.in_(payload.endpoint_ids))
    if auth_context.endpoint_group_ids is None:
        return statement
    if not auth_context.endpoint_group_ids:
        return statement.where(false())
    return statement.where(
        exists(
            select(EndpointGroupMembership.endpoint_id).where(
                EndpointGroupMembership.tenant_id == tenant_id,
                EndpointGroupMembership.endpoint_id == Endpoint.id,
                EndpointGroupMembership.group_id.in_(auth_context.endpoint_group_ids),
            )
        )
    )


def _require_groups_in_scope(auth_context: AuthContext, group_ids: list[uuid.UUID]) -> None:
    if auth_context.endpoint_group_ids is None:
        return
    if not set(group_ids).issubset(auth_context.endpoint_group_ids):
        raise HTTPException(status_code=403, detail="one or more groups are outside the membership scope")


async def _jobs_visible_to_context(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    jobs: list[Job],
    auth_context: AuthContext,
) -> list[Job]:
    if auth_context.endpoint_group_ids is None:
        return jobs

    requested_endpoint_ids: set[uuid.UUID] = set()
    for job in jobs:
        requested_endpoint_ids.update(_job_endpoint_ids(job))
    visible_ids = await visible_endpoint_ids(
        session,
        tenant_id=tenant_id,
        endpoint_ids=list(requested_endpoint_ids),
        endpoint_group_ids=auth_context.endpoint_group_ids,
    )
    return [
        job
        for job in jobs
        if _job_visible_to_group_scope(job, auth_context.endpoint_group_ids, visible_ids)
    ]


def _job_visible_to_group_scope(
    job: Job,
    endpoint_group_ids: frozenset[uuid.UUID],
    visible_endpoint_id_values: set[uuid.UUID],
) -> bool:
    if job.job_type == "discovery.subnet_scan":
        group_ids = _job_assigned_group_ids(job)
        return bool(group_ids) and group_ids.issubset(endpoint_group_ids)
    if job.job_type.startswith("redfish.operation"):
        endpoint_ids = _job_endpoint_ids(job)
        return bool(endpoint_ids) and endpoint_ids.issubset(visible_endpoint_id_values)
    return False


def _job_endpoint_ids(job: Job) -> set[uuid.UUID]:
    values = (job.parameters or {}).get("endpoint_ids")
    if not isinstance(values, list):
        return set()
    endpoint_ids: set[uuid.UUID] = set()
    for value in values:
        try:
            endpoint_ids.add(uuid.UUID(str(value)))
        except ValueError:
            return set()
    return endpoint_ids


def _job_assigned_group_ids(job: Job) -> set[uuid.UUID]:
    values = (job.parameters or {}).get("assign_group_ids")
    if not isinstance(values, list):
        return set()
    group_ids: set[uuid.UUID] = set()
    for value in values:
        try:
            group_ids.add(uuid.UUID(str(value)))
        except ValueError:
            return set()
    return group_ids


def _request_has_permission(
    permission: str,
    *,
    authorization: str | None,
    x_permissions: str | None,
    auth_context: AuthContext,
) -> bool:
    settings = get_settings()
    if settings.environment != "production" and settings.dev_header_auth_enabled and not authorization:
        if not x_permissions:
            return True
        permissions = {item.strip() for item in x_permissions.split(",") if item.strip()}
        return permission in permissions or "*" in permissions
    return has_permission(auth_context.permissions, permission)

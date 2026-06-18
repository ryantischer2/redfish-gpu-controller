import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import actor_user_id_dep, require_permission, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.models import Endpoint, EndpointGroup, Job
from app.schemas.jobs import DiscoveryJobCreate, JobRead, OperationJobCreate, OperationJobPreview
from app.services.audit import record_audit
from app.services.jobs import create_job
from app.services.operation_confirmation import (
    InvalidOperationConfirmation,
    create_operation_confirmation_token,
    token_fingerprint,
    verify_operation_confirmation_token,
)
from app.workers.tasks import discovery_scan

router = APIRouter()


@router.get("/jobs", response_model=list[JobRead])
async def list_jobs(
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 100,
) -> list[Job]:
    result = await session.scalars(
        select(Job).where(Job.tenant_id == tenant_id).order_by(Job.created_at.desc()).limit(min(limit, 500))
    )
    return list(result)


@router.post("/jobs/discovery", response_model=JobRead)
async def create_discovery_job(
    payload: DiscoveryJobCreate,
    _permission: None = Depends(require_permission("discovery:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Job:
    settings = get_settings()
    if payload.assign_group_ids:
        groups = await session.scalars(
            select(EndpointGroup).where(
                EndpointGroup.tenant_id == tenant_id,
                EndpointGroup.id.in_(payload.assign_group_ids),
            )
        )
        if {group.id for group in groups} != set(payload.assign_group_ids):
            raise HTTPException(status_code=404, detail="one or more groups were not found in tenant")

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
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Job:
    endpoints = await session.scalars(
        select(Endpoint).where(Endpoint.tenant_id == tenant_id, Endpoint.id.in_(payload.endpoint_ids))
    )
    found_endpoint_ids = {endpoint.id for endpoint in endpoints}
    if found_endpoint_ids != set(payload.endpoint_ids):
        raise HTTPException(status_code=404, detail="one or more endpoints were not found in tenant")

    try:
        confirmation = verify_operation_confirmation_token(
            secret=get_settings().jwt_secret,
            token=payload.confirmation_token,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            operation=payload.operation,
            endpoint_ids=payload.endpoint_ids,
        )
    except InvalidOperationConfirmation as exc:
        raise HTTPException(
            status_code=400,
            detail=f"high-risk operation requires a valid confirmation token: {exc}",
        ) from exc

    safe_parameters = payload.model_dump(mode="json", exclude={"confirmation_token"})
    safe_parameters["confirmation"] = {
        "token_fingerprint": token_fingerprint(payload.confirmation_token or ""),
        "expires_at": confirmation.expires_at.isoformat(),
    }

    job = await create_job(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        job_type=f"redfish.operation.{payload.operation}",
        parameters=safe_parameters,
    )
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="job.operation.create",
        resource_type="job",
        resource_id=str(job.id),
        sensitivity="high_risk",
        after=safe_parameters,
    )
    await session.commit()
    await session.refresh(job)
    return job


@router.post("/jobs/operations/preview", response_model=OperationJobPreview)
async def preview_operation_job(
    payload: OperationJobCreate,
    _permission: None = Depends(require_permission("redfish:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> OperationJobPreview:
    endpoints = await session.scalars(
        select(Endpoint).where(Endpoint.tenant_id == tenant_id, Endpoint.id.in_(payload.endpoint_ids))
    )
    found_endpoint_ids = {endpoint.id for endpoint in endpoints}
    if found_endpoint_ids != set(payload.endpoint_ids):
        raise HTTPException(status_code=404, detail="one or more endpoints were not found in tenant")

    settings = get_settings()
    token, expires_at = create_operation_confirmation_token(
        secret=settings.jwt_secret,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        operation=payload.operation,
        endpoint_ids=payload.endpoint_ids,
    )
    preview = OperationJobPreview(
        operation=payload.operation,
        endpoint_ids=payload.endpoint_ids,
        advisory_only=not settings.firmware_execution_enabled,
        execution_enabled=settings.firmware_execution_enabled,
        confirmation_token=token,
        expires_at=expires_at,
        required_permissions=["redfish:write", f"redfish:operation:{payload.operation}"],
        policy={
            "requires_preview": True,
            "requires_confirmation": True,
            "mode": "advisory" if not settings.firmware_execution_enabled else "execution-enabled",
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

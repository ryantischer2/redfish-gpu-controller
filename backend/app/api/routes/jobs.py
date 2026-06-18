import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import actor_user_id_dep, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.models import Endpoint, EndpointGroup, Job
from app.schemas.jobs import DiscoveryJobCreate, JobRead, OperationJobCreate
from app.services.audit import record_audit
from app.services.jobs import create_job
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

    expected_confirmation = f"confirm:{payload.operation}:{len(payload.endpoint_ids)}"
    if payload.confirmation_token != expected_confirmation:
        raise HTTPException(
            status_code=400,
            detail="high-risk operation requires a valid confirmation token",
        )

    job = await create_job(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        job_type=f"redfish.operation.{payload.operation}",
        parameters=payload.model_dump(mode="json"),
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
        after=payload.model_dump(mode="json"),
    )
    await session.commit()
    await session.refresh(job)
    return job

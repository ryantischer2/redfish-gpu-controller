import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import actor_user_id_dep, session_dep, tenant_id_dep
from app.models import Endpoint, Job
from app.schemas.jobs import DiscoveryJobCreate, JobRead, OperationJobCreate
from app.services.audit import record_audit
from app.services.jobs import create_job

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
            detail=f"high-risk operation requires confirmation token {expected_confirmation!r}",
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

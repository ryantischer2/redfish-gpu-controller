import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job


async def create_job(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    job_type: str,
    parameters: dict,
) -> Job:
    job = Job(
        tenant_id=tenant_id,
        created_by_user_id=actor_user_id,
        job_type=job_type,
        parameters=parameters,
    )
    session.add(job)
    return job


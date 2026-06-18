import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


async def record_audit(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    sensitivity: str = "normal",
    before: dict | None = None,
    after: dict | None = None,
    result: str = "succeeded",
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        sensitivity=sensitivity,
        before=before,
        after=after,
        result=result,
        ip_address=ip_address,
    )
    session.add(entry)
    return entry


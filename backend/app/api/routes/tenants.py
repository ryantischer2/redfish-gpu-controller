import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import actor_user_id_dep, platform_admin_dep, session_dep, tenant_id_dep
from app.models import AuditLog, Tenant
from app.schemas.tenants import AuditLogRead, TenantCreate, TenantRead
from app.services.audit import record_audit

router = APIRouter()


@router.post("/tenants", response_model=TenantRead)
async def create_tenant(
    payload: TenantCreate,
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
) -> Tenant:
    tenant = Tenant(name=payload.name, slug=payload.slug)
    session.add(tenant)
    await session.flush()
    await record_audit(
        session,
        tenant_id=None,
        actor_user_id=actor_user_id,
        action="tenant.create",
        resource_type="tenant",
        resource_id=str(tenant.id),
        after={"name": tenant.name, "slug": tenant.slug},
    )
    await session.commit()
    await session.refresh(tenant)
    return tenant


@router.get("/tenants", response_model=list[TenantRead])
async def list_tenants(
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
) -> list[Tenant]:
    result = await session.scalars(select(Tenant).order_by(Tenant.name))
    return list(result)


@router.get("/tenants/{tenant_id}", response_model=TenantRead)
async def get_tenant(
    tenant_id: uuid.UUID,
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
) -> Tenant:
    tenant = await session.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="tenant not found")
    return tenant


@router.get("/audit-logs", response_model=list[AuditLogRead])
async def list_audit_logs(
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 100,
) -> list[AuditLog]:
    query: Select[tuple[AuditLog]] = (
        select(AuditLog)
        .where(AuditLog.tenant_id == tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(min(limit, 500))
    )
    result = await session.scalars(query)
    return list(result)

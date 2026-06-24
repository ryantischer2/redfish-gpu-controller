import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    auth_context_dep,
    optional_actor_user_id_dep,
    platform_admin_dep,
    require_permission,
    session_dep,
    tenant_id_dep,
)
from app.core.passwords import hash_password
from app.models import AuditLog, EndpointGroup, Tenant, TenantMembership, User
from app.schemas.auth import UserPasswordSet
from app.schemas.tenants import AuditLogRead, TenantCreate, TenantMembershipCreate, TenantMembershipRead, TenantRead
from app.services.audit import record_audit, redacted_audit_payload
from app.services.endpoint_scope import visible_endpoint_ids

router = APIRouter()


@router.post("/tenants", response_model=TenantRead)
async def create_tenant(
    payload: TenantCreate,
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
    actor_user_id: uuid.UUID | None = Depends(optional_actor_user_id_dep),
) -> Tenant:
    existing = await session.scalar(
        select(Tenant).where(or_(Tenant.name == payload.name, Tenant.slug == payload.slug))
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="tenant name or slug already exists")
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


@router.post("/tenants/{tenant_id}/memberships", response_model=TenantMembershipRead)
async def upsert_tenant_membership(
    tenant_id: uuid.UUID,
    payload: TenantMembershipCreate,
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
    actor_user_id: uuid.UUID | None = Depends(optional_actor_user_id_dep),
) -> TenantMembershipRead:
    tenant = await session.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="tenant not found")

    user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None:
        user = User(
            email=payload.email.lower(),
            display_name=payload.display_name,
            is_active=payload.is_active,
        )
        session.add(user)
        await session.flush()
    else:
        user.display_name = payload.display_name
        user.is_active = payload.is_active

    membership = await session.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user.id,
        )
    )
    if membership is None:
        membership = TenantMembership(
            tenant_id=tenant_id,
            user_id=user.id,
        )
        session.add(membership)
    group_permissions: dict[str, object] = {"permissions": payload.permissions}
    if payload.endpoint_group_ids is not None:
        groups = await session.scalars(
            select(EndpointGroup).where(
                EndpointGroup.tenant_id == tenant_id,
                EndpointGroup.id.in_(payload.endpoint_group_ids),
            )
        )
        if {group.id for group in groups} != set(payload.endpoint_group_ids):
            raise HTTPException(status_code=404, detail="one or more endpoint groups were not found in tenant")
        group_permissions["endpoint_group_ids"] = [str(group_id) for group_id in payload.endpoint_group_ids]

    membership.roles = payload.roles
    membership.group_permissions = group_permissions
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="tenant.membership.upsert",
        resource_type="tenant_membership",
        resource_id=str(membership.id),
        after={
            "user_id": str(user.id),
            "email": user.email,
            "roles": membership.roles,
            "permissions": payload.permissions,
            "endpoint_group_ids": [str(group_id) for group_id in payload.endpoint_group_ids or []],
        },
    )
    await session.commit()
    await session.refresh(membership)
    await session.refresh(user)
    return _membership_read(membership, user)


@router.post("/users/{user_id}/password")
async def set_user_password(
    user_id: uuid.UUID,
    payload: UserPasswordSet,
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
    actor_user_id: uuid.UUID | None = Depends(optional_actor_user_id_dep),
) -> dict[str, str]:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    user.hashed_password = hash_password(payload.password)
    await record_audit(
        session,
        tenant_id=None,
        actor_user_id=actor_user_id,
        action="user.password.set",
        resource_type="user",
        resource_id=str(user.id),
        sensitivity="secret",
        after={"user_id": str(user.id), "email": user.email},
    )
    await session.commit()
    return {"status": "updated"}


@router.get("/tenants/{tenant_id}/memberships", response_model=list[TenantMembershipRead])
async def list_tenant_memberships(
    tenant_id: uuid.UUID,
    _platform_admin: None = Depends(platform_admin_dep),
    session: AsyncSession = Depends(session_dep),
) -> list[TenantMembershipRead]:
    if await session.get(Tenant, tenant_id) is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    result = await session.execute(
        select(TenantMembership, User)
        .join(User, User.id == TenantMembership.user_id)
        .where(TenantMembership.tenant_id == tenant_id)
        .order_by(User.email)
    )
    return [_membership_read(membership, user) for membership, user in result.all()]


@router.get("/audit-logs", response_model=list[AuditLogRead])
async def list_audit_logs(
    _permission: None = Depends(require_permission("audit:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AuditLogRead]:
    query: Select[tuple[AuditLog]] = (
        select(AuditLog)
        .where(AuditLog.tenant_id == tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(500)
    )
    result = await session.scalars(query)
    visible_logs = await _audit_logs_visible_to_context(
        session,
        tenant_id=tenant_id,
        logs=list(result),
        auth_context=auth_context,
    )
    return [_audit_log_read(log) for log in visible_logs[:limit]]


def _audit_log_read(log: AuditLog) -> AuditLogRead:
    return AuditLogRead(
        id=log.id,
        tenant_id=log.tenant_id,
        actor_user_id=log.actor_user_id,
        action=log.action,
        resource_type=log.resource_type,
        resource_id=log.resource_id,
        sensitivity=log.sensitivity,
        before=redacted_audit_payload(log.before),
        after=redacted_audit_payload(log.after),
        result=log.result,
        ip_address=log.ip_address,
        created_at=log.created_at,
    )


def _membership_read(membership: TenantMembership, user: User) -> TenantMembershipRead:
    permissions = membership.group_permissions.get("permissions", [])
    endpoint_group_ids = membership.group_permissions.get("endpoint_group_ids", [])
    return TenantMembershipRead(
        id=membership.id,
        tenant_id=membership.tenant_id,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        roles=membership.roles,
        permissions=permissions if isinstance(permissions, list) else [],
        endpoint_group_ids=_parse_endpoint_group_ids(endpoint_group_ids),
        created_at=membership.created_at,
        updated_at=membership.updated_at,
    )


def _parse_endpoint_group_ids(value: object) -> list[uuid.UUID]:
    if not isinstance(value, list):
        return []
    group_ids: list[uuid.UUID] = []
    for item in value:
        try:
            group_ids.append(uuid.UUID(str(item)))
        except ValueError:
            continue
    return group_ids


async def _audit_logs_visible_to_context(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    logs: list[AuditLog],
    auth_context: AuthContext,
) -> list[AuditLog]:
    if auth_context.endpoint_group_ids is None:
        return logs

    referenced_endpoint_ids: set[uuid.UUID] = set()
    for log in logs:
        referenced_endpoint_ids.update(_audit_endpoint_ids(log))
    visible_ids = await visible_endpoint_ids(
        session,
        tenant_id=tenant_id,
        endpoint_ids=list(referenced_endpoint_ids),
        endpoint_group_ids=auth_context.endpoint_group_ids,
    )
    return [
        log
        for log in logs
        if _audit_log_visible_to_group_scope(log, auth_context.endpoint_group_ids, visible_ids)
    ]


def _audit_log_visible_to_group_scope(
    log: AuditLog,
    endpoint_group_ids: frozenset[uuid.UUID],
    visible_endpoint_id_values: set[uuid.UUID],
) -> bool:
    group_ids = _audit_assigned_group_ids(log)
    if group_ids:
        return group_ids.issubset(endpoint_group_ids)
    endpoint_ids = _audit_endpoint_ids(log)
    return bool(endpoint_ids) and endpoint_ids.issubset(visible_endpoint_id_values)


def _audit_endpoint_ids(log: AuditLog) -> set[uuid.UUID]:
    endpoint_ids: set[uuid.UUID] = set()
    if log.resource_type == "endpoint" and log.resource_id:
        try:
            endpoint_ids.add(uuid.UUID(log.resource_id))
        except ValueError:
            return set()
    for payload in (log.before, log.after):
        if isinstance(payload, dict):
            endpoint_ids.update(_uuid_values(payload.get("endpoint_ids")))
            endpoint_id = payload.get("endpoint_id")
            if endpoint_id is not None:
                endpoint_ids.update(_uuid_values([endpoint_id]))
            details = payload.get("details")
            if isinstance(details, dict):
                endpoint_ids.update(_uuid_values(details.get("requested_endpoint_ids")))
                endpoint_ids.update(_uuid_values(details.get("found_endpoint_ids")))
    return endpoint_ids


def _audit_assigned_group_ids(log: AuditLog) -> set[uuid.UUID]:
    group_ids: set[uuid.UUID] = set()
    for payload in (log.before, log.after):
        if isinstance(payload, dict):
            group_ids.update(_uuid_values(payload.get("assign_group_ids")))
            group_id = payload.get("group_id")
            if group_id is not None:
                group_ids.update(_uuid_values([group_id]))
    return group_ids


def _uuid_values(values: object) -> set[uuid.UUID]:
    if not isinstance(values, list):
        return set()
    parsed: set[uuid.UUID] = set()
    for value in values:
        try:
            parsed.add(uuid.UUID(str(value)))
        except ValueError:
            return set()
    return parsed

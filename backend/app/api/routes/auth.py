import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import _permissions_for_roles, session_dep
from app.core.config import get_settings
from app.core.passwords import verify_password
from app.models import Tenant, TenantMembership, User
from app.models.domain import TenantStatus
from app.schemas.auth import AccessTokenRead, LoginRequest
from app.services.audit import record_audit

router = APIRouter(prefix="/auth")


@router.post("/login", response_model=AccessTokenRead)
async def login_for_access_token(
    payload: LoginRequest,
    session: AsyncSession = Depends(session_dep),
) -> AccessTokenRead:
    tenant_statement = select(Tenant)
    if payload.tenant_id is not None:
        tenant_statement = tenant_statement.where(Tenant.id == payload.tenant_id)
    else:
        tenant_statement = tenant_statement.where(Tenant.slug == payload.tenant_slug)
    tenant = await session.scalar(tenant_statement)
    if tenant is None or tenant.status != TenantStatus.active:
        raise HTTPException(status_code=401, detail="invalid credentials")

    user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="invalid credentials")

    membership = await session.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id,
            TenantMembership.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=403, detail="user is not assigned to this tenant")

    roles = list(membership.roles)
    permissions = _effective_permissions(membership)
    token, expires_at = create_access_token(user=user, tenant=tenant, roles=roles, permissions=permissions)
    await record_audit(
        session,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        after={"email": user.email, "roles": roles},
    )
    await session.commit()
    return AccessTokenRead(
        access_token=token,
        expires_at=expires_at,
        tenant_id=tenant.id,
        user_id=user.id,
        roles=roles,
        permissions=permissions,
    )


def create_access_token(*, user: User, tenant: Tenant, roles: list[str], permissions: list[str]) -> tuple[str, datetime]:
    settings = get_settings()
    issued_at = datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user.id),
        "tenant_id": str(tenant.id),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "email": user.email,
        "roles": roles,
        "permissions": permissions,
        "iat": int(issued_at.timestamp()),
        "nbf": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(uuid.uuid4()),
        "token_use": "access",
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    return token, expires_at


def _effective_permissions(membership: TenantMembership) -> list[str]:
    permissions = _permissions_for_roles(membership.roles)
    explicit_permissions = membership.group_permissions.get("permissions", [])
    if isinstance(explicit_permissions, list):
        permissions.update(str(item) for item in explicit_permissions)
    return sorted(permissions)

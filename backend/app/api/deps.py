import hmac
import uuid
from dataclasses import dataclass
from collections.abc import AsyncGenerator

from fastapi import Depends, Header, HTTPException, status
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_session
from app.models import Tenant, TenantMembership, User
from app.models.domain import TenantStatus


ROLE_PERMISSIONS: dict[str, set[str]] = {
    "tenant_admin": {"*"},
    "operator": {
        "agent:plan:create",
        "agent:plan:read",
        "audit:read",
        "capability:read",
        "credential:read",
        "credential:preview",
        "credential:write",
        "dashboard:read",
        "dashboard:write",
        "discovery:write",
        "endpoint:read",
        "endpoint:write",
        "events:read",
        "firmware:artifact:read",
        "firmware:artifact:write",
        "firmware:plan:create",
        "firmware:plan:read",
        "job:read",
        "redfish:write",
        "redfish:operation:bios_settings",
        "redfish:operation:boot_override",
        "redfish:operation:power_cycle",
        "redfish:operation:power_off",
        "redfish:operation:power_on",
        "redfish:operation:reset",
        "redfish:operation:virtual_media_attach",
        "redfish:operation:virtual_media_detach",
        "trust:insecure",
        "trust:read",
        "trust:write",
    },
    "viewer": {
        "audit:read",
        "capability:read",
        "dashboard:read",
        "endpoint:read",
        "events:read",
        "firmware:artifact:read",
        "firmware:plan:read",
        "job:read",
    },
}


@dataclass(frozen=True)
class AuthContext:
    tenant_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    roles: tuple[str, ...] = ()
    permissions: frozenset[str] = frozenset()
    endpoint_group_ids: frozenset[uuid.UUID] | None = None
    is_platform_admin: bool = False


async def session_dep() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session():
        yield session


def tenant_id_dep(
    authorization: str | None = Header(default=None),
    x_tenant_id: str | None = Header(default=None),
) -> uuid.UUID:
    settings = get_settings()
    if settings.environment != "production" and settings.dev_header_auth_enabled and not authorization:
        if not x_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="X-Tenant-ID header is required",
            )
        try:
            return uuid.UUID(x_tenant_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="X-Tenant-ID must be a UUID") from exc

    claims = _decode_bearer_claims(authorization)
    tenant_claim = claims.get("tenant_id")
    try:
        token_tenant_id = uuid.UUID(str(tenant_claim))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="token tenant_id claim must be a UUID") from exc
    if x_tenant_id:
        try:
            requested_tenant_id = uuid.UUID(x_tenant_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="X-Tenant-ID must be a UUID") from exc
        if requested_tenant_id != token_tenant_id:
            raise HTTPException(status_code=403, detail="X-Tenant-ID does not match authenticated tenant")
    return token_tenant_id


def actor_user_id_dep(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
) -> uuid.UUID | None:
    settings = get_settings()
    if settings.environment != "production" and settings.dev_header_auth_enabled and not authorization:
        if not x_user_id:
            return None
        try:
            return uuid.UUID(x_user_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="X-User-ID must be a UUID") from exc

    claims = _decode_bearer_claims(authorization)
    try:
        return uuid.UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="token sub claim must be a user UUID") from exc


def optional_actor_user_id_dep(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
) -> uuid.UUID | None:
    if authorization:
        return actor_user_id_dep(authorization=authorization, x_user_id=x_user_id)
    settings = get_settings()
    if settings.environment != "production" and settings.dev_header_auth_enabled:
        return actor_user_id_dep(authorization=authorization, x_user_id=x_user_id)
    return None


def platform_admin_dep(x_platform_admin_token: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if not settings.platform_admin_token:
        raise HTTPException(status_code=503, detail="platform admin authentication is not configured")
    if not x_platform_admin_token or not hmac.compare_digest(
        x_platform_admin_token,
        settings.platform_admin_token,
    ):
        raise HTTPException(status_code=403, detail="platform admin token is required")


def require_permission(permission: str):
    async def dependency(
        authorization: str | None = Header(default=None),
        x_permissions: str | None = Header(default=None),
        tenant_id: uuid.UUID = Depends(tenant_id_dep),
        actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
        session: AsyncSession = Depends(session_dep),
    ) -> None:
        settings = get_settings()
        if settings.environment != "production" and settings.dev_header_auth_enabled and not authorization:
            if x_permissions:
                permissions = {item.strip() for item in x_permissions.split(",") if item.strip()}
                if permission not in permissions and "*" not in permissions:
                    raise HTTPException(status_code=403, detail=f"missing permission: {permission}")
            return

        context = await auth_context_dep(
            authorization=authorization,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            session=session,
        )
        if not has_permission(context.permissions, permission):
            raise HTTPException(status_code=403, detail=f"missing permission: {permission}")

    return dependency


async def auth_context_dep(
    authorization: str | None = Header(default=None),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> AuthContext:
    settings = get_settings()
    if settings.environment != "production" and settings.dev_header_auth_enabled and not authorization:
        return AuthContext(tenant_id=tenant_id, actor_user_id=actor_user_id, permissions=frozenset({"*"}))
    if actor_user_id is None:
        raise HTTPException(status_code=401, detail="authenticated user is required")

    user = await session.get(User, actor_user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="authenticated user is inactive or missing")
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None or tenant.status != TenantStatus.active:
        raise HTTPException(status_code=403, detail="tenant is not active")
    membership = await session.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == actor_user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=403, detail="user is not assigned to this tenant")
    permissions = _permissions_for_roles(membership.roles)
    explicit_permissions = membership.group_permissions.get("permissions", [])
    if isinstance(explicit_permissions, list):
        permissions.update(str(item) for item in explicit_permissions)
    endpoint_group_ids = _endpoint_group_scope(membership, permissions)
    return AuthContext(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        roles=tuple(membership.roles),
        permissions=frozenset(permissions),
        endpoint_group_ids=endpoint_group_ids,
        is_platform_admin=user.is_platform_admin,
    )


def _decode_bearer_claims(authorization: str | None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token is required")
    token = authorization.removeprefix("Bearer ").strip()
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
        )
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="invalid bearer token") from exc
    required_claims = {"aud", "exp", "iat", "iss", "nbf", "sub", "tenant_id", "token_use"}
    missing_claims = sorted(required_claims.difference(claims))
    if missing_claims:
        raise HTTPException(status_code=401, detail="invalid bearer token")
    if claims.get("token_use") != "access":
        raise HTTPException(status_code=401, detail="invalid bearer token")
    return claims


def _permissions_for_roles(roles: list[str]) -> set[str]:
    permissions: set[str] = set()
    for role in roles:
        permissions.update(ROLE_PERMISSIONS.get(role, set()))
    return permissions


def _endpoint_group_scope(
    membership: TenantMembership,
    permissions: set[str],
) -> frozenset[uuid.UUID] | None:
    if "*" in permissions:
        return None
    raw_group_ids = membership.group_permissions.get("endpoint_group_ids")
    if raw_group_ids is None:
        return None
    if not isinstance(raw_group_ids, list):
        return frozenset()

    group_ids: set[uuid.UUID] = set()
    for raw_group_id in raw_group_ids:
        try:
            group_ids.add(uuid.UUID(str(raw_group_id)))
        except ValueError:
            continue
    return frozenset(group_ids)


def has_permission(permissions: frozenset[str], permission: str) -> bool:
    return "*" in permissions or permission in permissions

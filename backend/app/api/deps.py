import uuid
from collections.abc import AsyncGenerator

from fastapi import Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_session


async def session_dep() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_session():
        yield session


def tenant_id_dep(x_tenant_id: str | None = Header(default=None)) -> uuid.UUID:
    settings = get_settings()
    if settings.environment == "production" or not settings.dev_header_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="production authentication is not configured; dev header auth is disabled",
        )
    if not x_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Tenant-ID header is required",
        )
    try:
        return uuid.UUID(x_tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="X-Tenant-ID must be a UUID") from exc


def actor_user_id_dep(x_user_id: str | None = Header(default=None)) -> uuid.UUID | None:
    settings = get_settings()
    if settings.environment == "production" or not settings.dev_header_auth_enabled:
        return None
    if not x_user_id:
        return None
    try:
        return uuid.UUID(x_user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="X-User-ID must be a UUID") from exc

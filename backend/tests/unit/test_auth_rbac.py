import asyncio
import uuid

import pytest
from fastapi import HTTPException
from jose import jwt

from app.api.deps import auth_context_dep, require_permission, tenant_id_dep
from app.core.config import get_settings
from app.models import TenantMembership, User


class FakeAuthSession:
    def __init__(self, user: User | None, membership: TenantMembership | None) -> None:
        self.user = user
        self.membership = membership

    async def get(self, model, key):
        if model is User and self.user and self.user.id == key:
            return self.user
        return None

    async def scalar(self, statement):
        del statement
        return self.membership


@pytest.fixture(autouse=True)
def production_auth_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "false")
    monkeypatch.setenv("JWT_SECRET", "unit-test-secret")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_tenant_id_dep_reads_tenant_from_signed_bearer_token() -> None:
    tenant_id = uuid.uuid4()
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "tenant_id": str(tenant_id)},
        "unit-test-secret",
        algorithm="HS256",
    )

    assert tenant_id_dep(authorization=f"Bearer {token}", x_tenant_id=None) == tenant_id


def test_tenant_id_dep_rejects_mismatched_header_tenant() -> None:
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "tenant_id": str(uuid.uuid4())},
        "unit-test-secret",
        algorithm="HS256",
    )

    with pytest.raises(HTTPException) as exc:
        tenant_id_dep(authorization=f"Bearer {token}", x_tenant_id=str(uuid.uuid4()))

    assert exc.value.status_code == 403


def test_auth_context_derives_permissions_from_membership_roles() -> None:
    tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="operator@example.com",
        display_name="Operator",
        is_active=True,
        is_platform_admin=False,
    )
    membership = TenantMembership(
        tenant_id=tenant_id,
        user_id=user.id,
        roles=["operator"],
        group_permissions={"permissions": ["redfish:operation:reset"]},
    )

    context = asyncio.run(
        auth_context_dep(
            tenant_id=tenant_id,
            actor_user_id=user.id,
            session=FakeAuthSession(user, membership),
        )
    )

    assert "redfish:write" in context.permissions
    assert "redfish:operation:reset" in context.permissions


def test_permission_dependency_rejects_missing_membership_permission() -> None:
    tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="viewer@example.com",
        display_name="Viewer",
        is_active=True,
        is_platform_admin=False,
    )
    membership = TenantMembership(
        tenant_id=tenant_id,
        user_id=user.id,
        roles=["viewer"],
        group_permissions={},
    )
    dependency = require_permission("redfish:write")

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            dependency(
                x_permissions=None,
                tenant_id=tenant_id,
                actor_user_id=user.id,
                session=FakeAuthSession(user, membership),
            )
        )

    assert exc.value.status_code == 403

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from jose import jwt

from app.api.deps import AuthContext, auth_context_dep, platform_admin_dep, require_permission, tenant_id_dep
from app.api.deps import _permissions_for_roles
from app.api.routes.auth import login_for_access_token
from app.core.config import get_settings
from app.core.passwords import hash_password, verify_password
from app.api.routes.tenants import _audit_logs_visible_to_context
from app.models import AuditLog, Tenant, TenantMembership, User
from app.models.domain import TenantStatus
from app.schemas.auth import LoginRequest


class FakeAuthSession:
    def __init__(
        self,
        user: User | None,
        membership: TenantMembership | None,
        tenant: Tenant | None = None,
    ) -> None:
        self.user = user
        self.membership = membership
        self.tenant = tenant or (
            Tenant(id=membership.tenant_id, name="Production", slug="prod", status=TenantStatus.active)
            if membership is not None
            else None
        )

    async def get(self, model, key):
        if model is User and self.user and self.user.id == key:
            return self.user
        if model is Tenant and self.tenant and self.tenant.id == key:
            return self.tenant
        return None

    async def scalar(self, statement):
        del statement
        return self.membership


class FakeLoginSession:
    def __init__(self, tenant: Tenant | None, user: User | None, membership: TenantMembership | None) -> None:
        self.tenant = tenant
        self.user = user
        self.membership = membership
        self.added = []
        self.committed = False
        self.calls = 0

    async def scalar(self, statement):
        del statement
        self.calls += 1
        if self.calls == 1:
            return self.tenant
        if self.calls == 2:
            return self.user
        return self.membership

    def add(self, value):
        self.added.append(value)

    async def commit(self):
        self.committed = True


class VisibleAuditEndpointSession:
    def __init__(self, endpoint_ids: set[uuid.UUID]) -> None:
        self.endpoint_ids = endpoint_ids

    async def scalars(self, _statement):
        return list(self.endpoint_ids)


def signed_access_token(*, tenant_id: uuid.UUID, user_id: uuid.UUID | None = None, overrides: dict | None = None) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id or uuid.uuid4()),
        "tenant_id": str(tenant_id),
        "iss": "redfish-controller",
        "aud": "redfish-controller-api",
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
        "token_use": "access",
        "jti": str(uuid.uuid4()),
    }
    if overrides:
        claims.update(overrides)
    return jwt.encode(claims, "unit-test-secret", algorithm="HS256")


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
    token = signed_access_token(tenant_id=tenant_id)

    assert tenant_id_dep(authorization=f"Bearer {token}", x_tenant_id=None) == tenant_id


def test_tenant_id_dep_rejects_mismatched_header_tenant() -> None:
    token = signed_access_token(tenant_id=uuid.uuid4())

    with pytest.raises(HTTPException) as exc:
        tenant_id_dep(authorization=f"Bearer {token}", x_tenant_id=str(uuid.uuid4()))

    assert exc.value.status_code == 403


def test_tenant_id_dep_rejects_token_missing_required_claims() -> None:
    tenant_id = uuid.uuid4()
    token = signed_access_token(tenant_id=tenant_id, overrides={"token_use": "refresh"})

    with pytest.raises(HTTPException) as exc:
        tenant_id_dep(authorization=f"Bearer {token}", x_tenant_id=None)

    assert exc.value.status_code == 401


def test_password_hash_verifies_without_storing_raw_password() -> None:
    password_hash = hash_password("correct horse battery staple")

    assert "correct horse battery staple" not in password_hash
    assert password_hash.startswith("pbkdf2_sha256$")
    assert password_hash != hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", password_hash)
    assert not verify_password("wrong password", password_hash)


def test_login_issues_signed_bearer_token_for_tenant_member() -> None:
    tenant = Tenant(id=uuid.uuid4(), name="Production", slug="prod", status=TenantStatus.active)
    user = User(
        id=uuid.uuid4(),
        email="operator@example.com",
        display_name="Operator",
        hashed_password=hash_password("correct horse battery staple"),
        is_active=True,
        is_platform_admin=False,
    )
    membership = TenantMembership(
        tenant_id=tenant.id,
        user_id=user.id,
        roles=["operator"],
        group_permissions={},
    )
    session = FakeLoginSession(tenant, user, membership)

    token = asyncio.run(
        login_for_access_token(
            LoginRequest(
                email="operator@example.com",
                password="correct horse battery staple",
                tenant_slug="prod",
            ),
            session=session,
        )
    )
    claims = jwt.decode(
        token.access_token,
        "unit-test-secret",
        algorithms=["HS256"],
        audience="redfish-controller-api",
        issuer="redfish-controller",
    )

    assert token.token_type == "bearer"
    assert claims["sub"] == str(user.id)
    assert claims["tenant_id"] == str(tenant.id)
    assert claims["roles"] == ["operator"]
    assert "redfish:operation:reset" in claims["permissions"]
    assert "redfish:operation:reset" in token.permissions
    assert claims["token_use"] == "access"
    assert claims["aud"] == "redfish-controller-api"
    assert session.committed is True
    assert any(isinstance(item, AuditLog) and item.action == "auth.login" for item in session.added)


def test_login_rejects_wrong_password_without_revealing_user_state() -> None:
    tenant = Tenant(id=uuid.uuid4(), name="Production", slug="prod", status=TenantStatus.active)
    user = User(
        id=uuid.uuid4(),
        email="operator@example.com",
        display_name="Operator",
        hashed_password=hash_password("correct horse battery staple"),
        is_active=True,
    )
    session = FakeLoginSession(tenant, user, None)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            login_for_access_token(
                LoginRequest(email="operator@example.com", password="wrong-password", tenant_slug="prod"),
                session=session,
            )
        )

    assert exc.value.status_code == 401
    assert exc.value.detail == "invalid credentials"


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
    assert context.endpoint_group_ids is None


def test_auth_context_parses_endpoint_group_scope() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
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
        group_permissions={"endpoint_group_ids": [str(group_id), "not-a-uuid"]},
    )

    context = asyncio.run(
        auth_context_dep(
            tenant_id=tenant_id,
            actor_user_id=user.id,
            session=FakeAuthSession(user, membership),
        )
    )

    assert context.endpoint_group_ids == frozenset({group_id})


def test_auth_context_rejects_suspended_tenant_for_existing_token() -> None:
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
        group_permissions={},
    )
    suspended_tenant = Tenant(
        id=tenant_id,
        name="Suspended",
        slug="suspended",
        status=TenantStatus.suspended,
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            auth_context_dep(
                tenant_id=tenant_id,
                actor_user_id=user.id,
                session=FakeAuthSession(user, membership, suspended_tenant),
            )
        )

    assert exc.value.status_code == 403
    assert exc.value.detail == "tenant is not active"


def test_audit_log_scope_hides_cross_group_entries() -> None:
    tenant_id = uuid.uuid4()
    allowed_group_id = uuid.uuid4()
    blocked_group_id = uuid.uuid4()
    visible_endpoint_id = uuid.uuid4()
    blocked_endpoint_id = uuid.uuid4()
    logs = [
        AuditLog(
            tenant_id=tenant_id,
            action="endpoint.update",
            resource_type="endpoint",
            resource_id=str(visible_endpoint_id),
        ),
        AuditLog(
            tenant_id=tenant_id,
            action="endpoint.update",
            resource_type="endpoint",
            resource_id=str(blocked_endpoint_id),
        ),
        AuditLog(
            tenant_id=tenant_id,
            action="job.discovery.create",
            resource_type="job",
            resource_id=str(uuid.uuid4()),
            after={"assign_group_ids": [str(allowed_group_id)]},
        ),
        AuditLog(
            tenant_id=tenant_id,
            action="job.discovery.create",
            resource_type="job",
            resource_id=str(uuid.uuid4()),
            after={"assign_group_ids": [str(blocked_group_id)]},
        ),
        AuditLog(
            tenant_id=tenant_id,
            action="tenant.membership.upsert",
            resource_type="tenant_membership",
            resource_id=str(uuid.uuid4()),
        ),
    ]
    auth_context = AuthContext(
        tenant_id=tenant_id,
        actor_user_id=uuid.uuid4(),
        permissions=frozenset({"audit:read"}),
        endpoint_group_ids=frozenset({allowed_group_id}),
    )

    visible_logs = asyncio.run(
        _audit_logs_visible_to_context(
            VisibleAuditEndpointSession({visible_endpoint_id}),
            tenant_id=tenant_id,
            logs=logs,
            auth_context=auth_context,
        )
    )

    assert [log.action for log in visible_logs] == ["endpoint.update", "job.discovery.create"]


def test_tenant_admin_membership_ignores_endpoint_group_scope() -> None:
    tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="admin@example.com",
        display_name="Admin",
        is_active=True,
        is_platform_admin=False,
    )
    membership = TenantMembership(
        tenant_id=tenant_id,
        user_id=user.id,
        roles=["tenant_admin"],
        group_permissions={"endpoint_group_ids": [str(uuid.uuid4())]},
    )

    context = asyncio.run(
        auth_context_dep(
            tenant_id=tenant_id,
            actor_user_id=user.id,
            session=FakeAuthSession(user, membership),
        )
    )

    assert "*" in context.permissions
    assert context.endpoint_group_ids is None


def test_firmware_plan_read_permission_does_not_grant_create() -> None:
    viewer_permissions = _permissions_for_roles(["viewer"])
    operator_permissions = _permissions_for_roles(["operator"])

    assert "firmware:plan:read" in viewer_permissions
    assert "firmware:plan:read" in operator_permissions
    assert "firmware:plan:create" not in viewer_permissions
    assert "firmware:artifact:write" not in viewer_permissions
    assert "firmware:plan:create" in operator_permissions
    assert "firmware:artifact:write" in operator_permissions


def test_agent_plan_permissions_are_not_capability_read() -> None:
    viewer_permissions = _permissions_for_roles(["viewer"])
    operator_permissions = _permissions_for_roles(["operator"])

    assert "capability:read" in viewer_permissions
    assert "events:read" in viewer_permissions
    assert "agent:plan:read" not in viewer_permissions
    assert "agent:plan:create" not in viewer_permissions
    assert "events:read" in operator_permissions
    assert "agent:plan:read" in operator_permissions
    assert "agent:plan:create" in operator_permissions


def test_dashboard_permissions_split_read_and_write() -> None:
    viewer_permissions = _permissions_for_roles(["viewer"])
    operator_permissions = _permissions_for_roles(["operator"])

    assert "dashboard:read" in viewer_permissions
    assert "dashboard:write" not in viewer_permissions
    assert "dashboard:read" in operator_permissions
    assert "dashboard:write" in operator_permissions


def test_trust_permissions_are_operator_only() -> None:
    viewer_permissions = _permissions_for_roles(["viewer"])
    operator_permissions = _permissions_for_roles(["operator"])

    assert "trust:read" not in viewer_permissions
    assert "trust:write" not in viewer_permissions
    assert "trust:insecure" not in viewer_permissions
    assert "trust:read" in operator_permissions
    assert "trust:write" in operator_permissions
    assert "trust:insecure" in operator_permissions


def test_operator_role_can_preview_supported_redfish_operations() -> None:
    operator_permissions = _permissions_for_roles(["operator"])
    operations = {
        "bios_settings",
        "boot_override",
        "power_cycle",
        "power_off",
        "power_on",
        "reset",
        "virtual_media_attach",
        "virtual_media_detach",
    }

    assert "redfish:write" in operator_permissions
    for operation in operations:
        assert f"redfish:operation:{operation}" in operator_permissions


def test_dev_header_mode_does_not_wildcard_real_bearer_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="operator@example.com",
        display_name="Operator",
        is_active=True,
        is_platform_admin=False,
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            auth_context_dep(
                authorization="Bearer real-token-present",
                tenant_id=tenant_id,
                actor_user_id=user.id,
                session=FakeAuthSession(user, None),
            )
        )

    assert exc.value.status_code == 403


def test_permission_dependency_dev_bearer_does_not_wildcard_missing_membership(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="operator@example.com",
        display_name="Operator",
        is_active=True,
        is_platform_admin=False,
    )
    dependency = require_permission("redfish:write")

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            dependency(
                authorization="Bearer real-token-present",
                x_permissions=None,
                tenant_id=tenant_id,
                actor_user_id=user.id,
                session=FakeAuthSession(user, None),
            )
        )

    assert exc.value.status_code == 403


def test_platform_admin_dep_requires_configured_token_even_in_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    monkeypatch.delenv("PLATFORM_ADMIN_TOKEN", raising=False)
    get_settings.cache_clear()

    with pytest.raises(HTTPException) as exc:
        platform_admin_dep(x_platform_admin_token=None)

    assert exc.value.status_code == 503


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

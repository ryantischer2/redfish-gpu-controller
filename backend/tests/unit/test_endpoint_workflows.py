import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.api.deps import AuthContext
from app.api.deps import session_dep
from app.api.routes.endpoints import (
    EndpointCsvUpload,
    _credential_list_query,
    _credential_preview_read,
    _create_csv_preview_token,
    _decode_endpoint_cursor,
    _encode_endpoint_cursor,
    _endpoint_in_group_scope,
    _endpoint_list_query,
    _plan_endpoint_csv_import,
    _parse_bool,
    _parse_labels,
    _parse_port,
    _parse_uuid_list,
    _require_unscoped_endpoint_write,
    _trust_bundle_list_query,
    _verify_csv_preview_token,
    router as endpoints_router,
)
from app.core.config import get_settings
from app.core.crypto import encrypt_secret
from app.models import Credential, Endpoint, EndpointGroup, TrustBundle
from app.schemas.endpoints import CredentialCreate, EndpointCreate, EndpointUpdate, GroupCreate
from app.services.credentials import CredentialPreview, preview_credential_for_endpoint, resolve_credential_for_endpoint


VALID_TEST_CA_PEM = """-----BEGIN CERTIFICATE-----
MIIDFTCCAf2gAwIBAgIUJB5MWojP5yIsBHvsusFTes4WfzwwDQYJKoZIhvcNAQEL
BQAwGjEYMBYGA1UEAwwPcmVkZmlzaC10ZXN0LWNhMB4XDTI2MDYyMzE1MzgyOFoX
DTI2MDcyMzE1MzgyOFowGjEYMBYGA1UEAwwPcmVkZmlzaC10ZXN0LWNhMIIBIjAN
BgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAqw5R/c8jBxq+kqvz8JFbkcAm+Ibo
SnCZpZuBkX8aKXjKuKLXk+WH+bbAfYTclizz/H5irlZzzrmR1gEoc5hT8Mxv/bJ5
gOqXkbzOrj+snVvQ63AzXJVnaFeTBZnpzaiMv0qvdOgVc5UerX6kL/a0tF4hi4Gm
TosVXNU3Cw3ie5Jli81jndd69apkp8Uz/W/BlExH7vDjkaMRhh1tgthQh8iuBXyS
2kksUXzyW0SsUdZa0nJS36WhXluGVhbtTTMzwjDZdpS87Dn5iK8ld1RwOie17j0d
ahaexjEOyWfvlxaOZjrYfv2vc2/PhUSvjk1/3xnL+AEyfEIRXup1ypXlvwIDAQAB
o1MwUTAdBgNVHQ4EFgQUnOzmfpEFC2IYngtOb++DTLvdDwIwHwYDVR0jBBgwFoAU
nOzmfpEFC2IYngtOb++DTLvdDwIwDwYDVR0TAQH/BAUwAwEB/zANBgkqhkiG9w0B
AQsFAAOCAQEAiADFDItvdD12nxITgWi43pdt1hkA1s68qJ2DzbIgI5Vd9Ug1h7nD
XaPqSF3j66N+1zs0uMDe1DTY932BKcior6ubE9k0/2tgOtxLKNsVvkLGKk7OGwqe
p0l19t6sg1dFT4aZOdyLy5+9A2Kh5kkeXlzxovTwEM7Vrt0LFRugsLWKFpM87OIY
BO+B49Gf6DiAjVHBOdkejMRpyDQ8B98A6UyM/3Ala+Yj/npzeRF2G/Q2GOD8YWXU
vooIEjrxGNgL9HhZ4D/HXZxa6CheFJn4Bp2OR4oRPFDOlrCeYxDV1gsgF1bxloTy
fBFcTH7vnSDn2gXoyPl8DufgllMvnNUf+Q==
-----END CERTIFICATE-----"""


class FakeScalarResult:
    def __init__(self, values: list):
        self._values = values

    def first(self):
        return self._values[0] if self._values else None

    def all(self) -> list:
        return self._values


class FakeCredentialSession:
    def __init__(
        self,
        *,
        endpoint_credentials: list[Credential] | None = None,
        group_ids: list[uuid.UUID] | None = None,
        group_credentials: list[Credential] | None = None,
        tenant_credentials: list[Credential] | None = None,
    ) -> None:
        self._results = [endpoint_credentials or [], group_ids or []]
        if group_ids:
            self._results.append(group_credentials or [])
        self._results.append(tenant_credentials or [])
        self.calls = 0

    async def scalars(self, statement):
        del statement
        result = FakeScalarResult(self._results[self.calls])
        self.calls += 1
        return result


class FakeCsvSession:
    def __init__(
        self,
        *,
        existing_endpoints: list[Endpoint] | None = None,
        groups: list[EndpointGroup] | None = None,
    ) -> None:
        self._results = [existing_endpoints or [], groups or []]
        self.calls = 0

    async def scalars(self, statement):
        del statement
        result = FakeScalarResult(self._results[self.calls])
        self.calls += 1
        return result


class FakeEndpointScopeSession:
    def __init__(self, endpoint_id: uuid.UUID | None) -> None:
        self.endpoint_id = endpoint_id

    async def scalar(self, _statement):
        return self.endpoint_id


def test_endpoint_cursor_round_trips() -> None:
    endpoint = Endpoint(id=uuid.uuid4(), hostname="bmc-01")

    hostname, endpoint_id = _decode_endpoint_cursor(_encode_endpoint_cursor(endpoint))

    assert hostname == endpoint.hostname
    assert endpoint_id == endpoint.id


def test_endpoint_list_query_applies_group_scope_without_duplicates() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()

    statement = _endpoint_list_query(
        tenant_id=tenant_id,
        q=None,
        status=None,
        group_id=None,
        cursor=None,
        endpoint_group_ids=frozenset({group_id}),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "EXISTS" in rendered
    assert "endpoint_group_memberships" in rendered
    assert str(group_id) in rendered


def test_endpoint_list_query_denies_group_filter_outside_scope() -> None:
    tenant_id = uuid.uuid4()

    statement = _endpoint_list_query(
        tenant_id=tenant_id,
        q=None,
        status=None,
        group_id=uuid.uuid4(),
        cursor=None,
        endpoint_group_ids=frozenset({uuid.uuid4()}),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "false" in rendered.lower()


def test_endpoint_scope_helper_fails_closed_for_empty_scope() -> None:
    visible = asyncio.run(
        _endpoint_in_group_scope(
            FakeEndpointScopeSession(endpoint_id=uuid.uuid4()),
            uuid.uuid4(),
            uuid.uuid4(),
            frozenset(),
        )
    )

    assert visible is False


def test_endpoint_scope_helper_allows_matching_membership() -> None:
    endpoint_id = uuid.uuid4()
    visible = asyncio.run(
        _endpoint_in_group_scope(
            FakeEndpointScopeSession(endpoint_id=endpoint_id),
            uuid.uuid4(),
            endpoint_id,
            frozenset({uuid.uuid4()}),
        )
    )

    assert visible is True


def test_group_scoped_membership_cannot_perform_tenant_endpoint_writes() -> None:
    with pytest.raises(HTTPException) as exc:
        _require_unscoped_endpoint_write(
            AuthContext(
                tenant_id=uuid.uuid4(),
                actor_user_id=uuid.uuid4(),
                permissions=frozenset({"endpoint:write"}),
                endpoint_group_ids=frozenset({uuid.uuid4()}),
            )
        )

    assert exc.value.status_code == 403


def test_credential_list_query_scopes_group_and_endpoint_credentials() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()

    statement = _credential_list_query(
        tenant_id=tenant_id,
        endpoint_group_ids=frozenset({group_id}),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "credentials.group_id IN" in rendered
    assert "credentials.endpoint_id IN" in rendered
    assert "endpoint_group_memberships" in rendered
    assert str(group_id) in rendered


def test_trust_bundle_list_query_scopes_to_allowed_groups() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()

    statement = _trust_bundle_list_query(
        tenant_id=tenant_id,
        endpoint_group_ids=frozenset({group_id}),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "trust_bundles.group_id IN" in rendered
    assert str(group_id) in rendered


def test_invalid_endpoint_cursor_returns_400() -> None:
    with pytest.raises(HTTPException) as exc:
        _decode_endpoint_cursor("not-json")

    assert exc.value.status_code == 400


def test_csv_import_parsers_accept_production_fields() -> None:
    group_id = uuid.uuid4()

    assert _parse_uuid_list(f"{group_id}") == [group_id]
    assert _parse_labels('{"rack":"R14","platform":"gpu"}') == {"rack": "R14", "platform": "gpu"}
    assert _parse_port("8443") == 8443
    assert _parse_bool("false", default=True) is False


def test_csv_import_parser_rejects_invalid_labels() -> None:
    with pytest.raises(ValueError):
        _parse_labels("[1,2,3]")


def test_csv_import_parser_rejects_secret_like_labels() -> None:
    with pytest.raises(ValueError, match="secret-like keys"):
        _parse_labels('{"token":"raw-token"}')

    with pytest.raises(ValueError, match="secret-like values"):
        _parse_labels('{"image_url":"https://redfish:pass@example.test/boot.iso"}')


def test_csv_import_preview_plan_reports_create_and_update_counts() -> None:
    tenant_id = uuid.uuid4()
    group = EndpointGroup(id=uuid.uuid4(), tenant_id=tenant_id, name="rack-a")
    existing = Endpoint(id=uuid.uuid4(), tenant_id=tenant_id, hostname="existing-bmc", address="10.0.0.1")
    upload = EndpointCsvUpload(
        filename="endpoints.csv",
        rows=[
            {"hostname": "existing-bmc", "address": "10.0.0.10", "group_ids": str(group.id)},
            {"hostname": "new-bmc", "address": "10.0.0.11", "scheme": "http", "verify_tls": "false"},
        ],
        columns=["hostname", "address", "group_ids", "scheme", "verify_tls"],
        digest="digest",
    )

    plan = asyncio.run(
        _plan_endpoint_csv_import(
            FakeCsvSession(existing_endpoints=[existing], groups=[group]),
            tenant_id,
            upload,
        )
    )

    assert plan.can_import is True
    assert plan.created == 1
    assert plan.updated == 1
    assert plan.skipped == 0
    assert plan.errors == []
    assert plan.planned_endpoints[0].existing_endpoint_id == existing.id


def test_csv_import_preview_plan_blocks_duplicate_or_invalid_rows() -> None:
    tenant_id = uuid.uuid4()
    upload = EndpointCsvUpload(
        filename="endpoints.csv",
        rows=[
            {"hostname": "bmc-1", "address": "10.0.0.10"},
            {"hostname": "bmc-1", "address": "10.0.0.11"},
            {"hostname": "bmc-2", "address": "10.0.0.12", "scheme": "ftp"},
        ],
        columns=["hostname", "address", "scheme"],
        digest="digest",
    )

    plan = asyncio.run(_plan_endpoint_csv_import(FakeCsvSession(), tenant_id, upload))

    assert plan.can_import is False
    assert plan.created == 0
    assert plan.updated == 0
    assert plan.skipped == 3
    assert plan.planned_endpoints == []
    assert "duplicate hostname" in " ".join(plan.errors)
    assert "scheme must be http or https" in " ".join(plan.errors)


def test_csv_preview_token_is_bound_to_uploaded_content() -> None:
    tenant_id = uuid.uuid4()
    actor_user_id = uuid.uuid4()
    upload = EndpointCsvUpload(
        filename="endpoints.csv",
        rows=[{"hostname": "bmc-1", "address": "10.0.0.10"}],
        columns=["hostname", "address"],
        digest="digest-a",
    )
    token, _expires_at = _create_csv_preview_token(
        secret="unit-secret",
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        upload=upload,
        ttl=timedelta(minutes=5),
    )

    _verify_csv_preview_token(
        secret="unit-secret",
        token=token,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        upload=upload,
    )
    changed_upload = EndpointCsvUpload(
        filename="endpoints.csv",
        rows=upload.rows,
        columns=upload.columns,
        digest="digest-b",
    )
    with pytest.raises(ValueError, match="does not match"):
        _verify_csv_preview_token(
            secret="unit-secret",
            token=token,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            upload=changed_upload,
        )
    with pytest.raises(ValueError, match="expired"):
        _verify_csv_preview_token(
            secret="unit-secret",
            token=token,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            upload=upload,
            now=datetime.now(UTC) + timedelta(minutes=10),
        )


def test_endpoint_and_credential_write_schemas_reject_ambiguous_values() -> None:
    with pytest.raises(ValueError, match="scheme"):
        EndpointCreate(hostname="bmc-1", address="10.0.0.10", scheme="ftp")

    with pytest.raises(ValueError, match="secret-like keys"):
        EndpointCreate(hostname="bmc-1", address="10.0.0.10", labels={"password": "raw"})

    with pytest.raises(ValueError, match="secret-like values"):
        EndpointCreate(
            hostname="bmc-1",
            address="10.0.0.10",
            labels={"repository": "https://images.example.test/boot.iso?token=raw"},
        )

    with pytest.raises(ValueError, match="secret-like keys"):
        EndpointUpdate(labels={"nested": {"secret": "raw"}})

    with pytest.raises(ValueError, match="secret-like keys"):
        GroupCreate(name="rack-a", labels={"credential_id": "raw"})

    with pytest.raises(ValueError, match="not both group and endpoint"):
        CredentialCreate(
            name="ambiguous",
            username="operator",
            password="secret",
            group_id=uuid.uuid4(),
            endpoint_id=uuid.uuid4(),
        )


def test_credential_resolver_prefers_endpoint_scope_over_group_scope() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    endpoint_credential = _credential(
        tenant_id=tenant_id,
        endpoint_id=endpoint_id,
        group_id=None,
        name="endpoint",
        priority=50,
    )
    group_credential = _credential(
        tenant_id=tenant_id,
        endpoint_id=None,
        group_id=uuid.uuid4(),
        name="group",
        priority=1,
    )
    session = FakeCredentialSession(
        endpoint_credentials=[endpoint_credential],
        group_ids=[group_credential.group_id],
        group_credentials=[group_credential],
    )

    resolved = asyncio.run(resolve_credential_for_endpoint(session, tenant_id, endpoint_id))

    assert resolved is not None
    assert resolved.credential_id == endpoint_credential.id
    assert resolved.scope == "endpoint"
    assert resolved.username == "user-endpoint"
    assert resolved.password == "secret-endpoint"
    assert session.calls == 1


def test_credential_resolver_falls_back_to_group_scope() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    group_id = uuid.uuid4()
    group_credential = _credential(
        tenant_id=tenant_id,
        endpoint_id=None,
        group_id=group_id,
        name="group",
        priority=10,
    )
    session = FakeCredentialSession(
        endpoint_credentials=[],
        group_ids=[group_id],
        group_credentials=[group_credential],
    )

    resolved = asyncio.run(resolve_credential_for_endpoint(session, tenant_id, endpoint_id))

    assert resolved is not None
    assert resolved.credential_id == group_credential.id
    assert resolved.scope == "group"
    assert resolved.group_id == group_id
    assert session.calls == 3


def test_credential_resolver_falls_back_to_tenant_scope() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    credential = _credential(
        tenant_id=tenant_id,
        endpoint_id=None,
        group_id=None,
        name="tenant",
        priority=20,
    )
    session = FakeCredentialSession(
        endpoint_credentials=[],
        group_ids=[],
        group_credentials=[],
        tenant_credentials=[credential],
    )

    resolved = asyncio.run(resolve_credential_for_endpoint(session, tenant_id, endpoint_id))

    assert resolved is not None
    assert resolved.credential_id == credential.id
    assert resolved.scope == "tenant"
    assert resolved.group_id is None
    assert session.calls == 3


def test_credential_preview_does_not_return_decrypted_secret_material() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    credential = _credential(
        tenant_id=tenant_id,
        endpoint_id=endpoint_id,
        group_id=None,
        name="endpoint",
        priority=50,
    )
    session = FakeCredentialSession(endpoint_credentials=[credential])

    preview = asyncio.run(preview_credential_for_endpoint(session, tenant_id, endpoint_id))
    serialized = json.dumps(preview.__dict__, default=str)

    assert preview.resolved is True
    assert preview.can_decrypt is True
    assert preview.username_configured is True
    assert preview.password_configured is True
    assert "user-endpoint" not in serialized
    assert "secret-endpoint" not in serialized


def test_group_scoped_credential_preview_hides_tenant_credential_identity() -> None:
    credential_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    group_scoped_context = AuthContext(
        tenant_id=uuid.uuid4(),
        actor_user_id=uuid.uuid4(),
        permissions=frozenset({"credential:preview"}),
        endpoint_group_ids=frozenset({uuid.uuid4()}),
    )
    unscoped_context = AuthContext(
        tenant_id=group_scoped_context.tenant_id,
        actor_user_id=group_scoped_context.actor_user_id,
        permissions=frozenset({"*"}),
        endpoint_group_ids=None,
    )
    preview = CredentialPreview(
        endpoint_id=endpoint_id,
        resolved=True,
        credential_id=credential_id,
        credential_name="Tenant default BMC",
        scope="tenant",
        priority=10,
        can_decrypt=True,
        username_configured=True,
        password_configured=True,
    )

    scoped_response = _credential_preview_read(preview, group_scoped_context)
    unscoped_response = _credential_preview_read(preview, unscoped_context)

    assert scoped_response.resolved is True
    assert scoped_response.scope == "tenant"
    assert scoped_response.credential_id is None
    assert scoped_response.credential_name is None
    assert scoped_response.priority is None
    assert scoped_response.can_decrypt is True
    assert unscoped_response.credential_id == credential_id
    assert unscoped_response.credential_name == "Tenant default BMC"


def test_credential_list_route_returns_redacted_metadata_and_validates_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    credential = _credential(
        tenant_id=tenant_id,
        endpoint_id=uuid.uuid4(),
        group_id=None,
        name="Production BMC read",
        priority=10,
    )
    credential.created_at = datetime(2026, 6, 23, tzinfo=UTC)
    credential.updated_at = datetime(2026, 6, 23, tzinfo=UTC)
    app = FastAPI()
    app.include_router(endpoints_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return [credential]

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "credential:read",
    }

    response = client.get("/api/v1/credentials?limit=1", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body[0]["id"] == str(credential.id)
    assert body[0]["name"] == "Production BMC read"
    rendered = json.dumps(body).lower()
    assert "username" not in rendered
    assert "password" not in rendered
    assert "encrypted" not in rendered
    assert "user-production-bmc-read" not in rendered
    assert "secret-production-bmc-read" not in rendered
    for invalid_limit in ("0", "-1", "501"):
        invalid_response = client.get(f"/api/v1/credentials?limit={invalid_limit}", headers=headers)
        assert invalid_response.status_code == 422
    get_settings.cache_clear()


def test_credential_list_route_requires_credential_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    app = FastAPI()
    app.include_router(endpoints_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return []

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)

    response = client.get(
        "/api/v1/credentials?limit=1",
        headers={"X-Tenant-ID": str(tenant_id), "X-Permissions": "endpoint:read"},
    )

    assert response.status_code == 403
    get_settings.cache_clear()


def test_trust_bundle_routes_redact_pem_and_validate_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    group = EndpointGroup(id=uuid.uuid4(), tenant_id=tenant_id, name="Lab BMCs")
    now = datetime(2026, 6, 23, tzinfo=UTC)
    app = FastAPI()
    app.include_router(endpoints_router, prefix="/api/v1")

    class FakeSession:
        def __init__(self) -> None:
            self.added = []

        async def get(self, model, key):
            if model is EndpointGroup and key == group.id:
                return group
            return None

        async def scalars(self, _query):
            return [item for item in self.added if isinstance(item, TrustBundle)]

        def add(self, value):
            self.added.append(value)

        async def flush(self):
            for item in self.added:
                if getattr(item, "id", None) is None:
                    item.id = uuid.uuid4()
                if hasattr(item, "created_at") and getattr(item, "created_at", None) is None:
                    item.created_at = now
                if hasattr(item, "updated_at") and getattr(item, "updated_at", None) is None:
                    item.updated_at = now

        async def commit(self):
            return None

        async def refresh(self, _value):
            return None

    fake_session = FakeSession()

    async def fake_session_dep():
        yield fake_session

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "trust:read,trust:write",
    }
    create_response = client.post(
        "/api/v1/trust-bundles",
        json={"name": "Lab self-signed CA", "group_id": str(group.id), "pem_bundle": VALID_TEST_CA_PEM},
        headers=headers,
    )
    list_response = client.get("/api/v1/trust-bundles?limit=10", headers=headers)

    assert create_response.status_code == 200
    created = create_response.json()
    assert created["name"] == "Lab self-signed CA"
    assert created["group_id"] == str(group.id)
    assert created["pem_configured"] is True
    assert "pem_bundle" not in created
    assert VALID_TEST_CA_PEM not in json.dumps(created)
    assert list_response.status_code == 200
    listed = list_response.json()
    assert listed[0]["id"] == created["id"]
    rendered = json.dumps(listed)
    assert "pem_bundle" not in rendered
    assert "redfish-test-ca" not in rendered
    audit_entry = next(item for item in fake_session.added if getattr(item, "action", None) == "trust_bundle.create")
    assert audit_entry.sensitivity == "secret"
    assert audit_entry.after == {"redacted": True}
    assert "redfish-test-ca" not in json.dumps(audit_entry.after)
    get_settings.cache_clear()


def test_trust_bundle_routes_reject_missing_material_and_viewer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    app = FastAPI()
    app.include_router(endpoints_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return []

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)

    forbidden_response = client.get(
        "/api/v1/trust-bundles",
        headers={"X-Tenant-ID": str(tenant_id), "X-Permissions": "endpoint:read"},
    )
    missing_material_response = client.post(
        "/api/v1/trust-bundles",
        json={"name": "empty trust"},
        headers={"X-Tenant-ID": str(tenant_id), "X-Permissions": "trust:write"},
    )
    invalid_pem_response = client.post(
        "/api/v1/trust-bundles",
        json={"name": "bad pem", "pem_bundle": "not a certificate"},
        headers={"X-Tenant-ID": str(tenant_id), "X-Permissions": "trust:write"},
    )
    insecure_without_permission_response = client.post(
        "/api/v1/trust-bundles",
        json={"name": "insecure trust", "allow_insecure": True},
        headers={"X-Tenant-ID": str(tenant_id), "X-Permissions": "trust:write"},
    )

    assert forbidden_response.status_code == 403
    assert missing_material_response.status_code == 400
    assert invalid_pem_response.status_code == 400
    assert insecure_without_permission_response.status_code == 403
    get_settings.cache_clear()


def _credential(
    *,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID | None,
    group_id: uuid.UUID | None,
    name: str,
    priority: int,
) -> Credential:
    suffix = name.replace(" ", "-")
    return Credential(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=name,
        group_id=group_id,
        endpoint_id=endpoint_id,
        priority=priority,
        enabled=True,
        encrypted_username=encrypt_secret(f"user-{suffix}"),
        encrypted_password=encrypt_secret(f"secret-{suffix}"),
    )

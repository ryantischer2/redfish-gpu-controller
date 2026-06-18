import asyncio
import json
import uuid

import pytest
from fastapi import HTTPException

from app.api.routes.endpoints import (
    _decode_endpoint_cursor,
    _encode_endpoint_cursor,
    _parse_bool,
    _parse_labels,
    _parse_port,
    _parse_uuid_list,
)
from app.core.crypto import encrypt_secret
from app.models import Credential, Endpoint
from app.services.credentials import preview_credential_for_endpoint, resolve_credential_for_endpoint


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


def test_endpoint_cursor_round_trips() -> None:
    endpoint = Endpoint(id=uuid.uuid4(), hostname="bmc-01")

    hostname, endpoint_id = _decode_endpoint_cursor(_encode_endpoint_cursor(endpoint))

    assert hostname == endpoint.hostname
    assert endpoint_id == endpoint.id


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

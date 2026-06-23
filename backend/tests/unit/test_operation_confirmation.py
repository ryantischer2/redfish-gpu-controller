import asyncio
from datetime import UTC, datetime, timedelta
import uuid

import pytest

from app.services.operation_confirmation import (
    InvalidOperationConfirmation,
    consume_operation_confirmation,
    create_operation_confirmation_token,
    store_operation_confirmation,
    token_fingerprint,
    verify_operation_confirmation_token,
)


class FakeConfirmationSession:
    def __init__(self) -> None:
        self.records = []

    def add(self, record) -> None:
        self.records.append(record)

    async def scalar(self, statement):
        del statement
        return self.records[0] if self.records else None


def test_operation_confirmation_token_round_trips_with_endpoint_order_insensitive() -> None:
    tenant_id = uuid.uuid4()
    endpoint_ids = [uuid.uuid4(), uuid.uuid4()]

    token, expires_at = create_operation_confirmation_token(
        secret="test-secret",
        tenant_id=tenant_id,
        actor_user_id=None,
        operation="power_cycle",
        endpoint_ids=endpoint_ids,
    )
    confirmation = verify_operation_confirmation_token(
        secret="test-secret",
        token=token,
        tenant_id=tenant_id,
        actor_user_id=None,
        operation="power_cycle",
        endpoint_ids=list(reversed(endpoint_ids)),
    )

    assert token.startswith("confirm.")
    assert confirmation.expires_at == expires_at
    assert confirmation.endpoint_ids == tuple(sorted(endpoint_ids, key=str))
    assert confirmation.execution_enabled is False
    assert token not in token_fingerprint(token)


def test_operation_confirmation_token_rejects_execution_mode_drift() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    token, _expires_at = create_operation_confirmation_token(
        secret="test-secret",
        tenant_id=tenant_id,
        actor_user_id=None,
        operation="virtual_media_attach",
        endpoint_ids=[endpoint_id],
        execution_enabled=False,
    )

    with pytest.raises(InvalidOperationConfirmation, match="execution mode"):
        verify_operation_confirmation_token(
            secret="test-secret",
            token=token,
            tenant_id=tenant_id,
            actor_user_id=None,
            operation="virtual_media_attach",
            endpoint_ids=[endpoint_id],
            execution_enabled=True,
        )


def test_operation_confirmation_token_rejects_guessable_legacy_value() -> None:
    with pytest.raises(InvalidOperationConfirmation):
        verify_operation_confirmation_token(
            secret="test-secret",
            token="confirm:power_cycle:2",
            tenant_id=uuid.uuid4(),
            actor_user_id=None,
            operation="power_cycle",
            endpoint_ids=[uuid.uuid4(), uuid.uuid4()],
        )


def test_operation_confirmation_record_consumes_token_once() -> None:
    session = FakeConfirmationSession()
    tenant_id = uuid.uuid4()
    actor_user_id = uuid.uuid4()
    endpoint_ids = [uuid.uuid4(), uuid.uuid4()]
    token, expires_at = create_operation_confirmation_token(
        secret="test-secret",
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        operation="power_cycle",
        endpoint_ids=endpoint_ids,
    )

    asyncio.run(
        store_operation_confirmation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            operation="power_cycle",
            endpoint_ids=endpoint_ids,
            token=token,
            expires_at=expires_at,
        )
    )
    record = asyncio.run(
        consume_operation_confirmation(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            operation="power_cycle",
            endpoint_ids=list(reversed(endpoint_ids)),
            token=token,
        )
    )

    assert record.consumed_at is not None
    assert record.token_fingerprint == token_fingerprint(token)
    assert token not in record.token_fingerprint
    with pytest.raises(InvalidOperationConfirmation, match="already consumed"):
        asyncio.run(
            consume_operation_confirmation(
                session,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                operation="power_cycle",
                endpoint_ids=endpoint_ids,
                token=token,
            )
        )


def test_operation_confirmation_record_rejects_unpreviewed_token() -> None:
    token, _expires_at = create_operation_confirmation_token(
        secret="test-secret",
        tenant_id=uuid.uuid4(),
        actor_user_id=None,
        operation="reset",
        endpoint_ids=[uuid.uuid4()],
    )

    with pytest.raises(InvalidOperationConfirmation, match="not previewed"):
        asyncio.run(
            consume_operation_confirmation(
                FakeConfirmationSession(),
                tenant_id=uuid.uuid4(),
                actor_user_id=None,
                operation="reset",
                endpoint_ids=[uuid.uuid4()],
                token=token,
            )
        )


def test_operation_confirmation_token_rejects_expired_token() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    token, _ = create_operation_confirmation_token(
        secret="test-secret",
        tenant_id=tenant_id,
        actor_user_id=None,
        operation="reset",
        endpoint_ids=[endpoint_id],
        ttl=timedelta(seconds=1),
    )

    with pytest.raises(InvalidOperationConfirmation):
        verify_operation_confirmation_token(
            secret="test-secret",
            token=token,
            tenant_id=tenant_id,
            actor_user_id=None,
            operation="reset",
            endpoint_ids=[endpoint_id],
            now=datetime.now(UTC) + timedelta(minutes=1),
        )

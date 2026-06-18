from datetime import UTC, datetime, timedelta
import uuid

import pytest

from app.services.operation_confirmation import (
    InvalidOperationConfirmation,
    create_operation_confirmation_token,
    token_fingerprint,
    verify_operation_confirmation_token,
)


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
    assert token not in token_fingerprint(token)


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

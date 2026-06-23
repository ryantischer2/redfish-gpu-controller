import base64
import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OperationConfirmationToken


class InvalidOperationConfirmation(ValueError):
    pass


@dataclass(frozen=True)
class OperationConfirmation:
    operation: str
    tenant_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    endpoint_ids: tuple[uuid.UUID, ...]
    expires_at: datetime
    execution_enabled: bool


def create_operation_confirmation_token(
    *,
    secret: str,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    operation: str,
    endpoint_ids: list[uuid.UUID],
    execution_enabled: bool = False,
    ttl: timedelta = timedelta(minutes=15),
) -> tuple[str, datetime]:
    expires_at = datetime.fromtimestamp(int((datetime.now(UTC) + ttl).timestamp()), tz=UTC)
    payload = {
        "tenant_id": str(tenant_id),
        "actor_user_id": str(actor_user_id) if actor_user_id else None,
        "operation": operation,
        "endpoint_ids": sorted(str(endpoint_id) for endpoint_id in endpoint_ids),
        "execution_enabled": execution_enabled,
        "expires_at": int(expires_at.timestamp()),
        "nonce": uuid.uuid4().hex,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_segment = _base64url_encode(payload_bytes)
    signature = _sign(secret, payload_segment)
    return f"confirm.{payload_segment}.{signature}", expires_at


def verify_operation_confirmation_token(
    *,
    secret: str,
    token: str | None,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    operation: str,
    endpoint_ids: list[uuid.UUID],
    execution_enabled: bool | None = None,
    now: datetime | None = None,
) -> OperationConfirmation:
    if not token:
        raise InvalidOperationConfirmation("missing confirmation token")
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "confirm":
        raise InvalidOperationConfirmation("invalid confirmation token format")
    _, payload_segment, signature = parts
    expected_signature = _sign(secret, payload_segment)
    if not hmac.compare_digest(signature, expected_signature):
        raise InvalidOperationConfirmation("invalid confirmation token signature")

    try:
        payload = json.loads(_base64url_decode(payload_segment).decode("utf-8"))
        payload_tenant_id = uuid.UUID(payload["tenant_id"])
        payload_actor_user_id = uuid.UUID(payload["actor_user_id"]) if payload.get("actor_user_id") else None
        payload_endpoint_ids = tuple(uuid.UUID(endpoint_id) for endpoint_id in payload["endpoint_ids"])
        payload_execution_enabled = bool(payload["execution_enabled"])
        expires_at = datetime.fromtimestamp(int(payload["expires_at"]), tz=UTC)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise InvalidOperationConfirmation("invalid confirmation token payload") from exc

    expected_endpoint_ids = tuple(sorted(endpoint_ids, key=str))
    if (
        payload_tenant_id != tenant_id
        or payload_actor_user_id != actor_user_id
        or payload["operation"] != operation
        or payload_endpoint_ids != expected_endpoint_ids
    ):
        raise InvalidOperationConfirmation("confirmation token does not match requested operation")
    if execution_enabled is not None and payload_execution_enabled != execution_enabled:
        raise InvalidOperationConfirmation("confirmation token does not match current execution mode")
    if expires_at <= (now or datetime.now(UTC)):
        raise InvalidOperationConfirmation("confirmation token expired")

    return OperationConfirmation(
        operation=operation,
        tenant_id=payload_tenant_id,
        actor_user_id=payload_actor_user_id,
        endpoint_ids=payload_endpoint_ids,
        expires_at=expires_at,
        execution_enabled=payload_execution_enabled,
    )


def token_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def store_operation_confirmation(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    operation: str,
    endpoint_ids: list[uuid.UUID],
    token: str,
    expires_at: datetime,
    operation_targets: list[dict] | None = None,
) -> OperationConfirmationToken:
    record = OperationConfirmationToken(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        operation=operation,
        endpoint_ids=_endpoint_id_values(endpoint_ids),
        operation_targets=operation_targets or [],
        token_fingerprint=token_fingerprint(token),
        expires_at=expires_at,
    )
    session.add(record)
    return record


async def consume_operation_confirmation(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    operation: str,
    endpoint_ids: list[uuid.UUID],
    token: str,
    now: datetime | None = None,
) -> OperationConfirmationToken:
    record = await session.scalar(
        select(OperationConfirmationToken)
        .where(OperationConfirmationToken.token_fingerprint == token_fingerprint(token))
        .with_for_update()
    )
    if record is None:
        raise InvalidOperationConfirmation("confirmation token was not previewed")
    if (
        record.tenant_id != tenant_id
        or record.actor_user_id != actor_user_id
        or record.operation != operation
        or record.endpoint_ids != _endpoint_id_values(endpoint_ids)
    ):
        raise InvalidOperationConfirmation("confirmation token record does not match requested operation")
    if record.consumed_at is not None:
        raise InvalidOperationConfirmation("confirmation token already consumed")
    consumed_at = now or datetime.now(UTC)
    if record.expires_at <= consumed_at:
        raise InvalidOperationConfirmation("confirmation token expired")
    record.consumed_at = consumed_at
    return record


def _endpoint_id_values(endpoint_ids: list[uuid.UUID]) -> list[str]:
    return sorted(str(endpoint_id) for endpoint_id in endpoint_ids)


def _sign(secret: str, payload_segment: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_segment.encode("ascii"), hashlib.sha256).digest()
    return _base64url_encode(digest)


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _base64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}".encode("ascii"))

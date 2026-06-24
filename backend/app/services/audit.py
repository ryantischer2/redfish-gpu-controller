import uuid
import hashlib
import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog

_SENSITIVE_KEY_FRAGMENTS = (
    "authorization",
    "bearer",
    "credential",
    "encrypted",
    "image",
    "password",
    "pem",
    "private_key",
    "secret",
    "token",
)
_PRIVATE_AUDIT_KEYS = {"execution_parameters", "execution_parameters_encrypted"}
_PEM_BLOCK_RE = re.compile(r"-----BEGIN [A-Z0-9 ]+-----")


async def record_audit(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    sensitivity: str = "normal",
    before: dict | None = None,
    after: dict | None = None,
    result: str = "succeeded",
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        sensitivity=sensitivity,
        before=redacted_audit_payload(before),
        after=redacted_audit_payload(after),
        result=result,
        ip_address=ip_address,
    )
    session.add(entry)
    return entry


def redacted_audit_payload(value: dict | None) -> dict | None:
    if value is None:
        return None
    redacted = _redact_sensitive_values(value)
    return redacted if isinstance(redacted, dict) else _redaction_marker(redacted)


def _redact_sensitive_values(value: Any, *, key: str | None = None) -> Any:
    if isinstance(value, dict) and value.get("redacted") is True:
        return value
    if key and (key in _PRIVATE_AUDIT_KEYS or _is_sensitive_key(key)):
        if isinstance(value, str) and _url_contains_secret(value):
            return _redacted_url_metadata(value)
        return _redaction_marker(value)
    if isinstance(value, dict):
        return {
            str(item_key): _redact_sensitive_values(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [_redact_sensitive_values(item) for item in value]
    if isinstance(value, str):
        return _redacted_string(value)
    return value


def _redacted_string(value: str) -> Any:
    if _PEM_BLOCK_RE.search(value):
        return _redaction_marker(value)
    if _url_contains_secret(value):
        return _redacted_url_metadata(value)
    return value


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(fragment in normalized for fragment in _SENSITIVE_KEY_FRAGMENTS)


def _url_contains_secret(value: str) -> bool:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https", "ftp", "sftp"}:
        return False
    if parsed.username or parsed.password:
        return True
    return any(_is_sensitive_key(query_key) for query_key, _query_value in parse_qsl(parsed.query, keep_blank_values=True))


def _redaction_marker(value: Any) -> dict[str, Any]:
    payload = json.dumps(value, default=str, separators=(",", ":"), sort_keys=True)
    return {
        "redacted": True,
        "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
    }


def _redacted_url_metadata(value: str) -> dict[str, Any]:
    parsed = urlparse(value)
    metadata: dict[str, Any] = {
        "redacted": True,
        "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(),
    }
    if parsed.scheme:
        metadata["scheme"] = parsed.scheme
    if parsed.hostname:
        metadata["hostname"] = parsed.hostname
    if parsed.port:
        metadata["port"] = parsed.port
    return metadata

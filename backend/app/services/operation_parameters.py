import hashlib
import json
from typing import Any
from urllib.parse import urlparse

from app.core.crypto import decrypt_secret, encrypt_secret

_SENSITIVE_KEY_FRAGMENTS = (
    "authorization",
    "bearer",
    "credential",
    "image",
    "password",
    "secret",
    "token",
)
_EXECUTION_PARAMETERS_KEY = "execution_parameters_encrypted"


def redacted_operation_parameters(operation: str, parameters: dict[str, Any] | None) -> dict[str, Any]:
    redacted = _redact_sensitive_values(parameters or {})
    if operation == "virtual_media_attach":
        image = (parameters or {}).get("image")
        if isinstance(image, str) and image:
            redacted["image"] = _redacted_url_metadata(image)
    return redacted


def persisted_operation_parameters(
    *,
    operation: str,
    parameters: dict[str, Any] | None,
    execution_enabled: bool,
) -> dict[str, Any]:
    persisted = redacted_operation_parameters(operation, parameters)
    if execution_enabled:
        persisted[_EXECUTION_PARAMETERS_KEY] = encrypt_operation_parameters(parameters or {})
    return persisted


def public_job_parameters(parameters: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(parameters, dict):
        return {}
    return _redact_sensitive_values(_drop_private_parameters(parameters))


def execution_operation_parameters(job_parameters: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(job_parameters, dict):
        return {}
    parameter_container = job_parameters.get("parameters")
    if not isinstance(parameter_container, dict):
        parameter_container = job_parameters
    encrypted = parameter_container.get(_EXECUTION_PARAMETERS_KEY)
    if isinstance(encrypted, str) and encrypted:
        try:
            decrypted = json.loads(decrypt_secret(encrypted))
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("operation execution parameters cannot be decrypted") from exc
        if not isinstance(decrypted, dict):
            raise RuntimeError("operation execution parameters are invalid")
        return decrypted
    return parameter_container


def encrypt_operation_parameters(parameters: dict[str, Any]) -> str:
    payload = json.dumps(parameters, separators=(",", ":"), sort_keys=True)
    return encrypt_secret(payload)


def _redact_sensitive_values(value: Any, *, key: str | None = None) -> Any:
    if isinstance(value, dict) and value.get("redacted") is True:
        return value
    if key and _is_sensitive_key(key):
        return _redaction_marker(value)
    if isinstance(value, dict):
        return {
            str(item_key): _redact_sensitive_values(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [_redact_sensitive_values(item) for item in value]
    return value


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(fragment in normalized for fragment in _SENSITIVE_KEY_FRAGMENTS)


def _drop_private_parameters(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(item_key): _drop_private_parameters(item_value)
            for item_key, item_value in value.items()
            if item_key not in {_EXECUTION_PARAMETERS_KEY, "execution_parameters"}
        }
    if isinstance(value, list):
        return [_drop_private_parameters(item) for item in value]
    return value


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

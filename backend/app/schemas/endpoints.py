import uuid
import re
from datetime import datetime
from typing import Literal
from urllib.parse import parse_qsl, urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.domain import EndpointStatus
from app.schemas.common import OrmModel

_SENSITIVE_LABEL_KEY_FRAGMENTS = (
    "authorization",
    "bearer",
    "credential",
    "password",
    "pem",
    "private_key",
    "secret",
    "token",
)
_PEM_BLOCK_RE = re.compile(r"-----BEGIN [A-Z0-9 ]+-----")


def validate_public_labels(labels: dict) -> dict:
    _validate_public_label_value(labels)
    return labels


def _validate_public_label_value(value: object, *, key: str | None = None) -> None:
    if key and _is_sensitive_label_key(key):
        raise ValueError("labels cannot contain secret-like keys")
    if isinstance(value, dict):
        for item_key, item_value in value.items():
            _validate_public_label_value(item_value, key=str(item_key))
        return
    if isinstance(value, list):
        for item in value:
            _validate_public_label_value(item)
        return
    if isinstance(value, str):
        if _PEM_BLOCK_RE.search(value) or _url_contains_secret(value):
            raise ValueError("labels cannot contain secret-like values")


def _is_sensitive_label_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(fragment in normalized for fragment in _SENSITIVE_LABEL_KEY_FRAGMENTS)


def _url_contains_secret(value: str) -> bool:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https", "ftp", "sftp"}:
        return False
    if parsed.username or parsed.password:
        return True
    return any(_is_sensitive_label_key(query_key) for query_key, _query_value in parse_qsl(parsed.query, keep_blank_values=True))


class EndpointCreate(BaseModel):
    hostname: str = Field(min_length=1, max_length=255)
    address: str = Field(min_length=1, max_length=255)
    scheme: Literal["http", "https"] = "https"
    port: int = Field(default=443, ge=1, le=65535)
    verify_tls: bool = True
    group_ids: list[uuid.UUID] = Field(default_factory=list)
    labels: dict = Field(default_factory=dict)

    @field_validator("labels")
    @classmethod
    def reject_sensitive_labels(cls, labels: dict) -> dict:
        return validate_public_labels(labels)


class EndpointUpdate(BaseModel):
    hostname: str | None = None
    address: str | None = None
    scheme: Literal["http", "https"] | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    verify_tls: bool | None = None
    group_ids: list[uuid.UUID] | None = None
    labels: dict | None = None

    @field_validator("labels")
    @classmethod
    def reject_sensitive_labels(cls, labels: dict | None) -> dict | None:
        return validate_public_labels(labels) if labels is not None else None


class EndpointRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    hostname: str
    address: str
    scheme: str
    port: int
    redfish_uuid: str | None
    serial_number: str | None
    vendor: str | None
    model: str | None
    status: EndpointStatus
    verify_tls: bool
    capabilities: dict
    inventory: dict
    labels: dict
    created_at: datetime
    updated_at: datetime


class EndpointPage(BaseModel):
    items: list[EndpointRead]
    next_cursor: str | None = None
    page_size: int


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    source: str = "manual"
    labels: dict = Field(default_factory=dict)

    @field_validator("labels")
    @classmethod
    def reject_sensitive_labels(cls, labels: dict) -> dict:
        return validate_public_labels(labels)


class GroupRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str | None
    source: str
    labels: dict
    created_at: datetime
    updated_at: datetime


class CredentialCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    username: str
    password: str
    group_id: uuid.UUID | None = None
    endpoint_id: uuid.UUID | None = None
    priority: int = 100

    @model_validator(mode="after")
    def require_single_scope(self) -> "CredentialCreate":
        if self.group_id and self.endpoint_id:
            raise ValueError("credential scope must be tenant, group, or endpoint, not both group and endpoint")
        return self


class CredentialRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    group_id: uuid.UUID | None
    endpoint_id: uuid.UUID | None
    priority: int
    enabled: bool
    created_at: datetime
    updated_at: datetime


class CredentialPreviewRead(BaseModel):
    endpoint_id: uuid.UUID
    resolved: bool
    credential_id: uuid.UUID | None = None
    credential_name: str | None = None
    scope: Literal["endpoint", "group", "tenant"] | None = None
    group_id: uuid.UUID | None = None
    priority: int | None = None
    can_decrypt: bool | None = None
    username_configured: bool = False
    password_configured: bool = False


class TrustBundleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    group_id: uuid.UUID | None = None
    pem_bundle: str = Field(default="", max_length=100_000)
    allow_insecure: bool = False


class TrustBundleRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    group_id: uuid.UUID | None
    name: str
    allow_insecure: bool
    pem_configured: bool
    created_at: datetime
    updated_at: datetime

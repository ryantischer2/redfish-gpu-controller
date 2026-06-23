import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.domain import EndpointStatus
from app.schemas.common import OrmModel


class EndpointCreate(BaseModel):
    hostname: str = Field(min_length=1, max_length=255)
    address: str = Field(min_length=1, max_length=255)
    scheme: Literal["http", "https"] = "https"
    port: int = Field(default=443, ge=1, le=65535)
    verify_tls: bool = True
    group_ids: list[uuid.UUID] = Field(default_factory=list)
    labels: dict = Field(default_factory=dict)


class EndpointUpdate(BaseModel):
    hostname: str | None = None
    address: str | None = None
    scheme: Literal["http", "https"] | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    verify_tls: bool | None = None
    group_ids: list[uuid.UUID] | None = None
    labels: dict | None = None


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

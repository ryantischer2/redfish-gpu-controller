import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.domain import EndpointStatus
from app.schemas.common import OrmModel


class EndpointCreate(BaseModel):
    hostname: str = Field(min_length=1, max_length=255)
    address: str = Field(min_length=1, max_length=255)
    scheme: str = "https"
    port: int = Field(default=443, ge=1, le=65535)
    verify_tls: bool = True
    group_ids: list[uuid.UUID] = []
    labels: dict = {}


class EndpointUpdate(BaseModel):
    hostname: str | None = None
    address: str | None = None
    scheme: str | None = None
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


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    source: str = "manual"
    labels: dict = {}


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


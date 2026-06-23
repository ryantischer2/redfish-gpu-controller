import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.domain import TenantStatus
from app.schemas.common import OrmModel


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str = Field(pattern=r"^[a-z0-9-]+$", min_length=2, max_length=80)


class TenantRead(OrmModel):
    id: uuid.UUID
    name: str
    slug: str
    status: TenantStatus
    retention_policy: dict
    created_at: datetime
    updated_at: datetime


class TenantMembershipCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=255)
    roles: list[str] = Field(default_factory=lambda: ["viewer"])
    permissions: list[str] = Field(default_factory=list)
    endpoint_group_ids: list[uuid.UUID] | None = None
    is_active: bool = True


class TenantMembershipRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    roles: list[str]
    permissions: list[str]
    endpoint_group_ids: list[uuid.UUID]
    created_at: datetime
    updated_at: datetime


class AuditLogRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    sensitivity: str
    before: dict | None
    after: dict | None
    result: str
    ip_address: str | None
    created_at: datetime

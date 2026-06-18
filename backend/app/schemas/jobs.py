import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.domain import JobStatus
from app.schemas.common import OrmModel

MAX_OPERATION_ENDPOINTS = 100


class DiscoveryJobCreate(BaseModel):
    cidrs: list[str] = Field(min_length=1)
    schemes: list[str] = ["https", "http"]
    ports: list[int] = [443, 80]
    concurrency: int = Field(default=128, ge=1, le=2048)
    timeout_seconds: float = Field(default=3.0, ge=0.2, le=30.0)
    allow_insecure_tls: bool = False
    assign_group_ids: list[uuid.UUID] = []


class OperationJobCreate(BaseModel):
    operation: Literal[
        "power_on",
        "power_off",
        "power_cycle",
        "reset",
        "boot_override",
        "bios_settings",
        "virtual_media_attach",
        "virtual_media_detach",
    ]
    endpoint_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_OPERATION_ENDPOINTS)
    parameters: dict = {}
    confirmation_token: str | None = None


class OperationJobPreview(BaseModel):
    operation: str
    endpoint_ids: list[uuid.UUID]
    advisory_only: bool = True
    execution_enabled: bool = False
    confirmation_token: str
    expires_at: datetime
    required_permissions: list[str]
    required_capabilities: list[str]
    policy: dict


class JobRead(OrmModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    created_by_user_id: uuid.UUID | None
    job_type: str
    status: JobStatus
    progress: int
    parameters: dict
    result: dict
    error: str | None
    created_at: datetime
    updated_at: datetime


class CsvImportPreview(BaseModel):
    filename: str
    rows_seen: int
    columns: list[str]
    required_columns_present: bool


class CsvImportResult(BaseModel):
    filename: str
    rows_seen: int
    created: int
    updated: int
    skipped: int
    errors: list[str] = []

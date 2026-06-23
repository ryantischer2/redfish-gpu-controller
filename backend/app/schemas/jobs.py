import ipaddress
import re
import uuid
from datetime import datetime
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.domain import JobStatus
from app.schemas.common import OrmModel
from app.services.operation_parameters import public_job_parameters

MAX_OPERATION_ENDPOINTS = 100
DNS_NAME_PATTERN = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(?:\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\.?$"
)


class DiscoveryJobCreate(BaseModel):
    cidrs: list[str] = Field(default_factory=list, max_length=128)
    addresses: list[str] = Field(default_factory=list, max_length=1024)
    schemes: list[str] = Field(default_factory=lambda: ["https", "http"], max_length=4)
    ports: list[int] = Field(default_factory=lambda: [443, 80], max_length=16)
    concurrency: int = Field(default=128, ge=1, le=2048)
    timeout_seconds: float = Field(default=3.0, ge=0.2, le=30.0)
    allow_insecure_tls: bool = False
    assign_group_ids: list[uuid.UUID] = Field(default_factory=list)

    @field_validator("cidrs")
    @classmethod
    def normalize_cidrs(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            item = value.strip()
            if not item:
                continue
            try:
                network = ipaddress.ip_network(item, strict=False)
            except ValueError as exc:
                raise ValueError(f"invalid CIDR: {value}") from exc
            normalized.append(str(network))
        return list(dict.fromkeys(normalized))

    @field_validator("addresses")
    @classmethod
    def normalize_addresses(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            item = value.strip()
            if not item:
                continue
            parsed = urlparse(item)
            if parsed.scheme or parsed.path not in ("", item) or parsed.params or parsed.query or parsed.fragment:
                raise ValueError(f"address must be a host or IP literal without scheme, path, or query: {value}")
            if ":" in item and not _is_ip_literal(item):
                raise ValueError(f"address must not include a port: {value}")
            if not _is_ip_literal(item) and not DNS_NAME_PATTERN.fullmatch(item):
                raise ValueError(f"invalid address: {value}")
            normalized.append(_canonical_address(item))
        return list(dict.fromkeys(normalized))

    @field_validator("schemes")
    @classmethod
    def normalize_schemes(cls, values: list[str]) -> list[str]:
        normalized = [value.lower().strip() for value in values if value.strip()]
        if any(value not in {"https", "http"} for value in normalized):
            raise ValueError("schemes must be http or https")
        return list(dict.fromkeys(normalized))

    @field_validator("ports")
    @classmethod
    def validate_ports(cls, values: list[int]) -> list[int]:
        if any(port < 1 or port > 65535 for port in values):
            raise ValueError("ports must be between 1 and 65535")
        return list(dict.fromkeys(values))

    @model_validator(mode="after")
    def require_scan_targets(self) -> "DiscoveryJobCreate":
        if not self.cidrs and not self.addresses:
            raise ValueError("at least one CIDR or address is required")
        if not self.schemes:
            raise ValueError("at least one scheme is required")
        if not self.ports:
            raise ValueError("at least one port is required")
        return self


def _is_ip_literal(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _canonical_address(value: str) -> str:
    try:
        return ipaddress.ip_address(value).compressed
    except ValueError:
        return value.rstrip(".").lower()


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

    @field_validator("parameters", mode="before")
    @classmethod
    def redact_private_parameters(cls, value):
        return public_job_parameters(value if isinstance(value, dict) else {})


class CsvImportPreview(BaseModel):
    filename: str
    rows_seen: int
    columns: list[str]
    required_columns_present: bool
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = []
    preview_token: str | None = None
    expires_at: datetime | None = None


class CsvImportResult(BaseModel):
    filename: str
    rows_seen: int
    created: int
    updated: int
    skipped: int
    errors: list[str] = []

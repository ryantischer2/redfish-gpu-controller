import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=512)
    tenant_id: uuid.UUID | None = None
    tenant_slug: str | None = Field(default=None, min_length=2, max_length=80)

    @model_validator(mode="after")
    def require_tenant_selector(self) -> "LoginRequest":
        if (self.tenant_id is None) == (not self.tenant_slug):
            raise ValueError("exactly one of tenant_id or tenant_slug is required")
        return self


class AccessTokenRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    roles: list[str]
    permissions: list[str]


class UserPasswordSet(BaseModel):
    password: str = Field(min_length=12, max_length=512)

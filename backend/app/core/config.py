from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Redfish Controller"
    environment: str = "development"
    database_url: str = Field(
        "postgresql+asyncpg://redfish:redfish@localhost:5432/redfish",
        validation_alias="DATABASE_URL",
    )
    redis_url: str = Field("redis://localhost:6379/0", validation_alias="REDIS_URL")
    jwt_secret: str = Field("change-me-in-production", validation_alias="JWT_SECRET")
    jwt_issuer: str = Field("redfish-controller", validation_alias="JWT_ISSUER")
    jwt_audience: str = Field("redfish-controller-api", validation_alias="JWT_AUDIENCE")
    credential_master_key: str = Field(
        "dev-only-unsafe-master-key-change-me",
        validation_alias="CREDENTIAL_MASTER_KEY",
    )
    firmware_storage_path: str = Field(
        "/var/lib/redfish-controller/firmware",
        validation_alias="FIRMWARE_STORAGE_PATH",
    )
    default_scan_concurrency: int = 128
    default_scan_timeout_seconds: float = 3.0
    agent_enabled: bool = Field(True, validation_alias="AGENT_ENABLED")
    explorer_enabled: bool = Field(True, validation_alias="EXPLORER_ENABLED")
    firmware_execution_enabled: bool = Field(False, validation_alias="FIRMWARE_EXECUTION_ENABLED")
    redfish_operation_execution_enabled: bool = Field(
        False,
        validation_alias="REDFISH_OPERATION_EXECUTION_ENABLED",
    )
    redfish_operation_concurrency: int = Field(8, validation_alias="REDFISH_OPERATION_CONCURRENCY")
    job_dispatch_enabled: bool = Field(True, validation_alias="JOB_DISPATCH_ENABLED")
    dashboard_builder_enabled: bool = Field(True, validation_alias="DASHBOARD_BUILDER_ENABLED")
    dev_header_auth_enabled: bool = Field(False, validation_alias="DEV_HEADER_AUTH_ENABLED")
    test_fixtures_enabled: bool = Field(False, validation_alias="TEST_FIXTURES_ENABLED")
    event_ingest_secret: str | None = Field(None, validation_alias="EVENT_INGEST_SECRET")
    platform_admin_token: str | None = Field(None, validation_alias="PLATFORM_ADMIN_TOKEN")
    access_token_ttl_minutes: int = Field(480, validation_alias="ACCESS_TOKEN_TTL_MINUTES")
    cors_allowed_origins: str = Field(
        "http://localhost:3000,http://127.0.0.1:3000",
        validation_alias="CORS_ALLOWED_ORIGINS",
    )
    explorer_max_depth: int = Field(8, validation_alias="EXPLORER_MAX_DEPTH")
    explorer_max_resources: int = Field(2000, validation_alias="EXPLORER_MAX_RESOURCES")
    timescale_metric_retention_days: int = Field(90, validation_alias="TIMESCALE_METRIC_RETENTION_DAYS")
    timescale_event_retention_days: int = Field(180, validation_alias="TIMESCALE_EVENT_RETENTION_DAYS")
    timescale_compress_after_days: int = Field(7, validation_alias="TIMESCALE_COMPRESS_AFTER_DAYS")
    timescale_chunk_interval_days: int = Field(1, validation_alias="TIMESCALE_CHUNK_INTERVAL_DAYS")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

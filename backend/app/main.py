from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from sqlalchemy import text

from app.api.router import api_router
from app.core.config import Settings
from app.core.config import get_settings
from app.db.session import engine


class DatabaseSchemaNotReady(RuntimeError):
    pass


async def check_broker_ready(settings: Settings) -> None:
    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        await client.ping()
    finally:
        await client.aclose()


@lru_cache(maxsize=1)
def expected_alembic_heads() -> frozenset[str]:
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    return frozenset(ScriptDirectory.from_config(config).get_heads())


def validate_alembic_heads(current_heads: set[str], expected_heads: frozenset[str] | None = None) -> None:
    expected = expected_heads or expected_alembic_heads()
    if current_heads != set(expected):
        raise DatabaseSchemaNotReady(
            f"database schema revision {sorted(current_heads)} does not match expected {sorted(expected)}"
        )


def create_app() -> FastAPI:
    settings = get_settings()
    if settings.environment == "production":
        weak_values = {
            "change-me",
            "change-me-in-production",
            "change-me-with-32-plus-random-chars",
            "dev-only-unsafe-master-key-change-me",
            "redfish",
        }
        if settings.jwt_secret in weak_values or settings.credential_master_key in weak_values:
            raise RuntimeError("production requires strong JWT_SECRET and CREDENTIAL_MASTER_KEY values")
        if not settings.platform_admin_token:
            raise RuntimeError("production requires PLATFORM_ADMIN_TOKEN")
    if settings.redfish_operation_execution_enabled and settings.dev_header_auth_enabled:
        raise RuntimeError("Redfish operation execution requires DEV_HEADER_AUTH_ENABLED=false")
    app = FastAPI(title=settings.app_name, version="0.1.0")
    origins = [origin.strip() for origin in settings.cors_allowed_origins.split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, str]:
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
                result = await connection.execute(text("SELECT version_num FROM alembic_version"))
                validate_alembic_heads(set(result.scalars().all()))
        except Exception as exc:
            raise HTTPException(status_code=503, detail="database is not ready") from exc
        if settings.job_dispatch_enabled:
            try:
                await check_broker_ready(settings)
            except Exception as exc:
                raise HTTPException(status_code=503, detail="broker is not ready") from exc
        return {"status": "ready"}

    app.include_router(api_router)
    return app


app = create_app()

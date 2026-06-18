from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    if settings.environment == "production":
        weak_values = {"change-me", "change-me-in-production", "dev-only-unsafe-master-key-change-me"}
        if settings.jwt_secret in weak_values or settings.credential_master_key in weak_values:
            raise RuntimeError("production requires strong JWT_SECRET and CREDENTIAL_MASTER_KEY values")
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(api_router)
    return app


app = create_app()

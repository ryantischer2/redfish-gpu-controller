from fastapi import APIRouter

from app.api.routes import agent, auth, capabilities, endpoints, events, jobs, tenants

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(tenants.router, tags=["tenants"])
api_router.include_router(endpoints.router, tags=["endpoints"])
api_router.include_router(jobs.router, tags=["jobs"])
api_router.include_router(events.router, tags=["events"])
api_router.include_router(agent.router, tags=["agent"])
api_router.include_router(capabilities.router, tags=["capabilities"])

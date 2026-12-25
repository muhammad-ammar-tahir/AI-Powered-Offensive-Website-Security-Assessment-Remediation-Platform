from fastapi import APIRouter

from app.api.v1.routers import (
    admin_router,
    audit_logs_router,
    auth_router,
    projects_router,
    scans_router,
    ws_router,
)
from app.api.v1.routers.ai import router as ai_router
from app.core.config import get_settings

api_v1_router = APIRouter()


@api_v1_router.get("/capabilities")
def capabilities() -> dict[str, bool]:
    settings = get_settings()
    return {
        "local_only": settings.local_only,
        "network_testing": False,
        "scan_jobs": not settings.local_only,
        "external_ai": not settings.local_only,
    }


api_v1_router.include_router(auth_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(audit_logs_router)
api_v1_router.include_router(scans_router)
api_v1_router.include_router(ws_router)
api_v1_router.include_router(ai_router)

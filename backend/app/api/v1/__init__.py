from fastapi import APIRouter

from app.api.v1.routers import (
    admin_router,
    audit_logs_router,
    auth_router,
    projects_router,
    scans_router,
    ws_router,
)

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(audit_logs_router)
api_v1_router.include_router(scans_router)
api_v1_router.include_router(ws_router)

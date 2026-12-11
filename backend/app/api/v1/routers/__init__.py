from app.api.v1.routers.admin import router as admin_router
from app.api.v1.routers.audit_logs import router as audit_logs_router
from app.api.v1.routers.auth import router as auth_router
from app.api.v1.routers.projects import router as projects_router
from app.api.v1.routers.scans import router as scans_router
from app.api.v1.routers.ws import router as ws_router

__all__ = [
    "admin_router",
    "audit_logs_router",
    "auth_router",
    "projects_router",
    "scans_router",
    "ws_router",
]

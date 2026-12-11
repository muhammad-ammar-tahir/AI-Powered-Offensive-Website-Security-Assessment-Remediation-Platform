from fastapi import APIRouter, Depends

from app.api.dependencies import require_role
from app.models.enums import UserRole

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_role(UserRole.HEAD))],
)


@router.get("/status")
async def admin_status() -> dict[str, str]:
    """Head-only administrative status endpoint."""
    return {"status": "ok", "scope": "admin"}


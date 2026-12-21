import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from app.api.router import api_router
from app.core.config import get_settings
from app.core.csrf import CSRFMiddleware
from app.core.logging import configure_logging
from app.core.rate_limit import limiter
from app.db.session import async_engine
from app.services.scan_reconciliation import reconcile_stale_scans

settings = get_settings()
# Only the API signs CSRF tokens. Sidecars do not need the signing key.
if not settings.APP_SECRET_KEY.strip():
    raise ValueError("APP_SECRET_KEY is required for the API")
configure_logging(settings.APP_ENV)
READINESS_TIMEOUT_SECONDS = 2.0
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        reconciled = await reconcile_stale_scans()
        if reconciled:
            logger.info("Reconciled %d stale scan(s) on startup", len(reconciled))
    except Exception:
        logger.warning("Startup scan reconciliation skipped or failed")
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

app.add_middleware(CSRFMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI validation errors include rejected inputs, sometimes the entire login body.
    if request.url.path.rstrip("/") == "/api/v1/auth/login":
        return JSONResponse(status_code=422, content={"detail": "Invalid sign-in details"})
    return await request_validation_exception_handler(request, exc)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Return service health status, version, and environment."""
    return {
        "status": "ok",
        "version": settings.APP_VERSION,
        "env": settings.APP_ENV,
    }


@app.get("/ready", tags=["health"], responses={503: {"description": "Dependency unavailable"}})
async def readiness_check(response: Response) -> dict[str, str]:
    """Check both API dependencies within one shared deadline."""
    response.headers["Cache-Control"] = "no-store"
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with async_engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            async with Redis.from_url(settings.REDIS_URL) as redis:
                if not await redis.ping():
                    raise ConnectionError
    except Exception:
        # Driver exceptions may include credentials or network topology.
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded"}
    return {"status": "ready"}


app.include_router(api_router, prefix="/api")

import asyncio
import logging
import os
import secrets
import sys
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
from starlette.middleware.base import RequestResponseEndpoint

from app.api.router import api_router
from app.core.config import get_settings
from app.core.csrf import CSRFMiddleware
from app.core.logging import configure_logging, evidence_path
from app.core.rate_limit import LoginBodyLimit, limiter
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
    if not settings.local_only:
        try:
            reconciled = await reconcile_stale_scans(defer_cleanup=True)
            if reconciled:
                logger.info("Reconciled %d stale scan(s) on startup", len(reconciled))
        except Exception:
            logger.warning("Startup scan reconciliation skipped or failed")
    if not settings.LOCAL_REPORT_WORKER:
        yield
        return
    # One local release API process owns one report-only Celery consumer.
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="aegis-reports-") as work:
        worker = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.workers.celery_app:celery_app",
            "worker",
            "-Q",
            "reports",
            "--concurrency=1",
            "--without-gossip",
            "--without-mingle",
            "--beat",
            "--schedule",
            f"{work}/schedule",
            env={
                **{k: os.environ[k] for k in ("PATH", "LANG", "HOME") if k in os.environ},
                "APP_ENV": settings.APP_ENV,
                "AEGIS_REPORTS_ONLY": "1",
                "DATABASE_URL": settings.DATABASE_URL,
                "REDIS_URL": settings.REDIS_URL,
                "CELERY_BROKER_URL": str(settings.CELERY_BROKER_URL),
                "CELERY_RESULT_BACKEND": str(settings.CELERY_RESULT_BACKEND),
                "SERVICE_AUTH_SECRET": secrets.token_hex(32),
            },
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            yield
        finally:
            if worker.returncode is None:
                worker.terminate()
                try:
                    await asyncio.wait_for(worker.wait(), timeout=10)
                except TimeoutError:
                    worker.kill()
                    await worker.wait()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    openapi_url=None if settings.local_only else "/openapi.json",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

app.add_middleware(LoginBodyLimit)
app.add_middleware(CSRFMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def evidence_response(request: Request, call_next: RequestResponseEndpoint) -> Response:
    auth = request.url.path.startswith("/api/v1/auth/")
    if not auth and not evidence_path(request.url.path):
        return await call_next(request)
    try:
        response = await call_next(request)
    except Exception:
        message = "Authentication unavailable" if auth else "Evidence operation failed"
        logger.error(message)
        response = JSONResponse(status_code=503 if auth else 500, content={"detail": message})
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI validation errors include rejected inputs, sometimes the entire login body.
    if evidence_path(request.url.path):
        return JSONResponse(status_code=422, content={"detail": "Invalid evidence request"})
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

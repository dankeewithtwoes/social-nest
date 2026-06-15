"""FastAPI entry point for Social Nest."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import api_router
from app.api.auth import COOKIE_NAME, get_user_by_session_token
from app.api.n8n import internal_router as n8n_internal_router
from app.config import settings
from app.exceptions import SocialNestError
from app.models.errors import ErrorCode
from app.services.error_service import (
    build_error_body,
    error_code_for_status,
    normalize_error_code,
    record_error_event,
    status_code_for_error_code,
)
from app.services.http_client import close_http_client
from app.services.scheduler_service import scheduler_loop, stop_scheduler
from app.services.usage_service import record_usage_event, should_track_path

APP_VERSION = "2.0.0"
FRONTEND_DIR = settings.base_dir / "frontend"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Start and stop background workers with the ASGI application."""
    logger.info("Starting Social Nest API v%s", APP_VERSION)
    # Ensure data directory exists at startup (instead of import time).
    from app.config import DATA_DIR

    DATA_DIR.mkdir(exist_ok=True, parents=True)

    scheduler_task = asyncio.create_task(scheduler_loop())

    try:
        yield
    finally:
        logger.info("Stopping Social Nest API")
        stop_scheduler()
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task
        await close_http_client()


app = FastAPI(
    title="Social Nest API",
    description="API for planning, publishing, and analyzing social media content.",
    version=APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def usage_tracking_middleware(request: Request, call_next: Any) -> Any:
    """Track authenticated API usage for the project-owner admin panel."""
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.request_id = request_id
    started_at = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    if should_track_path(request.url.path):
        user = await get_user_by_session_token(request.cookies.get(COOKIE_NAME))
        if user:
            try:
                await record_usage_event(
                    user_id=user.id,
                    method=request.method,
                    path=request.url.path,
                    status_code=response.status_code,
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    team_id=request.query_params.get("team_id"),
                    project_id=request.query_params.get("project_id"),
                )
            except Exception as exc:
                logger.warning("Could not record usage event: %s", exc)
    return response

app.include_router(api_router)
app.include_router(n8n_internal_router)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="frontend")
else:
    logger.warning("Frontend directory not found: %s", FRONTEND_DIR)


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "")) or uuid.uuid4().hex


async def _request_user_id(request: Request) -> str | None:
    with suppress(Exception):
        user = await get_user_by_session_token(request.cookies.get(COOKIE_NAME))
        return user.id if user else None
    return None


def _structured_error_response(
    *,
    request: Request,
    status_code: int,
    code: ErrorCode,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    body = build_error_body(
        code=code,
        message=message,
        details=details,
        request_id=_request_id(request),
    ).model_dump(mode="json")
    content = {**body, "detail": body}
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(content),
        headers={"x-request-id": body["request_id"]},
    )


async def _record_error(
    request: Request,
    *,
    status_code: int,
    code: ErrorCode,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    await record_error_event(
        code=code,
        message=message,
        request_id=_request_id(request),
        method=request.method,
        path=request.url.path,
        status_code=status_code,
        details=details,
        user_id=await _request_user_id(request),
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Return structured responses for explicit HTTP errors."""
    code = error_code_for_status(exc.status_code)
    message = str(exc.detail)
    details: dict[str, Any] = {}
    if isinstance(exc.detail, dict):
        detail = dict(exc.detail)
        code = normalize_error_code(str(detail.get("code") or ""), status_code=exc.status_code)
        message = str(detail.get("message") or detail.get("detail") or "Request failed")
        details = {
            key: value
            for key, value in detail.items()
            if key not in {"code", "message", "detail"}
        }
    logger.info(
        "HTTP error %s %s status=%s code=%s request_id=%s",
        request.method,
        request.url.path,
        exc.status_code,
        code,
        _request_id(request),
    )
    await _record_error(
        request,
        status_code=exc.status_code,
        code=code,
        message=message,
        details=details,
    )
    return _structured_error_response(
        request=request,
        status_code=exc.status_code,
        code=code,
        message=message,
        details=details,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Return structured responses for FastAPI validation errors."""
    details = {"errors": jsonable_encoder(exc.errors())}
    logger.info(
        "Validation error %s %s request_id=%s",
        request.method,
        request.url.path,
        _request_id(request),
    )
    await _record_error(
        request,
        status_code=422,
        code="validation_error",
        message="Request validation failed",
        details=details,
    )
    return _structured_error_response(
        request=request,
        status_code=422,
        code="validation_error",
        message="Request validation failed",
        details=details,
    )


@app.exception_handler(SocialNestError)
async def social_nest_exception_handler(
    request: Request,
    exc: SocialNestError,
) -> JSONResponse:
    """Return structured responses for domain errors."""
    code = normalize_error_code(exc.code, status_code=500)
    status_code = status_code_for_error_code(code)
    logger.info(
        "Application error %s %s status=%s code=%s request_id=%s",
        request.method,
        request.url.path,
        status_code,
        code,
        _request_id(request),
    )
    await _record_error(
        request,
        status_code=status_code,
        code=code,
        message=exc.message,
        details=exc.details,
    )
    return _structured_error_response(
        request=request,
        status_code=status_code,
        code=code,
        message=exc.message,
        details=exc.details,
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return structured JSON for unexpected errors without leaking internals."""
    logger.exception(
        "Unhandled %s %s request_id=%s",
        request.method,
        request.url.path,
        _request_id(request),
    )
    message = "Internal server error"
    details: dict[str, Any] = {}
    if settings.debug:
        message = f"{type(exc).__name__}: {exc!s}"
        details = {"type": type(exc).__name__}
    await _record_error(
        request,
        status_code=500,
        code="server_error",
        message=message,
        details=details,
    )
    return _structured_error_response(
        request=request,
        status_code=500,
        code="server_error",
        message=message,
        details=details,
    )


def _frontend_file(filename: str) -> Path:
    return FRONTEND_DIR / filename


@app.get("/", include_in_schema=False)
@app.get("/workspace", include_in_schema=False)
@app.get("/app", include_in_schema=False)
async def serve_app() -> FileResponse:
    return FileResponse(_frontend_file("app.html"))


@app.get("/landing", include_in_schema=False)
async def serve_landing() -> FileResponse:
    return FileResponse(_frontend_file("index.html"))


@app.get("/vk-token-callback", include_in_schema=False)
@app.get("/vk-callback.html", include_in_schema=False)
async def vk_callback() -> FileResponse:
    return FileResponse(_frontend_file("vk-callback.html"))


@app.get("/canva-callback", include_in_schema=False)
async def canva_callback() -> FileResponse:
    return FileResponse(_frontend_file("canva-callback.html"))


@app.get("/fb-callback", include_in_schema=False)
async def facebook_callback() -> FileResponse:
    return FileResponse(_frontend_file("fb-callback.html"))


@app.get("/x-callback", include_in_schema=False)
async def twitter_callback() -> FileResponse:
    return FileResponse(_frontend_file("x-callback.html"))


@app.get("/li-callback.html", include_in_schema=False)
async def linkedin_callback() -> FileResponse:
    return FileResponse(_frontend_file("li-callback.html"))


@app.get("/yt-callback", include_in_schema=False)
async def youtube_callback() -> FileResponse:
    return FileResponse(_frontend_file("yt-callback.html"))


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "version": APP_VERSION,
        "service": "social-nest",
    }


@app.get("/status", tags=["System"])
async def status() -> dict[str, Any]:
    return {
        "status": "running",
        "debug": settings.debug,
        "scheduler_enabled": True,
    }

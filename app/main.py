"""Social Network Post Manager — MVP API.

FastAPI application for managing social media posts with:
- Multi-platform post creation and scheduling
- Template library with placeholders
- AI-powered content generation (mock)
- Canva design integration (mock)
- Analytics dashboard (mock data)
- Push notifications (in-memory)
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import api_router
from app.services.scheduler_service import scheduler_loop, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start background scheduler on startup, stop on shutdown."""
    task = asyncio.create_task(scheduler_loop())
    logger.info("App started — scheduler running")
    yield
    stop_scheduler()
    task.cancel()
    logger.info("App stopped")


app = FastAPI(
    title="Social Post Manager",
    description="MVP API для управления постами в соцсетях",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

app.mount("/static", StaticFiles(directory="frontend"), name="frontend")


@app.get("/", response_class=FileResponse)
async def root():
    return FileResponse("frontend/index.html")


@app.get("/workspace", response_class=FileResponse)
@app.get("/app", response_class=FileResponse)
async def workspace():
    return FileResponse("frontend/app.html")


@app.get("/vk-token-callback", response_class=FileResponse)
async def vk_token_callback():
    return FileResponse("frontend/vk-callback.html")


@app.get("/vk-callback.html", response_class=FileResponse)
async def vk_callback_html():
    return FileResponse("frontend/vk-callback.html")


@app.get("/canva-callback", response_class=FileResponse)
async def canva_callback():
    return FileResponse("frontend/canva-callback.html")


@app.get("/fb-callback", response_class=FileResponse)
async def fb_callback():
    return FileResponse("frontend/fb-callback.html")


@app.get("/x-callback", response_class=FileResponse)
async def x_callback():
    return FileResponse("frontend/x-callback.html")


@app.get("/li-callback.html", response_class=FileResponse)
async def li_callback():
    return FileResponse("frontend/li-callback.html")


@app.get("/yt-callback", response_class=FileResponse)
async def yt_callback():
    return FileResponse("frontend/yt-callback.html")


@app.get("/health")
async def health():
    return {"status": "ok"}

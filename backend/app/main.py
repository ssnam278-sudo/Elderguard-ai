"""FastAPI application entry point for ELDERGUARD AI."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import router
from .api.video_routes import video_router
from .config import get_settings
from .notifications.telegram import TelegramNotifier
from .storage.database import Database
from .vision.video_pipeline import VideoPipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("elderguard.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    db = Database(settings.database_path)
    notifier = TelegramNotifier(settings)
    pipeline = VideoPipeline(settings=settings, db=db, notifier=notifier)

    app.state.settings = settings
    app.state.db = db
    app.state.notifier = notifier
    app.state.pipeline = pipeline

    loop = asyncio.get_running_loop()
    pipeline.start(loop)
    logger.info("ELDERGUARD AI backend ready on %s:%s", settings.host, settings.port)
    try:
        yield
    finally:
        pipeline.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ELDERGUARD AI",
        description="Real-time AI-powered elderly safety & fall-risk monitoring platform.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(video_router)
    return app


app = create_app()

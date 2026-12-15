"""FINORA API application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import ROUTERS
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.middleware import RequestShapeMiddleware, SecurityHeadersMiddleware

log = logging.getLogger("finora")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    from app.db.migrations import run_migrations
    from app.db.mongo import get_database

    try:
        ran = run_migrations(get_database())
        if ran:
            log.info("Applied migrations %s", ran)
    except Exception:  # pragma: no cover - surfaced by /health instead of crashing start-up
        log.exception("Could not run migrations; is MongoDB reachable?")
    scheduler = None
    if settings.scheduler_enabled and settings.environment != "test":
        from app.services.scheduler import Scheduler

        scheduler = Scheduler(settings.scheduler_interval_seconds)
        scheduler.start()
    yield
    if scheduler:
        await scheduler.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)

    is_prod = settings.environment == "production"
    app = FastAPI(
        title="FINORA API",
        version="0.2.0",
        description="Personal financial intelligence platform. All monetary values are integer minor units.",
        docs_url=None if is_prod else "/api/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/api/openapi.json",
        lifespan=lifespan,
    )

    install_error_handlers(app)
    app.add_middleware(RequestShapeMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", settings.csrf_header_name],
    )

    v1 = APIRouter(prefix=settings.api_prefix)
    for router in ROUTERS:
        v1.include_router(router)
    app.include_router(v1)
    return app


app = create_app()

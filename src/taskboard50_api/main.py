"""FastAPI entry point for taskboard50-api."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import Depends, FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from . import __version__, tasks
from .logging_config import configure_logging
from .metrics import MetricsMiddleware
from .tasks import TaskStore, TaskStoreUnavailableError, close_task_store, get_task_store
from .tracing import configure_tracing, tracing_enabled

configure_logging(level=os.environ.get("LOG_LEVEL", "INFO"))
if tracing_enabled():
    configure_tracing()

log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create the tables on startup; close the pool on shutdown."""
    try:
        store = app.dependency_overrides.get(get_task_store, get_task_store)()
        await run_in_threadpool(store.ensure_schema)
    except TaskStoreUnavailableError as err:
        log.warning("schema_not_ready", error=type(err).__name__)
    try:
        yield
    finally:
        close_task_store()


app = FastAPI(title="taskboard50-api", version=__version__, lifespan=lifespan)
app.add_middleware(MetricsMiddleware)
if tracing_enabled():
    FastAPIInstrumentor.instrument_app(app)
app.include_router(tasks.router)


class HealthResponse(BaseModel):
    status: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe — returns 200 as long as the process is responding."""
    return HealthResponse(status="ok")


@app.get("/ready", response_model=HealthResponse)
def ready(
    store: TaskStore = Depends(get_task_store),  # noqa: B008
) -> HealthResponse | JSONResponse:
    """Readiness probe — 200 when the database answers, else 503."""
    try:
        store.check()
    except TaskStoreUnavailableError as err:
        log.warning("ready_check_failed", error=type(err).__name__)
        return JSONResponse(status_code=503, content={"status": "not ready"})
    return HealthResponse(status="ready")


@app.get("/ping")
def ping() -> dict[str, str]:
    """Simple ping endpoint."""
    return {"pong": "taskboard50-api"}


@app.get("/metrics")
def metrics() -> Response:
    """Prometheus scrape endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

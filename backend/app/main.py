"""
IMS – Incident Management System
FastAPI application entry point.
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import extras, ingest, system, work_items
from app.core.config import get_settings
from app.db.connections import (
    close_mongo,
    close_postgres,
    close_redis,
    init_mongo,
    init_postgres,
    init_redis,
)
from app.workers.persistence_worker import metrics_reporter, persistence_worker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()

app = FastAPI(
    title="Incident Management System (IMS)",
    version="1.0.0",
    description="Mission-critical distributed IMS with async signal ingestion, workflow engine, and AI-assisted RCA.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(ingest.router, prefix="/api/v1")
app.include_router(work_items.router, prefix="/api/v1")
app.include_router(extras.router, prefix="/api/v1")
app.include_router(system.router)

_background_tasks: list[asyncio.Task] = []


@app.on_event("startup")
async def startup() -> None:
    logger.info("IMS starting up…")
    await init_postgres()
    await init_mongo()
    await init_redis()

    # Launch background workers
    _background_tasks.append(asyncio.create_task(persistence_worker()))
    _background_tasks.append(asyncio.create_task(metrics_reporter()))

    logger.info("IMS is ready.")


@app.on_event("shutdown")
async def shutdown() -> None:
    logger.info("IMS shutting down…")
    for task in _background_tasks:
        task.cancel()
    await asyncio.gather(*_background_tasks, return_exceptions=True)
    await close_postgres()
    await close_mongo()
    await close_redis()
    logger.info("IMS shut down cleanly.")


@app.get("/")
async def root():
    return {
        "service": "IMS – Incident Management System",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }

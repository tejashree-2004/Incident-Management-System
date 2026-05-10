"""
Health, Metrics, and WebSocket endpoints.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.signal_queue import get_signal_queue
from app.core.ws_manager import get_ws_manager
from app.db.connections import get_mongo_db, get_redis
from sqlalchemy import text
from app.db.connections import get_pg_session_factory

logger = logging.getLogger(__name__)
router = APIRouter(tags=["system"])


@router.get("/health")
async def health_check() -> dict:
    """
    Detailed health check. Tests connectivity to all data stores.
    """
    checks: dict[str, str] = {}

    # PostgreSQL
    try:
        factory = get_pg_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {e}"

    # MongoDB
    try:
        db = get_mongo_db()
        await db.command("ping")
        checks["mongo"] = "ok"
    except Exception as e:
        checks["mongo"] = f"error: {e}"

    # Redis
    try:
        redis = get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    overall = "healthy" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": overall, "checks": checks}


@router.get("/metrics")
async def get_metrics() -> dict:
    """Expose signal queue throughput metrics."""
    queue = get_signal_queue()
    ws = get_ws_manager()
    stats = queue.get_stats()
    stats["ws_connections"] = ws.connection_count
    return stats


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    manager = get_ws_manager()
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive; server pushes events proactively
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)

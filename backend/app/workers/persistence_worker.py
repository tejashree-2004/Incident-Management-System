"""
Persistence Worker – Background asyncio task.

Drains the in-memory SignalQueue and writes to:
  1. MongoDB  – raw signal payload (data lake)
  2. PostgreSQL – Work Item (if new, with retry)
  3. Redis     – hot-path dashboard cache + timeseries counters

Also broadcasts WebSocket events.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone

from app.core.config import get_settings
from app.core.signal_queue import get_signal_queue
from app.core.ws_manager import get_ws_manager
from app.db.connections import get_mongo_db, get_pg_session_factory, get_redis
from app.models.orm import WorkItem
from app.models.schemas import ComponentType, SignalPayload
from app.services.alert_strategy import get_alert_strategy

logger = logging.getLogger(__name__)
settings = get_settings()

MAX_RETRIES = 3
RETRY_BACKOFF = 0.5  # seconds


async def _persist_signal_to_mongo(signal_id: str, work_item_id: str, signal: dict) -> None:
    db = get_mongo_db()
    doc = {
        "_id": signal_id,
        "work_item_id": work_item_id,
        "ingested_at": datetime.now(timezone.utc),
        **signal,
    }
    await db.signals.insert_one(doc)


async def _create_work_item_postgres(
    work_item_id: str, signal: SignalPayload, signal_id: str
) -> None:
    """Create a WorkItem row with retry logic."""
    strategy = get_alert_strategy(signal.component_type)
    severity = strategy.determine_severity(signal)
    title = strategy.format_title(signal)

    factory = get_pg_session_factory()
    for attempt in range(MAX_RETRIES):
        try:
            async with factory() as session:
                async with session.begin():
                    wi = WorkItem(
                        id=work_item_id,
                        component_id=signal.component_id,
                        component_type=signal.component_type,
                        severity=severity,
                        title=title,
                        signal_count=1,
                    )
                    session.add(wi)
            return
        except Exception as exc:
            if attempt < MAX_RETRIES - 1:
                logger.warning(
                    f"DB write failed (attempt {attempt + 1}/{MAX_RETRIES}): {exc}. Retrying…"
                )
                await asyncio.sleep(RETRY_BACKOFF * (2 ** attempt))
            else:
                logger.error(f"DB write failed after {MAX_RETRIES} attempts: {exc}")
                raise


async def _increment_signal_count_postgres(work_item_id: str) -> None:
    """Increment signal_count on existing WorkItem."""
    from sqlalchemy import update
    from app.models.orm import WorkItem as WIOrmModel

    factory = get_pg_session_factory()
    try:
        async with factory() as session:
            async with session.begin():
                await session.execute(
                    update(WIOrmModel)
                    .where(WIOrmModel.id == work_item_id)
                    .values(signal_count=WIOrmModel.signal_count + 1)
                )
    except Exception as exc:
        logger.warning(f"Could not increment signal count: {exc}")


async def _update_redis_cache(work_item_id: str, signal: SignalPayload, is_new: bool) -> None:
    redis = get_redis()
    strategy = get_alert_strategy(signal.component_type)
    severity = strategy.determine_severity(signal)
    title = strategy.format_title(signal)

    if is_new:
        wi_data = {
            "id": work_item_id,
            "component_id": signal.component_id,
            "component_type": signal.component_type.value,
            "severity": severity.value,
            "title": title,
            "status": "OPEN",
            "signal_count": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await redis.setex(
            f"wi:{work_item_id}",
            3600,
            json.dumps(wi_data),
        )
        # Add to sorted set by severity (P0=0, P1=1, P2=2, P3=3)
        sev_score = int(severity.value[1])
        await redis.zadd("dashboard:active", {work_item_id: sev_score})
    else:
        # Just bump signal_count in cache
        cached = await redis.get(f"wi:{work_item_id}")
        if cached:
            data = json.loads(cached)
            data["signal_count"] = data.get("signal_count", 0) + 1
            await redis.setex(f"wi:{work_item_id}", 3600, json.dumps(data))

    # Timeseries: increment counter in 1-min bucket
    bucket = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    await redis.incr(f"ts:signals:{bucket}")
    await redis.expire(f"ts:signals:{bucket}", 86400)  # keep 24h


async def persistence_worker() -> None:
    """Long-running worker that drains the signal queue."""
    queue = get_signal_queue()
    ws_manager = get_ws_manager()
    logger.info("Persistence worker started.")

    while True:
        try:
            envelope = await queue.dequeue()
            signal_data = envelope["signal"]
            signal_id = envelope["signal_id"]
            work_item_id = envelope["work_item_id"]
            create_wi = envelope["create_work_item"]

            signal = SignalPayload(**signal_data)

            # 1) MongoDB – always store raw signal
            await _persist_signal_to_mongo(signal_id, work_item_id, signal_data)

            # 2) PostgreSQL – create or update
            if create_wi:
                await _create_work_item_postgres(work_item_id, signal, signal_id)
            else:
                await _increment_signal_count_postgres(work_item_id)

            # 3) Redis hot-path cache
            await _update_redis_cache(work_item_id, signal, create_wi)

            # 4) Broadcast to WebSocket clients
            await ws_manager.broadcast("signal_ingested", {
                "signal_id": signal_id,
                "work_item_id": work_item_id,
                "component_id": signal.component_id,
                "component_type": signal.component_type.value,
                "new_work_item": create_wi,
            })

            queue.task_done()

        except asyncio.CancelledError:
            logger.info("Persistence worker shutting down.")
            break
        except Exception as exc:
            logger.exception(f"Persistence worker error: {exc}")
            await asyncio.sleep(0.1)


async def metrics_reporter() -> None:
    """Prints throughput metrics every N seconds (Observability requirement)."""
    queue = get_signal_queue()
    ws_manager = get_ws_manager()
    interval = settings.metrics_interval_seconds

    while True:
        await asyncio.sleep(interval)
        stats = queue.get_stats()
        logger.info(
            f"[METRICS] Signals/sec={stats['signals_per_second']} | "
            f"Queue={stats['queue_size']}/{stats['queue_capacity']} | "
            f"Dropped={stats['total_dropped']} | "
            f"WorkItems={stats['total_work_items_triggered']} | "
            f"WSClients={ws_manager.connection_count}"
        )
        # Also push metrics over WebSocket
        await ws_manager.broadcast("metrics", stats)

"""
Signal Queue – In-Memory Processing Layer (The Producer side).

Responsibilities:
  - Accept signals from the HTTP ingestion endpoint at high speed.
  - Buffer up to SIGNAL_QUEUE_MAXSIZE signals (backpressure: drop with 503 if full).
  - Debounce: if ≥100 signals arrive for the same component_id within 10 s,
    only ONE Work Item is created; all signals are linked to it.
  - Hand off to the persistence worker via asyncio.Queue.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from app.core.config import get_settings
from app.models.schemas import SignalPayload

logger = logging.getLogger(__name__)
settings = get_settings()


@dataclass
class DebounceWindow:
    work_item_id: str
    component_id: str
    first_signal_time: float
    signal_ids: list[str] = field(default_factory=list)


class SignalQueue:
    """
    Thread-safe in-memory queue with debounce logic.

    The queue decouples fast HTTP ingestion from slower DB persistence,
    preventing cascading failures when the DB is slow.
    """

    def __init__(self) -> None:
        self._queue: asyncio.Queue[dict] = asyncio.Queue(
            maxsize=settings.signal_queue_maxsize
        )
        # component_id → active debounce window
        self._debounce_map: dict[str, DebounceWindow] = {}
        self._debounce_lock = asyncio.Lock()

        # Rate limiting state (token bucket per component_id is done at API layer;
        # this tracks global ingestion rate)
        self._ingested_count: int = 0
        self._ingested_since: float = time.monotonic()

        # Stats
        self.total_received: int = 0
        self.total_dropped: int = 0
        self.total_work_items_triggered: int = 0

    @property
    def qsize(self) -> int:
        return self._queue.qsize()

    @property
    def is_full(self) -> bool:
        return self._queue.full()

    async def enqueue(self, signal: SignalPayload) -> tuple[str, Optional[str]]:
        """
        Enqueue a signal. Returns (signal_id, work_item_id_if_new).

        Raises QueueFullError if backpressure limit is reached.
        """
        self.total_received += 1

        if self._queue.full():
            self.total_dropped += 1
            raise QueueFullError("Signal queue is at capacity. Apply backpressure.")

        signal_id = str(uuid.uuid4())
        work_item_id: Optional[str] = None
        should_create_work_item = False

        async with self._debounce_lock:
            now = time.monotonic()
            window = self._debounce_map.get(signal.component_id)

            if window is None or (now - window.first_signal_time) > settings.debounce_window_seconds:
                # New debounce window
                work_item_id = str(uuid.uuid4())
                self._debounce_map[signal.component_id] = DebounceWindow(
                    work_item_id=work_item_id,
                    component_id=signal.component_id,
                    first_signal_time=now,
                    signal_ids=[signal_id],
                )
                should_create_work_item = True
                self.total_work_items_triggered += 1
            else:
                # Existing window – deduplicate
                window.signal_ids.append(signal_id)
                work_item_id = window.work_item_id

        envelope = {
            "signal_id": signal_id,
            "work_item_id": work_item_id,
            "create_work_item": should_create_work_item,
            "signal": signal.model_dump(mode="json"),
        }

        await self._queue.put(envelope)
        return signal_id, work_item_id if should_create_work_item else None

    async def dequeue(self) -> dict:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()

    def get_stats(self) -> dict:
        now = time.monotonic()
        elapsed = now - self._ingested_since
        rate = self.total_received / elapsed if elapsed > 0 else 0
        return {
            "queue_size": self.qsize,
            "queue_capacity": settings.signal_queue_maxsize,
            "total_received": self.total_received,
            "total_dropped": self.total_dropped,
            "total_work_items_triggered": self.total_work_items_triggered,
            "signals_per_second": round(rate, 2),
            "active_debounce_windows": len(self._debounce_map),
        }


class QueueFullError(Exception):
    pass


# Singleton instance shared across the app
_signal_queue: Optional[SignalQueue] = None


def get_signal_queue() -> SignalQueue:
    global _signal_queue
    if _signal_queue is None:
        _signal_queue = SignalQueue()
    return _signal_queue

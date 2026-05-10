"""
Signal Ingestion API – POST /ingest and POST /ingest/bulk
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.rate_limiter import get_rate_limiter
from app.core.signal_queue import QueueFullError, get_signal_queue
from app.models.schemas import BulkSignalPayload, SignalPayload

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ingest", tags=["ingestion"])


async def _check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    limiter = get_rate_limiter()
    allowed = await limiter.consume(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Slow down signal emission.",
        )


@router.post("/", status_code=status.HTTP_202_ACCEPTED)
async def ingest_signal(
    payload: SignalPayload,
    request: Request,
) -> dict:
    """
    Ingest a single signal. Non-blocking – returns immediately after enqueue.
    Persistence is handled asynchronously by the background worker.
    """
    await _check_rate_limit(request)
    queue = get_signal_queue()
    try:
        signal_id, work_item_id = await queue.enqueue(payload)
    except QueueFullError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
        )
    return {
        "accepted": True,
        "signal_id": signal_id,
        "work_item_id": work_item_id,
        "message": "Signal accepted for async processing.",
    }


@router.post("/bulk", status_code=status.HTTP_202_ACCEPTED)
async def ingest_bulk(
    payload: BulkSignalPayload,
    request: Request,
) -> dict:
    """
    Ingest up to 1000 signals in a single request.
    """
    await _check_rate_limit(request)
    queue = get_signal_queue()
    results = []
    dropped = 0

    for signal in payload.signals:
        try:
            signal_id, work_item_id = await queue.enqueue(signal)
            results.append({"signal_id": signal_id, "work_item_id": work_item_id})
        except QueueFullError:
            dropped += 1

    return {
        "accepted": len(results),
        "dropped": dropped,
        "results": results,
    }

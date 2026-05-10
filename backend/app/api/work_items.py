"""
Work Items API – GET /work-items, PATCH /work-items/{id}, POST /work-items/{id}/rca
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.ws_manager import get_ws_manager
from app.db.connections import get_mongo_db, get_pg_session, get_redis
from app.models.orm import RCA, WorkItem
from app.models.schemas import (
    RCASubmit,
    WorkItemResponse,
    WorkItemStatus,
    WorkItemUpdate,
)
from app.services.state_machine import WorkItemStateError, transition

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/work-items", tags=["work-items"])


def _orm_to_response(wi: WorkItem) -> WorkItemResponse:
    rca_dict = None
    if wi.rca:
        rca_dict = {
            "incident_start": wi.rca.incident_start.isoformat(),
            "incident_end": wi.rca.incident_end.isoformat(),
            "root_cause_category": wi.rca.root_cause_category,
            "root_cause_description": wi.rca.root_cause_description,
            "fix_applied": wi.rca.fix_applied,
            "prevention_steps": wi.rca.prevention_steps,
            "submitted_by": wi.rca.submitted_by,
            "submitted_at": wi.rca.submitted_at.isoformat() if wi.rca.submitted_at else None,
            "mttr_seconds": wi.rca.mttr_seconds,
        }
    return WorkItemResponse(
        id=wi.id,
        component_id=wi.component_id,
        component_type=wi.component_type,
        severity=wi.severity,
        title=wi.title,
        status=wi.status,
        signal_count=wi.signal_count,
        assigned_to=wi.assigned_to,
        notes=wi.notes,
        rca=rca_dict,
        mttr_seconds=wi.mttr_seconds,
        created_at=wi.created_at,
        updated_at=wi.updated_at,
    )


@router.get("/", response_model=list[WorkItemResponse])
async def list_work_items(
    status_filter: str | None = None,
    severity: str | None = None,
    db: AsyncSession = Depends(get_pg_session),
):
    """List all Work Items, optionally filtered by status/severity. Reads from PostgreSQL."""
    query = select(WorkItem).options(selectinload(WorkItem.rca))

    if status_filter:
        try:
            s = WorkItemStatus(status_filter.upper())
            query = query.where(WorkItem.status == s)
        except ValueError:
            raise HTTPException(400, f"Invalid status: {status_filter}")

    if severity:
        query = query.where(WorkItem.severity == severity.upper())

    query = query.order_by(WorkItem.severity, WorkItem.created_at.desc())
    result = await db.execute(query)
    items = result.scalars().all()
    return [_orm_to_response(wi) for wi in items]


@router.get("/dashboard")
async def get_dashboard():
    """
    Returns the real-time dashboard state from Redis hot-path cache.
    Avoids hitting PostgreSQL on every UI refresh.
    """
    redis = get_redis()
    # Get active (non-closed) work item IDs sorted by severity
    wi_ids = await redis.zrange("dashboard:active", 0, -1)
    items = []
    for wi_id in wi_ids:
        cached = await redis.get(f"wi:{wi_id}")
        if cached:
            items.append(json.loads(cached))

    # Timeseries: last 60 minutes of signal counts
    now = datetime.now(timezone.utc)
    timeseries = []
    for i in range(60):
        from datetime import timedelta
        bucket_time = now - timedelta(minutes=i)
        bucket = bucket_time.strftime("%Y%m%d%H%M")
        count = await redis.get(f"ts:signals:{bucket}")
        timeseries.append({
            "minute": bucket_time.strftime("%H:%M"),
            "count": int(count or 0),
        })
    timeseries.reverse()

    return {"active_incidents": items, "timeseries": timeseries}


@router.get("/{work_item_id}", response_model=WorkItemResponse)
async def get_work_item(
    work_item_id: str,
    db: AsyncSession = Depends(get_pg_session),
):
    result = await db.execute(
        select(WorkItem)
        .where(WorkItem.id == work_item_id)
        .options(selectinload(WorkItem.rca))
    )
    wi = result.scalar_one_or_none()
    if not wi:
        raise HTTPException(404, "Work Item not found")
    return _orm_to_response(wi)


@router.get("/{work_item_id}/signals")
async def get_signals_for_work_item(work_item_id: str, limit: int = 100):
    """Fetch raw signals for a Work Item from MongoDB (data lake)."""
    db = get_mongo_db()
    cursor = db.signals.find(
        {"work_item_id": work_item_id},
        limit=limit,
        sort=[("ingested_at", -1)],
    )
    signals = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        if "timestamp" in doc and hasattr(doc["timestamp"], "isoformat"):
            doc["timestamp"] = doc["timestamp"].isoformat()
        if "ingested_at" in doc and hasattr(doc["ingested_at"], "isoformat"):
            doc["ingested_at"] = doc["ingested_at"].isoformat()
        signals.append(doc)
    return {"signals": signals, "count": len(signals)}


@router.patch("/{work_item_id}", response_model=WorkItemResponse)
async def update_work_item(
    work_item_id: str,
    update: WorkItemUpdate,
    db: AsyncSession = Depends(get_pg_session),
):
    """Update status (state machine enforced), assignee, or notes."""
    result = await db.execute(
        select(WorkItem)
        .where(WorkItem.id == work_item_id)
        .options(selectinload(WorkItem.rca))
    )
    wi = result.scalar_one_or_none()
    if not wi:
        raise HTTPException(404, "Work Item not found")

    if update.status:
        try:
            new_status = transition(
                current_status=wi.status,
                target_status=update.status,
                has_rca=wi.rca is not None,
            )
        except WorkItemStateError as e:
            raise HTTPException(status_code=422, detail=str(e))
        wi.status = new_status

    if update.assigned_to is not None:
        wi.assigned_to = update.assigned_to
    if update.notes is not None:
        wi.notes = update.notes

    wi.updated_at = datetime.now(timezone.utc)

    async with db.begin():
        db.add(wi)

    # Update Redis cache
    redis = get_redis()
    cached = await redis.get(f"wi:{work_item_id}")
    if cached:
        data = json.loads(cached)
        if update.status:
            data["status"] = wi.status.value
            if wi.status == WorkItemStatus.CLOSED:
                await redis.zrem("dashboard:active", work_item_id)
        await redis.setex(f"wi:{work_item_id}", 3600, json.dumps(data))

    # Broadcast
    ws = get_ws_manager()
    await ws.broadcast("work_item_updated", {
        "work_item_id": work_item_id,
        "new_status": wi.status.value,
    })

    return _orm_to_response(wi)


@router.post("/{work_item_id}/rca", response_model=WorkItemResponse)
async def submit_rca(
    work_item_id: str,
    payload: RCASubmit,
    db: AsyncSession = Depends(get_pg_session),
):
    """
    Submit a Root Cause Analysis for a Work Item.
    Calculates MTTR automatically from incident_start / incident_end.
    """
    result = await db.execute(
        select(WorkItem)
        .where(WorkItem.id == work_item_id)
        .options(selectinload(WorkItem.rca))
    )
    wi = result.scalar_one_or_none()
    if not wi:
        raise HTTPException(404, "Work Item not found")

    if wi.status == WorkItemStatus.CLOSED:
        raise HTTPException(422, "Cannot update RCA on a closed Work Item.")

    rca_data = payload.rca
    mttr = (rca_data.incident_end - rca_data.incident_start).total_seconds()

    if wi.rca:
        # Update existing
        wi.rca.incident_start = rca_data.incident_start
        wi.rca.incident_end = rca_data.incident_end
        wi.rca.root_cause_category = rca_data.root_cause_category.value
        wi.rca.root_cause_description = rca_data.root_cause_description
        wi.rca.fix_applied = rca_data.fix_applied
        wi.rca.prevention_steps = rca_data.prevention_steps
        wi.rca.submitted_by = rca_data.submitted_by
        wi.rca.submitted_at = datetime.now(timezone.utc)
        wi.rca.mttr_seconds = mttr
    else:
        wi.rca = RCA(
            work_item_id=work_item_id,
            incident_start=rca_data.incident_start,
            incident_end=rca_data.incident_end,
            root_cause_category=rca_data.root_cause_category.value,
            root_cause_description=rca_data.root_cause_description,
            fix_applied=rca_data.fix_applied,
            prevention_steps=rca_data.prevention_steps,
            submitted_by=rca_data.submitted_by,
            submitted_at=datetime.now(timezone.utc),
            mttr_seconds=mttr,
        )

    wi.mttr_seconds = mttr
    wi.updated_at = datetime.now(timezone.utc)

    async with db.begin():
        db.add(wi)

    ws = get_ws_manager()
    await ws.broadcast("rca_submitted", {
        "work_item_id": work_item_id,
        "mttr_seconds": mttr,
    })

    return _orm_to_response(wi)

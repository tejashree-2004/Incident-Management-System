"""
Extra Features:
  1. POST /ai/rca-suggest  – Claude-powered RCA auto-draft
  2. POST /replay          – Signal replay simulation mode
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import datetime, timedelta, timezone
from typing import Any

import anthropic
from fastapi import APIRouter, HTTPException

from app.core.config import get_settings
from app.core.signal_queue import get_signal_queue
from app.db.connections import get_mongo_db, get_pg_session_factory
from app.models.schemas import (
    ComponentType,
    ReplayRequest,
    SignalPayload,
    SignalType,
)
from sqlalchemy import select
from app.models.orm import WorkItem
from sqlalchemy.orm import selectinload

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(tags=["extras"])

# ---------------------------------------------------------------------------
# Pre-defined failure scenarios for the replay feature
# ---------------------------------------------------------------------------

SCENARIOS: dict[str, list[dict]] = {
    "rdbms_outage": [
        {"component_id": "POSTGRES_PRIMARY", "component_type": "RDBMS", "signal_type": "CRASH", "message": "Primary node unresponsive", "delay": 0.0},
        {"component_id": "POSTGRES_REPLICA_01", "component_type": "RDBMS", "signal_type": "TIMEOUT", "message": "Replica failover timeout", "delay": 0.5},
        {"component_id": "API_GATEWAY", "component_type": "API", "signal_type": "ERROR", "message": "Database connection pool exhausted", "delay": 1.0},
        {"component_id": "ASYNC_QUEUE_01", "component_type": "ASYNC_QUEUE", "signal_type": "DEGRADED", "message": "Job queue stalling due to DB unavailability", "delay": 1.5},
    ],
    "cache_cascade": [
        {"component_id": "REDIS_CLUSTER_01", "component_type": "DISTRIBUTED_CACHE", "signal_type": "CRASH", "message": "Redis primary OOM killed", "delay": 0.0},
        {"component_id": "REDIS_CLUSTER_02", "component_type": "DISTRIBUTED_CACHE", "signal_type": "LATENCY_SPIKE", "message": "Cache miss storm hitting replica", "delay": 0.3},
        {"component_id": "API_USERS", "component_type": "API", "signal_type": "LATENCY_SPIKE", "message": "Session lookup P99 > 5000ms", "delay": 0.8},
        {"component_id": "POSTGRES_PRIMARY", "component_type": "RDBMS", "signal_type": "LATENCY_SPIKE", "message": "DB flooded by cache miss fallbacks", "delay": 1.2},
    ],
    "mcp_failure": [
        {"component_id": "MCP_HOST_PROD_01", "component_type": "MCP_HOST", "signal_type": "CRASH", "message": "MCP host process died – OOM", "delay": 0.0},
        {"component_id": "MCP_HOST_PROD_02", "component_type": "MCP_HOST", "signal_type": "ERROR", "message": "MCP peer unreachable", "delay": 0.4},
        {"component_id": "NOSQL_MONGO_01", "component_type": "NOSQL", "signal_type": "TIMEOUT", "message": "Write timeout – MCP coordination lost", "delay": 0.9},
    ],
    "full_stack_degradation": [
        {"component_id": "API_GATEWAY", "component_type": "API", "signal_type": "LATENCY_SPIKE", "message": "P99 latency > 10s", "delay": 0.0},
        {"component_id": "REDIS_CLUSTER_01", "component_type": "DISTRIBUTED_CACHE", "signal_type": "ERROR", "message": "Redis AUTH failed", "delay": 0.2},
        {"component_id": "POSTGRES_PRIMARY", "component_type": "RDBMS", "signal_type": "TIMEOUT", "message": "Query timeout 30s exceeded", "delay": 0.5},
        {"component_id": "MCP_HOST_PROD_01", "component_type": "MCP_HOST", "signal_type": "DEGRADED", "message": "MCP degraded – partial responses", "delay": 0.8},
        {"component_id": "ASYNC_QUEUE_01", "component_type": "ASYNC_QUEUE", "signal_type": "ERROR", "message": "Queue consumer lag > 100k messages", "delay": 1.0},
        {"component_id": "NOSQL_MONGO_01", "component_type": "NOSQL", "signal_type": "LATENCY_SPIKE", "message": "Mongo oplog replication lag 60s", "delay": 1.3},
    ],
}


@router.post("/replay")
async def replay_scenario(request: ReplayRequest) -> dict:
    """
    Replay a predefined failure scenario by injecting signals with realistic delays.
    Returns immediately; replay runs as a background task.
    """
    if request.scenario not in SCENARIOS:
        raise HTTPException(
            400,
            detail=f"Unknown scenario '{request.scenario}'. Available: {list(SCENARIOS.keys())}",
        )

    async def _run_replay():
        queue = get_signal_queue()
        signals = SCENARIOS[request.scenario]
        for s in signals:
            delay = s["delay"] / request.speed_multiplier
            await asyncio.sleep(delay)
            signal = SignalPayload(
                component_id=s["component_id"],
                component_type=ComponentType(s["component_type"]),
                signal_type=SignalType(s["signal_type"]),
                message=s["message"],
                metadata={"replay": True, "scenario": request.scenario},
            )
            try:
                await queue.enqueue(signal)
                logger.info(f"[REPLAY] Injected: {s['component_id']} / {s['signal_type']}")
            except Exception as e:
                logger.warning(f"[REPLAY] Could not inject signal: {e}")

    asyncio.create_task(_run_replay())

    return {
        "message": f"Replay of scenario '{request.scenario}' started.",
        "signal_count": len(SCENARIOS[request.scenario]),
        "speed_multiplier": request.speed_multiplier,
        "available_scenarios": list(SCENARIOS.keys()),
    }


@router.get("/replay/scenarios")
async def list_scenarios() -> dict:
    return {
        "scenarios": {
            name: {
                "signal_count": len(signals),
                "components": list({s["component_id"] for s in signals}),
            }
            for name, signals in SCENARIOS.items()
        }
    }


# ---------------------------------------------------------------------------
# AI RCA Suggestion (Anthropic Claude)
# ---------------------------------------------------------------------------

@router.post("/ai/rca-suggest")
async def suggest_rca(work_item_id: str) -> dict:
    """
    Use Claude to auto-draft an RCA for a Work Item based on its signals.
    The user should review and edit before submitting.
    """
    if not settings.anthropic_api_key or settings.anthropic_api_key == "your-key-here":
        raise HTTPException(503, "Anthropic API key not configured.")

    # Fetch Work Item from PostgreSQL
    factory = get_pg_session_factory()
    async with factory() as session:
        result = await session.execute(
            select(WorkItem)
            .where(WorkItem.id == work_item_id)
            .options(selectinload(WorkItem.rca))
        )
        wi = result.scalar_one_or_none()

    if not wi:
        raise HTTPException(404, "Work Item not found")

    # Fetch recent signals from MongoDB
    mongo_db = get_mongo_db()
    cursor = mongo_db.signals.find(
        {"work_item_id": work_item_id},
        limit=20,
        sort=[("ingested_at", -1)],
    )
    signals = []
    async for doc in cursor:
        signals.append({
            "component_id": doc.get("component_id"),
            "signal_type": doc.get("signal_type"),
            "message": doc.get("message"),
            "timestamp": str(doc.get("timestamp", "")),
        })

    # Build prompt
    prompt = f"""You are a senior SRE analyzing a production incident. 
    
Work Item:
- ID: {wi.id}
- Title: {wi.title}
- Component: {wi.component_id} ({wi.component_type.value})
- Severity: {wi.severity.value}
- Status: {wi.status.value}
- Signal Count: {wi.signal_count}
- Created At: {wi.created_at}

Recent Signals (newest first):
{json.dumps(signals, indent=2)}

Generate a concise Root Cause Analysis with these exact fields. Respond ONLY with valid JSON, no markdown:
{{
  "root_cause_category": "<one of: INFRASTRUCTURE|APPLICATION_BUG|CONFIGURATION|CAPACITY|DEPENDENCY|HUMAN_ERROR|UNKNOWN>",
  "root_cause_description": "<2-3 sentences on the likely root cause>",
  "fix_applied": "<what was likely done to resolve it>",
  "prevention_steps": "<2-3 concrete prevention recommendations>"
}}"""

    try:
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        message = await client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = message.content[0].text.strip()
        # Strip markdown fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        suggestion = json.loads(raw.strip())
    except json.JSONDecodeError as e:
        raise HTTPException(500, f"AI returned invalid JSON: {e}")
    except Exception as e:
        raise HTTPException(500, f"AI suggestion failed: {e}")

    return {
        "work_item_id": work_item_id,
        "suggestion": suggestion,
        "note": "AI-generated draft. Please review and edit before submitting.",
    }

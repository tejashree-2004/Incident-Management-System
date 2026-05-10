#!/usr/bin/env python3
"""
IMS Sample Data Generator
Simulates a realistic RDBMS outage followed by an MCP cascade failure.

Usage:
    python scripts/seed_failure_scenario.py [--host http://localhost:8000] [--mode single|bulk|replay]
"""

import asyncio
import httpx
import argparse
import json
from datetime import datetime, timezone

BASE_URL = "http://localhost:8000"
INGEST_URL = f"{BASE_URL}/api/v1/ingest"
BULK_URL = f"{BASE_URL}/api/v1/ingest/bulk"
REPLAY_URL = f"{BASE_URL}/api/v1/replay"


RDBMS_OUTAGE = [
    {
        "component_id": "POSTGRES_PRIMARY",
        "component_type": "RDBMS",
        "signal_type": "CRASH",
        "message": "FATAL: out of disk space on tablespace 'pg_default'",
        "metadata": {"host": "db-primary-01", "disk_used_pct": 100}
    },
    {
        "component_id": "POSTGRES_PRIMARY",
        "component_type": "RDBMS",
        "signal_type": "TIMEOUT",
        "message": "Connection timeout: all 100 pool connections exhausted",
        "metadata": {"pool_size": 100, "waiting": 847}
    },
    {
        "component_id": "POSTGRES_REPLICA_01",
        "component_type": "RDBMS",
        "signal_type": "ERROR",
        "message": "Replication lag exceeded 120s - replica is diverging",
        "metadata": {"replication_lag_seconds": 127}
    },
    {
        "component_id": "API_GATEWAY",
        "component_type": "API",
        "signal_type": "ERROR",
        "message": "500 Internal Server Error: asyncpg.exceptions.TooManyConnectionsError",
        "metadata": {"error_rate_pct": 94.2, "endpoint": "/api/v1/users"}
    },
]

MCP_FAILURE = [
    {
        "component_id": "MCP_HOST_PROD_01",
        "component_type": "MCP_HOST",
        "signal_type": "CRASH",
        "message": "MCP host process exited with OOM kill (signal 9)",
        "metadata": {"memory_mb": 8192, "host": "mcp-prod-01.internal"}
    },
    {
        "component_id": "MCP_HOST_PROD_02",
        "component_type": "MCP_HOST",
        "signal_type": "ERROR",
        "message": "Peer MCP_HOST_PROD_01 unreachable - coordination lost",
        "metadata": {"timeout_ms": 5000, "retries": 3}
    },
    {
        "component_id": "NOSQL_MONGO_01",
        "component_type": "NOSQL",
        "signal_type": "TIMEOUT",
        "message": "Write timeout 30000ms - MCP coordination failure upstream",
        "metadata": {"collection": "events", "pending_writes": 14203}
    },
    {
        "component_id": "ASYNC_QUEUE_KAFKA_01",
        "component_type": "ASYNC_QUEUE",
        "signal_type": "DEGRADED",
        "message": "Consumer group lag > 500k messages - MCP processing stalled",
        "metadata": {"consumer_lag": 512847, "topic": "mcp.events"}
    },
]

CACHE_MISS_STORM = [
    {
        "component_id": "REDIS_CLUSTER_01",
        "component_type": "DISTRIBUTED_CACHE",
        "signal_type": "CRASH",
        "message": "Redis OOM: used_memory 8gb > maxmemory 8gb",
        "metadata": {"used_memory_gb": 8.1, "evicted_keys": 0}
    },
    {
        "component_id": "REDIS_CLUSTER_02",
        "component_type": "DISTRIBUTED_CACHE",
        "signal_type": "LATENCY_SPIKE",
        "message": "P99 GET latency 4200ms - cache miss storm on replica",
        "metadata": {"p99_ms": 4200, "hit_rate_pct": 3.1}
    },
]


async def send_single(client: httpx.AsyncClient, signal: dict) -> str:
    resp = await client.post(INGEST_URL + "/", json=signal, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    return data.get("signal_id", "?")


async def send_bulk(client: httpx.AsyncClient, signals: list) -> dict:
    resp = await client.post(BULK_URL, json={"signals": signals}, timeout=10)
    resp.raise_for_status()
    return resp.json()


async def run_replay(client: httpx.AsyncClient, scenario: str) -> None:
    resp = await client.post(REPLAY_URL, json={"scenario": scenario, "speed_multiplier": 1.5}, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    print(f"  ✓ {data['message']}")


async def main(host: str, mode: str) -> None:
    global INGEST_URL, BULK_URL, REPLAY_URL
    INGEST_URL = f"{host}/api/v1/ingest"
    BULK_URL = f"{host}/api/v1/ingest/bulk"
    REPLAY_URL = f"{host}/api/v1/replay"

    print(f"\n{'='*60}")
    print(f"  IMS FAILURE SCENARIO SEEDER")
    print(f"  Target: {host}")
    print(f"  Mode: {mode}")
    print(f"  Time: {datetime.now(timezone.utc).isoformat()}")
    print(f"{'='*60}\n")

    async with httpx.AsyncClient() as client:
        # Health check first
        try:
            r = await client.get(f"{host}/health", timeout=5)
            health = r.json()
            print(f"✓ Health: {health['status']}")
            for k, v in health.get("checks", {}).items():
                print(f"  - {k}: {v}")
        except Exception as e:
            print(f"✗ Health check failed: {e}. Is IMS running?")
            return

        print()

        if mode == "replay":
            print("→ Using Replay API (recommended for demo)…")
            for scenario in ["rdbms_outage", "mcp_failure", "cache_cascade"]:
                print(f"  Triggering: {scenario}")
                await run_replay(client, scenario)
                await asyncio.sleep(2)

        elif mode == "bulk":
            print("→ Sending bulk signals…")
            all_signals = RDBMS_OUTAGE + MCP_FAILURE + CACHE_MISS_STORM
            result = await send_bulk(client, all_signals)
            print(f"  Accepted: {result['accepted']} | Dropped: {result['dropped']}")

        else:
            print("→ Phase 1: RDBMS Outage")
            for s in RDBMS_OUTAGE:
                sid = await send_single(client, s)
                print(f"  ✓ {s['component_id']} / {s['signal_type']} → {sid[:8]}…")
                await asyncio.sleep(0.3)

            print("\n→ Phase 2: MCP Cascade Failure")
            for s in MCP_FAILURE:
                sid = await send_single(client, s)
                print(f"  ✓ {s['component_id']} / {s['signal_type']} → {sid[:8]}…")
                await asyncio.sleep(0.3)

            print("\n→ Phase 3: Cache Miss Storm")
            for s in CACHE_MISS_STORM:
                sid = await send_single(client, s)
                print(f"  ✓ {s['component_id']} / {s['signal_type']} → {sid[:8]}…")
                await asyncio.sleep(0.3)

        print("\n✓ Seed complete. Open http://localhost:3000 to view the dashboard.\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IMS Failure Scenario Seeder")
    parser.add_argument("--host", default="http://localhost:8000")
    parser.add_argument("--mode", choices=["single", "bulk", "replay"], default="single")
    args = parser.parse_args()
    asyncio.run(main(args.host, args.mode))

# IMS – Design Decisions & Build Prompts

This document records the architectural decisions and prompts used to construct the IMS system.

---

## Prompt 1 – System Design

> "Build a mission-critical Incident Management System that monitors a distributed stack (APIs, MCP Hosts, Distributed Caches, Async Queues, RDBMS, NoSQL). Must handle 10,000 signals/sec, debounce duplicate signals per component within 10s windows, manage Work Item lifecycle via a state machine, enforce RCA before closing, and calculate MTTR automatically."

**Decisions made:**
- Python + FastAPI for async-native HTTP and WebSocket support
- `asyncio.Queue` (bounded, in-process) as the ingestion buffer — zero serialization overhead, decouples HTTP from DB
- Token bucket rate limiter per client IP — chosen over leaky bucket because it allows controlled bursts (realistic for monitoring agents that batch-send)
- Debounce logic uses an `asyncio.Lock` + dict keyed by `component_id` — O(1) lookup, no Redis round-trip on the hot path

---

## Prompt 2 – Design Patterns

> "Use the Strategy Pattern for alerting and the State Machine Pattern for Work Item lifecycle. Each component type should have a different alert strategy. State transitions must be validated and illegal transitions must be rejected with clear errors."

**Decisions made:**
- `AlertStrategy` ABC with concrete classes per `ComponentType` — adding a new component never touches existing code (Open/Closed Principle)
- `WorkItemState` ABC with `OpenState`, `InvestigatingState`, `ResolvedState`, `ClosedState` — each state knows its own valid transitions, so the state machine is self-documenting
- `ClosedState` is fully terminal — all methods raise `WorkItemStateError`
- RCA enforcement is inside `ResolvedState.close()` — the constraint lives where it belongs, not in a service layer if/else

---

## Prompt 3 – Storage Architecture

> "Raw signals go to MongoDB (data lake). Work Items and RCAs go to PostgreSQL (source of truth, transactional). Redis for hot-path dashboard cache and timeseries aggregations. Explain why each store was chosen."

**Decisions made:**
- MongoDB: schemaless → signal payloads are heterogeneous (different `metadata` per component). Fast `component_id` and `work_item_id` indexed queries. Append-only write pattern suits document stores.
- PostgreSQL: ACID guarantees for state transitions and RCA submission. Foreign key from `rcas → work_items` enforces referential integrity at DB level. Alembic for schema migrations.
- Redis: `ZSET dashboard:active` sorted by severity score → O(log n) insert, O(n) range reads for dashboard. `ts:signals:{YYYYMMDDHHMM}` string keys with 24h TTL for 1-minute signal timeseries. `wi:{id}` string keys with 1h TTL for hot Work Item cache.

---

## Prompt 4 – Backpressure

> "The system must not crash if the persistence layer is slow. Handle bursts of up to 10,000 signals/sec."

**Decisions made (3 layers):**
1. Token bucket rate limiter → rejects abusive producers before they hit the queue
2. `asyncio.Queue(maxsize=50000)` → bounded buffer; returns 503 when full rather than blocking
3. Persistence worker retries DB writes (3x, exponential backoff) → slow DB causes worker to slow, not to propagate failure upstream

---

## Prompt 5 – Extra Features

> "Add AI-powered RCA suggestion using Claude, and a Signal Replay Simulator with pre-built failure scenarios."

**AI RCA decisions:**
- Fetches last 20 signals from MongoDB to give Claude context
- Prompts Claude to return structured JSON only (no markdown)
- Response is pre-filled into the UI form — user must review before submitting
- Gracefully disabled if `ANTHROPIC_API_KEY` is not set (returns 503 with clear message)

**Replay decisions:**
- Scenarios defined as static dicts with inter-signal delays in seconds
- `speed_multiplier` allows 0.1x (slow-motion) to 10x (stress test) playback
- Runs as a background `asyncio.Task` so API returns immediately
- Scenarios cover each component type: `rdbms_outage`, `cache_cascade`, `mcp_failure`, `full_stack_degradation`

---

## Prompt 6 – Frontend

> "Build a dark, terminal-inspired ops dashboard. Show live incident feed sorted by severity, signal throughput chart, incident detail with raw signals, and an RCA form with AI draft support."

**Decisions made:**
- JetBrains Mono (monospace data) + Syne (display headings) — professional ops aesthetic
- Amber (#f59e0b) accent on near-black — readable, distinct from severity colors
- Severity colors: P0=red, P1=orange, P2=yellow, P3=grey — standard SRE convention
- Zustand (not Redux) — minimal boilerplate for shared WS state
- Recharts AreaChart for timeseries — lightweight, no canvas dependency
- WebSocket auto-reconnects with 2s backoff — necessary for Docker restarts during dev

# IMS — Incident Management System

> A mission-critical, production-grade Incident Management System built with Python (FastAPI + asyncio), React, PostgreSQL, MongoDB, and Redis.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Tech Stack & Rationale](#tech-stack--rationale)
3. [Design Patterns](#design-patterns)
4. [Extra Features](#extra-features)
5. [Project Structure](#project-structure)
6. [Quick Start (Docker Compose)](#quick-start-docker-compose)
7. [Local Development (Without Docker)](#local-development-without-docker)
8. [Running Tests](#running-tests)
9. [API Reference](#api-reference)
10. [How Backpressure is Handled](#how-backpressure-is-handled)
11. [Signal Replay Scenarios](#signal-replay-scenarios)
12. [AI-Powered RCA](#ai-powered-rca)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        PRODUCERS                                │
│          (load generators, services, monitoring agents)         │
└────────────────────┬────────────────────────────────────────────┘
                     │  HTTP POST /api/v1/ingest  (up to 10k/s)
                     ▼
┌─────────────────────────────────────────────────────────────────┐
│                   FASTAPI INGESTION LAYER                       │
│  • Token Bucket Rate Limiter (per-IP, 5000 req/s burst 10000)  │
│  • Validates SignalPayload (Pydantic)                           │
│  • Enqueues to In-Memory AsyncQueue (maxsize 50,000)           │
│  • Returns 202 Accepted immediately (non-blocking)             │
│  • Returns 503 if queue full (backpressure)                    │
└────────────────────┬────────────────────────────────────────────┘
                     │  asyncio.Queue (in-process)
                     ▼
┌─────────────────────────────────────────────────────────────────┐
│              DEBOUNCE ENGINE (in-memory, async lock)            │
│  • Tracks component_id → DebounceWindow                        │
│  • If ≥100 signals in 10s for same component → 1 Work Item     │
│  • All signals linked to same work_item_id in MongoDB          │
└────────────────────┬────────────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────────────┐
│            PERSISTENCE WORKER (background asyncio task)         │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  MongoDB     │  │  PostgreSQL  │  │  Redis               │  │
│  │  (Data Lake) │  │  (SoT)       │  │  (Hot-path cache)    │  │
│  │              │  │              │  │                      │  │
│  │ Raw signals  │  │ Work Items   │  │ Dashboard state      │  │
│  │ audit log    │  │ RCA records  │  │ Timeseries buckets   │  │
│  │ Queryable by │  │ Transactional│  │ Sorted set by sev.   │  │
│  │ component_id │  │ ACID         │  │ TTL-based eviction   │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
└────────────────────┬────────────────────────────────────────────┘
                     │  WebSocket broadcast (Observer pattern)
                     ▼
┌─────────────────────────────────────────────────────────────────┐
│              REACT DASHBOARD (port 3000)                        │
│  • Live incident feed via WebSocket                            │
│  • Signal throughput chart (60-min timeseries from Redis)      │
│  • Incident detail: raw signals from MongoDB                   │
│  • State transitions with validation (State Machine)           │
│  • RCA form with AI auto-draft (Claude Sonnet)                 │
│  • Signal Replay Simulator                                     │
└─────────────────────────────────────────────────────────────────┘
```

---
## Screenshots
1. Dashboard:

<img width="1897" height="1009" alt="image" src="https://github.com/user-attachments/assets/35c37528-4734-423b-8cac-43198360b7a7" />

2. Swaager API:
   <img width="1877" height="1010" alt="image" src="https://github.com/user-attachments/assets/a8caa977-c926-4ec4-8f2b-51eeda4213c5" />
   
3.Replay Simulator:
<img width="1920" height="1080" alt="image" src="https://github.com/user-attachments/assets/ba5cd3b9-f5ba-41f0-8853-2ea90206309f" />



## Tech Stack & Rationale

| Layer | Technology | Why |
|---|---|---|
| API Framework | FastAPI + asyncio | Native async, auto OpenAPI docs, Pydantic validation |
| Signal Queue | `asyncio.Queue` (in-process) | Zero-latency enqueue; decouples HTTP from DB writes |
| Source of Truth | PostgreSQL 16 + SQLAlchemy async | ACID transactions for Work Item lifecycle |
| Data Lake | MongoDB 7 + Motor | Schemaless raw signal storage; fast component_id queries |
| Hot-path Cache | Redis 7 | Dashboard reads, timeseries buckets, debounce state |
| Frontend | React 18 + Vite + Zustand | Fast SPA, minimal deps, Zustand for global WS state |
| Charting | Recharts | Lightweight, composable, SSR-friendly |
| AI RCA | Anthropic Claude Sonnet | Contextual RCA drafts from signal history |
| Container | Docker Compose | One-command setup for all 5 services |

---

## Design Patterns

### 1. Strategy Pattern — Alerting (`app/services/alert_strategy.py`)

Each `ComponentType` maps to a concrete `AlertStrategy` that decides severity and title format:

```
ComponentType.RDBMS         → RDBMSAlertStrategy  → P0 (always critical)
ComponentType.MCP_HOST      → MCPHostAlertStrategy → P1
ComponentType.API           → APIAlertStrategy     → P1 (crash) or P2 (latency)
ComponentType.DISTRIBUTED_CACHE → CacheAlertStrategy → P2
ComponentType.ASYNC_QUEUE   → AsyncQueueAlertStrategy → P1
ComponentType.NOSQL         → NoSQLAlertStrategy   → P1 (crash) or P2
```

Adding a new component = adding one class + one registry entry. No if/else chains.

### 2. State Machine Pattern — Work Item Lifecycle (`app/services/state_machine.py`)

Valid transitions are enforced by concrete State objects:

```
OPEN → INVESTIGATING → RESOLVED → CLOSED (requires RCA)
```

Any illegal transition raises `WorkItemStateError` with a clear message. The `CLOSED` state rejects all further transitions — it is terminal.

### 3. Observer Pattern — WebSocket Push (`app/core/ws_manager.py`)

`ConnectionManager` maintains a registry of connected WebSocket clients. The persistence worker broadcasts events (`signal_ingested`, `work_item_updated`, `metrics`) to all observers. Stale connections are pruned automatically.

### 4. Producer-Consumer Pattern — Signal Queue (`app/core/signal_queue.py`)

HTTP handlers (producers) enqueue signals in O(1). The background persistence worker (consumer) drains the queue independently. This decouples ingestion throughput from DB write speed.

---

## Extra Features

### AI-Powered RCA (`POST /api/v1/ai/rca-suggest?work_item_id=<id>`)

Calls Claude Sonnet with the Work Item metadata + last 20 raw signals from MongoDB. Returns a structured JSON draft with:
- `root_cause_category`
- `root_cause_description`
- `fix_applied`
- `prevention_steps`

The UI pre-fills the RCA form with the suggestion. The user reviews and edits before submitting. Requires `ANTHROPIC_API_KEY` in `.env`.

### Signal Replay Simulator (`POST /api/v1/replay`)

Four pre-built failure scenarios inject realistic signals with realistic inter-arrival delays:

| Scenario | Components | Description |
|---|---|---|
| `rdbms_outage` | Postgres, API | Primary DB crash cascading to API layer |
| `cache_cascade` | Redis, API, Postgres | Cache OOM causing cache-miss storm |
| `mcp_failure` | MCP Hosts, Mongo, Queue | MCP host OOM causing coordination failure |
| `full_stack_degradation` | All 6 types | Multi-component simultaneous degradation |

Supports `speed_multiplier` (0.1–10x) for demo pacing.

---

## Project Structure

```
ims/
├── docker-compose.yml
├── README.md
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   │       └── 0001_initial.py
│   └── app/
│       ├── main.py              # FastAPI app, startup/shutdown lifecycle
│       ├── api/
│       │   ├── ingest.py        # POST /ingest, POST /ingest/bulk
│       │   ├── work_items.py    # CRUD + state transitions + RCA
│       │   ├── extras.py        # AI RCA + Replay
│       │   └── system.py        # /health, /metrics, /ws
│       ├── core/
│       │   ├── config.py        # Pydantic settings
│       │   ├── signal_queue.py  # In-memory async queue + debounce
│       │   ├── rate_limiter.py  # Token bucket rate limiter
│       │   └── ws_manager.py    # WebSocket connection registry
│       ├── db/
│       │   └── connections.py   # PostgreSQL, MongoDB, Redis factories
│       ├── models/
│       │   ├── schemas.py       # Pydantic domain models
│       │   └── orm.py           # SQLAlchemy ORM (WorkItem, RCA)
│       ├── services/
│       │   ├── alert_strategy.py  # Strategy pattern
│       │   └── state_machine.py   # State machine pattern
│       └── workers/
│           └── persistence_worker.py  # Async drain + DB writes + metrics
│
├── frontend/
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── main.tsx
│       ├── App.tsx              # Router + shell layout
│       ├── index.css            # Dark ops terminal design system
│       ├── components/
│       │   ├── Badges.tsx       # Severity + Status badges
│       │   └── MetricsBar.tsx   # Live metrics in topbar
│       ├── hooks/
│       │   └── useWebSocket.ts  # Auto-reconnecting WS hook
│       ├── lib/
│       │   ├── api.ts           # Typed API client
│       │   └/types.ts           # TypeScript domain types
│       ├── pages/
│       │   ├── Dashboard.tsx    # Live feed + timeseries + replay
│       │   └── IncidentDetail.tsx # Signals + state machine + RCA form
│       └── store/
│           └── ims.ts           # Zustand global store
│
└── scripts/
    └── seed_failure_scenario.py  # CLI data seeder
```

---

## Quick Start (Docker Compose)

### Prerequisites
- Docker Desktop (or Docker Engine + Compose plugin)
- `ANTHROPIC_API_KEY` (optional — only needed for AI RCA feature)

### Steps

```bash
# 1. Clone / unzip the repository
cd ims

# 2. Copy env and add your Anthropic key (optional)
cp backend/.env.example backend/.env
# Edit backend/.env and set ANTHROPIC_API_KEY=sk-ant-...

# 3. Start everything
docker compose up --build

# 4. Open the dashboard
open http://localhost:3000

# 5. Seed failure scenarios (in a separate terminal)
pip install httpx
python scripts/seed_failure_scenario.py --mode single
# Or use the Replay panel in the UI
```

Services started:
| Service | URL |
|---|---|
| Frontend Dashboard | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| API Docs (Swagger) | http://localhost:8000/docs |
| Health Check | http://localhost:8000/health |
| Live Metrics | http://localhost:8000/metrics |

---

## Local Development (Without Docker)

You still need Postgres, Mongo, Redis running locally (e.g. via `docker compose up postgres mongo redis`).

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # edit DATABASE_URL / MONGO_URL / REDIS_URL for localhost
uvicorn app.main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev   # http://localhost:3000
```

---

## Running Tests

```bash
cd backend
pip install -r requirements.txt
pytest tests/ -v
```

**19 tests** cover:
- State machine: all valid + invalid transitions
- RCA validation: field length, MTTR calculation
- Alert strategy: severity mapping for all 6 component types

---

## API Reference

### Ingestion

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/ingest/` | Ingest a single signal (202 Accepted) |
| `POST` | `/api/v1/ingest/bulk` | Ingest up to 1000 signals in one call |

**Single signal body:**
```json
{
  "component_id": "POSTGRES_PRIMARY",
  "component_type": "RDBMS",
  "signal_type": "CRASH",
  "message": "Primary node unresponsive",
  "metadata": {}
}
```

`component_type`: `API | MCP_HOST | DISTRIBUTED_CACHE | ASYNC_QUEUE | RDBMS | NOSQL`
`signal_type`: `ERROR | LATENCY_SPIKE | TIMEOUT | CRASH | DEGRADED`

### Work Items

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/work-items/` | List all (filter by `status_filter`, `severity`) |
| `GET` | `/api/v1/work-items/dashboard` | Redis hot-path dashboard + timeseries |
| `GET` | `/api/v1/work-items/{id}` | Get single Work Item |
| `GET` | `/api/v1/work-items/{id}/signals` | Raw signals from MongoDB |
| `PATCH` | `/api/v1/work-items/{id}` | Update status / assignee / notes |
| `POST` | `/api/v1/work-items/{id}/rca` | Submit Root Cause Analysis |

**PATCH body:**
```json
{ "status": "INVESTIGATING", "assigned_to": "sre-team", "notes": "Paging oncall" }
```

**RCA body:**
```json
{
  "rca": {
    "incident_start": "2024-01-15T10:00:00Z",
    "incident_end": "2024-01-15T11:30:00Z",
    "root_cause_category": "INFRASTRUCTURE",
    "root_cause_description": "Primary node ran out of disk space due to unrotated WAL files.",
    "fix_applied": "Cleared old WAL files, expanded EBS volume by 100GB, rotated.",
    "prevention_steps": "Add disk alert at 80%. Enable auto-rotation. Weekly WAL audit.",
    "submitted_by": "alice"
  }
}
```

MTTR is calculated automatically: `(incident_end - incident_start)`.

### System

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Connectivity checks for Postgres/Mongo/Redis |
| `GET` | `/metrics` | Signal queue throughput stats |
| `WS` | `/ws` | WebSocket for live push events |

### Extras

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/ai/rca-suggest?work_item_id=<id>` | AI-generated RCA draft |
| `POST` | `/api/v1/replay` | Run a failure replay scenario |
| `GET` | `/api/v1/replay/scenarios` | List available scenarios |

---

## How Backpressure is Handled

This was a core design requirement. Three layers of protection:

**Layer 1 — Rate Limiter (Token Bucket)**
Applied at the HTTP ingestion endpoint. Each client IP gets `5000 tokens/sec` with a burst capacity of `10,000`. Requests exceeding this receive `HTTP 429` before they even touch the queue.

**Layer 2 — Bounded In-Memory Queue**
`asyncio.Queue(maxsize=50,000)` is the circuit breaker between the HTTP layer and the DB persistence layer. If the queue is full (DB is slow or down), `PUT` raises `QueueFullError` immediately, and the API returns `HTTP 503 Service Unavailable`. The HTTP handler never blocks — it either enqueues in O(1) or fails fast.

**Layer 3 — Async Persistence with Retry**
The persistence worker drains the queue independently. DB writes use exponential backoff retry (3 attempts, 0.5s / 1s / 2s). A slow DB slows the worker, not the ingestor. Raw signals are always written to MongoDB first (append-only, faster); the PostgreSQL WorkItem creation is retried separately.

**Result:** At peak load, the system can buffer `50,000` signals in memory while the DB catches up. If the DB is down for an extended period, the API returns 503 to producers (correct backpressure semantics) rather than crashing.

---

## Signal Replay Scenarios

Use the **Replay Simulator** panel in the dashboard UI, or call the API directly:

```bash
# RDBMS outage cascading to API
curl -X POST http://localhost:8000/api/v1/replay \
  -H "Content-Type: application/json" \
  -d '{"scenario": "rdbms_outage", "speed_multiplier": 1.0}'

# Full stack degradation (most impressive demo)
curl -X POST http://localhost:8000/api/v1/replay \
  -d '{"scenario": "full_stack_degradation", "speed_multiplier": 2.0}'
```

Available scenarios: `rdbms_outage`, `cache_cascade`, `mcp_failure`, `full_stack_degradation`

---

## AI-Powered RCA

1. Open any incident → click **"AI Draft RCA"**
2. Claude analyzes the Work Item metadata + last 20 raw signals
3. Draft is pre-filled into the RCA form
4. Review, edit, then click **Submit RCA**
5. MTTR is automatically calculated

Requires `ANTHROPIC_API_KEY` set in `backend/.env`.

---
# Prompts and Planning Notes

## Architecture Planning Prompt
Design a production-grade incident management system using FastAPI, PostgreSQL, MongoDB, Redis, and React with real-time ingestion and replay simulation.

## Backpressure Design Prompt
Design a bounded async queue system capable of handling up to 10k signals/sec with graceful degradation and fail-fast semantics.

## Replay Simulation Prompt
Create realistic cascading failure scenarios across RDBMS, Redis cache, APIs, and MCP hosts.

## AI RCA Prompt
Generate structured root-cause analysis drafts from recent raw signals and incident metadata.


# Design Decisions

## Why PostgreSQL?
Transactional consistency for WorkItem lifecycle and RCA records.

## Why MongoDB?
Efficient append-only raw signal ingestion and flexible schemas.

## Why Redis?
Low-latency dashboard reads and hot-path metrics.

## Why FastAPI?
Async-native architecture with automatic OpenAPI documentation.

## Why asyncio.Queue?
Decouples ingestion throughput from persistence latency.

## Troubleshooting

### Docker Port Issues (Windows/WSL)
If localhost:3000 returns ERR_EMPTY_RESPONSE:

```bash
wsl --shutdown
docker compose down
docker compose up --build


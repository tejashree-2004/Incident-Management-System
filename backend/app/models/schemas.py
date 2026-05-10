"""
Domain models and Pydantic schemas for IMS.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class ComponentType(str, Enum):
    API = "API"
    MCP_HOST = "MCP_HOST"
    DISTRIBUTED_CACHE = "DISTRIBUTED_CACHE"
    ASYNC_QUEUE = "ASYNC_QUEUE"
    RDBMS = "RDBMS"
    NOSQL = "NOSQL"


class Severity(str, Enum):
    P0 = "P0"   # Critical
    P1 = "P1"   # High
    P2 = "P2"   # Medium
    P3 = "P3"   # Low


class WorkItemStatus(str, Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class RootCauseCategory(str, Enum):
    INFRASTRUCTURE = "INFRASTRUCTURE"
    APPLICATION_BUG = "APPLICATION_BUG"
    CONFIGURATION = "CONFIGURATION"
    CAPACITY = "CAPACITY"
    DEPENDENCY = "DEPENDENCY"
    HUMAN_ERROR = "HUMAN_ERROR"
    UNKNOWN = "UNKNOWN"


class SignalType(str, Enum):
    ERROR = "ERROR"
    LATENCY_SPIKE = "LATENCY_SPIKE"
    TIMEOUT = "TIMEOUT"
    CRASH = "CRASH"
    DEGRADED = "DEGRADED"


# ---------------------------------------------------------------------------
# Inbound signal (what producers POST to /ingest)
# ---------------------------------------------------------------------------

class SignalPayload(BaseModel):
    component_id: str = Field(..., description="e.g. CACHE_CLUSTER_01")
    component_type: ComponentType
    signal_type: SignalType
    message: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class BulkSignalPayload(BaseModel):
    signals: list[SignalPayload] = Field(..., max_length=1000)


# ---------------------------------------------------------------------------
# Work Item
# ---------------------------------------------------------------------------

class RCASchema(BaseModel):
    incident_start: datetime
    incident_end: datetime
    root_cause_category: RootCauseCategory
    root_cause_description: str = Field(..., min_length=10)
    fix_applied: str = Field(..., min_length=10)
    prevention_steps: str = Field(..., min_length=10)
    submitted_by: str = Field(default="operator")
    submitted_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def mttr_seconds(self) -> float:
        return (self.incident_end - self.incident_start).total_seconds()


class WorkItemCreate(BaseModel):
    component_id: str
    component_type: ComponentType
    severity: Severity
    title: str
    signal_ids: list[str] = Field(default_factory=list)


class WorkItemUpdate(BaseModel):
    status: Optional[WorkItemStatus] = None
    assigned_to: Optional[str] = None
    notes: Optional[str] = None


class WorkItemResponse(BaseModel):
    id: str
    component_id: str
    component_type: ComponentType
    severity: Severity
    title: str
    status: WorkItemStatus
    signal_count: int
    assigned_to: Optional[str] = None
    notes: Optional[str] = None
    rca: Optional[dict] = None
    mttr_seconds: Optional[float] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RCASubmit(BaseModel):
    rca: RCASchema


# ---------------------------------------------------------------------------
# Replay (extra feature)
# ---------------------------------------------------------------------------

class ReplayRequest(BaseModel):
    scenario: str = Field(..., description="Name of a predefined failure scenario")
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=10.0)


# ---------------------------------------------------------------------------
# WebSocket push event
# ---------------------------------------------------------------------------

class WSEvent(BaseModel):
    event: str  # "signal_ingested" | "work_item_created" | "work_item_updated" | "metrics"
    payload: dict[str, Any]
    ts: datetime = Field(default_factory=datetime.utcnow)

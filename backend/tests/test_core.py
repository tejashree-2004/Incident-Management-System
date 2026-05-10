"""
Unit Tests – RCA validation, state machine, and alert strategy.
Run with: pytest backend/tests/ -v
"""
from __future__ import annotations

import pytest
from datetime import datetime, timedelta, timezone

from app.models.schemas import (
    ComponentType,
    RCASchema,
    RootCauseCategory,
    SignalPayload,
    SignalType,
    WorkItemStatus,
)
from app.services.alert_strategy import get_alert_strategy
from app.services.state_machine import WorkItemStateError, transition


# ---------------------------------------------------------------------------
# State Machine Tests
# ---------------------------------------------------------------------------

class TestStateMachine:
    def test_open_to_investigating(self):
        result = transition(WorkItemStatus.OPEN, WorkItemStatus.INVESTIGATING)
        assert result == WorkItemStatus.INVESTIGATING

    def test_investigating_to_resolved(self):
        result = transition(WorkItemStatus.INVESTIGATING, WorkItemStatus.RESOLVED)
        assert result == WorkItemStatus.RESOLVED

    def test_resolved_to_closed_with_rca(self):
        result = transition(WorkItemStatus.RESOLVED, WorkItemStatus.CLOSED, has_rca=True)
        assert result == WorkItemStatus.CLOSED

    def test_resolved_to_closed_without_rca_raises(self):
        with pytest.raises(WorkItemStateError, match="Root Cause Analysis"):
            transition(WorkItemStatus.RESOLVED, WorkItemStatus.CLOSED, has_rca=False)

    def test_open_cannot_resolve_directly(self):
        with pytest.raises(WorkItemStateError):
            transition(WorkItemStatus.OPEN, WorkItemStatus.RESOLVED)

    def test_open_cannot_close_directly(self):
        with pytest.raises(WorkItemStateError):
            transition(WorkItemStatus.OPEN, WorkItemStatus.CLOSED, has_rca=True)

    def test_closed_is_terminal(self):
        with pytest.raises(WorkItemStateError):
            transition(WorkItemStatus.CLOSED, WorkItemStatus.INVESTIGATING)

    def test_closed_cannot_resolve(self):
        with pytest.raises(WorkItemStateError):
            transition(WorkItemStatus.CLOSED, WorkItemStatus.RESOLVED)


# ---------------------------------------------------------------------------
# RCA Validation Tests
# ---------------------------------------------------------------------------

class TestRCAValidation:
    def _make_rca(self, **overrides) -> dict:
        base = {
            "incident_start": datetime(2024, 1, 1, 10, 0, tzinfo=timezone.utc),
            "incident_end": datetime(2024, 1, 1, 11, 30, tzinfo=timezone.utc),
            "root_cause_category": RootCauseCategory.INFRASTRUCTURE,
            "root_cause_description": "Primary database node ran out of disk space.",
            "fix_applied": "Deleted old WAL files and expanded EBS volume by 100GB.",
            "prevention_steps": "Add disk usage alert at 80%. Enable auto-scaling for EBS.",
        }
        base.update(overrides)
        return base

    def test_valid_rca(self):
        rca = RCASchema(**self._make_rca())
        assert rca.mttr_seconds == 5400.0  # 1.5 hours

    def test_rca_requires_root_cause_description(self):
        with pytest.raises(Exception):
            RCASchema(**self._make_rca(root_cause_description="short"))

    def test_rca_requires_fix_applied(self):
        with pytest.raises(Exception):
            RCASchema(**self._make_rca(fix_applied="fix"))

    def test_rca_requires_prevention_steps(self):
        with pytest.raises(Exception):
            RCASchema(**self._make_rca(prevention_steps="do better"))

    def test_mttr_calculation(self):
        start = datetime(2024, 6, 1, 9, 0, tzinfo=timezone.utc)
        end = datetime(2024, 6, 1, 9, 45, tzinfo=timezone.utc)
        rca = RCASchema(**self._make_rca(incident_start=start, incident_end=end))
        assert rca.mttr_seconds == 2700.0  # 45 minutes


# ---------------------------------------------------------------------------
# Alert Strategy Tests
# ---------------------------------------------------------------------------

class TestAlertStrategy:
    def _signal(self, component_type: ComponentType, signal_type: SignalType) -> SignalPayload:
        return SignalPayload(
            component_id="TEST_01",
            component_type=component_type,
            signal_type=signal_type,
            message="test",
        )

    def test_rdbms_always_p0(self):
        strategy = get_alert_strategy(ComponentType.RDBMS)
        signal = self._signal(ComponentType.RDBMS, SignalType.CRASH)
        from app.models.schemas import Severity
        assert strategy.determine_severity(signal) == Severity.P0

    def test_cache_always_p2(self):
        strategy = get_alert_strategy(ComponentType.DISTRIBUTED_CACHE)
        signal = self._signal(ComponentType.DISTRIBUTED_CACHE, SignalType.ERROR)
        from app.models.schemas import Severity
        assert strategy.determine_severity(signal) == Severity.P2

    def test_api_latency_spike_is_p2(self):
        strategy = get_alert_strategy(ComponentType.API)
        signal = self._signal(ComponentType.API, SignalType.LATENCY_SPIKE)
        from app.models.schemas import Severity
        assert strategy.determine_severity(signal) == Severity.P2

    def test_api_crash_is_p1(self):
        strategy = get_alert_strategy(ComponentType.API)
        signal = self._signal(ComponentType.API, SignalType.CRASH)
        from app.models.schemas import Severity
        assert strategy.determine_severity(signal) == Severity.P1

    def test_mcp_host_is_p1(self):
        strategy = get_alert_strategy(ComponentType.MCP_HOST)
        signal = self._signal(ComponentType.MCP_HOST, SignalType.ERROR)
        from app.models.schemas import Severity
        assert strategy.determine_severity(signal) == Severity.P1

    def test_title_contains_severity(self):
        strategy = get_alert_strategy(ComponentType.RDBMS)
        signal = self._signal(ComponentType.RDBMS, SignalType.CRASH)
        title = strategy.format_title(signal)
        assert "[P0]" in title
        assert "TEST_01" in title

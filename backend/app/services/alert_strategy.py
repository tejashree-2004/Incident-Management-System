"""
Alerting Strategy Pattern.

Each ComponentType maps to a concrete AlertStrategy that decides:
  - which Severity to assign
  - how to format the Work Item title

Adding a new component type = add a new strategy class.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.models.schemas import ComponentType, Severity, SignalPayload


class AlertStrategy(ABC):
    """Base strategy – defines the alerting contract."""

    @abstractmethod
    def determine_severity(self, signal: SignalPayload) -> Severity:
        ...

    @abstractmethod
    def format_title(self, signal: SignalPayload) -> str:
        ...


# ---------------------------------------------------------------------------
# Concrete strategies
# ---------------------------------------------------------------------------

class RDBMSAlertStrategy(AlertStrategy):
    """Database failures are always P0 – system cannot function without them."""

    def determine_severity(self, signal: SignalPayload) -> Severity:
        return Severity.P0

    def format_title(self, signal: SignalPayload) -> str:
        return f"[P0] RDBMS Failure – {signal.component_id}: {signal.signal_type.value}"


class MCPHostAlertStrategy(AlertStrategy):
    """MCP Host failures are P1 – serious but partial degradation possible."""

    def determine_severity(self, signal: SignalPayload) -> Severity:
        return Severity.P1

    def format_title(self, signal: SignalPayload) -> str:
        return f"[P1] MCP Host Degraded – {signal.component_id}: {signal.signal_type.value}"


class APIAlertStrategy(AlertStrategy):
    """API failures are P1 unless it's a mere latency spike (P2)."""

    def determine_severity(self, signal: SignalPayload) -> Severity:
        from app.models.schemas import SignalType
        if signal.signal_type == SignalType.LATENCY_SPIKE:
            return Severity.P2
        return Severity.P1

    def format_title(self, signal: SignalPayload) -> str:
        sev = self.determine_severity(signal)
        return f"[{sev.value}] API Issue – {signal.component_id}: {signal.signal_type.value}"


class CacheAlertStrategy(AlertStrategy):
    """Cache failures are P2 – system can fall back to DB reads."""

    def determine_severity(self, signal: SignalPayload) -> Severity:
        return Severity.P2

    def format_title(self, signal: SignalPayload) -> str:
        return f"[P2] Cache Failure – {signal.component_id}: {signal.signal_type.value}"


class AsyncQueueAlertStrategy(AlertStrategy):
    """Queue degradation is P1 – async consumers stall."""

    def determine_severity(self, signal: SignalPayload) -> Severity:
        return Severity.P1

    def format_title(self, signal: SignalPayload) -> str:
        return f"[P1] Queue Degraded – {signal.component_id}: {signal.signal_type.value}"


class NoSQLAlertStrategy(AlertStrategy):
    """NoSQL failures are P2 unless it's a crash (P1)."""

    def determine_severity(self, signal: SignalPayload) -> Severity:
        from app.models.schemas import SignalType
        if signal.signal_type == SignalType.CRASH:
            return Severity.P1
        return Severity.P2

    def format_title(self, signal: SignalPayload) -> str:
        sev = self.determine_severity(signal)
        return f"[{sev.value}] NoSQL Issue – {signal.component_id}: {signal.signal_type.value}"


# ---------------------------------------------------------------------------
# Strategy Registry – maps ComponentType → Strategy
# ---------------------------------------------------------------------------

_STRATEGY_MAP: dict[ComponentType, AlertStrategy] = {
    ComponentType.RDBMS: RDBMSAlertStrategy(),
    ComponentType.MCP_HOST: MCPHostAlertStrategy(),
    ComponentType.API: APIAlertStrategy(),
    ComponentType.DISTRIBUTED_CACHE: CacheAlertStrategy(),
    ComponentType.ASYNC_QUEUE: AsyncQueueAlertStrategy(),
    ComponentType.NOSQL: NoSQLAlertStrategy(),
}


def get_alert_strategy(component_type: ComponentType) -> AlertStrategy:
    """Return the correct strategy for a given component type."""
    strategy = _STRATEGY_MAP.get(component_type)
    if strategy is None:
        raise ValueError(f"No alert strategy registered for: {component_type}")
    return strategy

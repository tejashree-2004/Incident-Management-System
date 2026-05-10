"""
Work Item State Machine Pattern.

Valid transitions:
  OPEN → INVESTIGATING
  INVESTIGATING → RESOLVED
  RESOLVED → CLOSED  (only if RCA is attached)

Invalid transitions raise WorkItemStateError.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.models.schemas import WorkItemStatus


class WorkItemStateError(Exception):
    """Raised on illegal state transitions."""
    pass


class WorkItemState(ABC):
    """Abstract state – each concrete class represents one lifecycle stage."""

    @property
    @abstractmethod
    def status(self) -> WorkItemStatus:
        ...

    @abstractmethod
    def acknowledge(self) -> "WorkItemState":
        """OPEN → INVESTIGATING"""
        ...

    @abstractmethod
    def resolve(self) -> "WorkItemState":
        """INVESTIGATING → RESOLVED"""
        ...

    @abstractmethod
    def close(self, has_rca: bool) -> "WorkItemState":
        """RESOLVED → CLOSED (requires RCA)"""
        ...

    def _illegal(self, transition: str) -> WorkItemStateError:
        return WorkItemStateError(
            f"Cannot '{transition}' a Work Item that is currently {self.status.value}"
        )


class OpenState(WorkItemState):
    @property
    def status(self) -> WorkItemStatus:
        return WorkItemStatus.OPEN

    def acknowledge(self) -> WorkItemState:
        return InvestigatingState()

    def resolve(self) -> WorkItemState:
        raise self._illegal("resolve")

    def close(self, has_rca: bool) -> WorkItemState:
        raise self._illegal("close")


class InvestigatingState(WorkItemState):
    @property
    def status(self) -> WorkItemStatus:
        return WorkItemStatus.INVESTIGATING

    def acknowledge(self) -> WorkItemState:
        raise self._illegal("acknowledge")

    def resolve(self) -> WorkItemState:
        return ResolvedState()

    def close(self, has_rca: bool) -> WorkItemState:
        raise self._illegal("close")


class ResolvedState(WorkItemState):
    @property
    def status(self) -> WorkItemStatus:
        return WorkItemStatus.RESOLVED

    def acknowledge(self) -> WorkItemState:
        raise self._illegal("acknowledge")

    def resolve(self) -> WorkItemState:
        raise self._illegal("resolve")

    def close(self, has_rca: bool) -> WorkItemState:
        if not has_rca:
            raise WorkItemStateError(
                "Cannot CLOSE a Work Item without a completed Root Cause Analysis."
            )
        return ClosedState()


class ClosedState(WorkItemState):
    @property
    def status(self) -> WorkItemStatus:
        return WorkItemStatus.CLOSED

    def acknowledge(self) -> WorkItemState:
        raise self._illegal("acknowledge")

    def resolve(self) -> WorkItemState:
        raise self._illegal("resolve")

    def close(self, has_rca: bool) -> WorkItemState:
        raise self._illegal("close")


# ---------------------------------------------------------------------------
# State factory
# ---------------------------------------------------------------------------

_STATE_MAP: dict[WorkItemStatus, WorkItemState] = {
    WorkItemStatus.OPEN: OpenState(),
    WorkItemStatus.INVESTIGATING: InvestigatingState(),
    WorkItemStatus.RESOLVED: ResolvedState(),
    WorkItemStatus.CLOSED: ClosedState(),
}


def get_state(status: WorkItemStatus) -> WorkItemState:
    return _STATE_MAP[status]


def transition(
    current_status: WorkItemStatus,
    target_status: WorkItemStatus,
    has_rca: bool = False,
) -> WorkItemStatus:
    """
    Attempt a state transition. Returns the new status or raises WorkItemStateError.
    """
    state = get_state(current_status)

    if target_status == WorkItemStatus.INVESTIGATING:
        new_state = state.acknowledge()
    elif target_status == WorkItemStatus.RESOLVED:
        new_state = state.resolve()
    elif target_status == WorkItemStatus.CLOSED:
        new_state = state.close(has_rca)
    else:
        raise WorkItemStateError(f"Unknown target status: {target_status}")

    return new_state.status

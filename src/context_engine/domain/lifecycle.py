"""Deterministic investigation lifecycle domain rules."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from types import MappingProxyType
from typing import Mapping
from uuid import UUID


class InvestigationState(StrEnum):
    CREATED = "created"
    INVESTIGATING = "investigating"
    BLOCKED = "blocked"
    READY_FOR_PLAN = "ready_for_plan"
    COMPLETE = "complete"


class BlockerCategory(StrEnum):
    EVIDENCE = "evidence"
    ACTION = "action"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Blocker:
    category: BlockerCategory
    reason: str
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError("blocker reason must not be empty")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("blocker timestamp must be timezone-aware")
        object.__setattr__(
            self, "created_at", self.created_at.astimezone(timezone.utc)
        )


@dataclass(frozen=True, slots=True)
class LifecycleTransition:
    investigation_id: UUID
    prior_state: InvestigationState | None
    new_state: InvestigationState
    transitioned_at: datetime
    reason: str | None = None
    blocker: Blocker | None = None
    metadata: Mapping[str, str] = MappingProxyType({})

    def __post_init__(self) -> None:
        if self.transitioned_at.tzinfo is None or self.transitioned_at.utcoffset() is None:
            raise ValueError("transition timestamp must be timezone-aware")
        object.__setattr__(
            self, "transitioned_at", self.transitioned_at.astimezone(timezone.utc)
        )
        if self.reason is not None and not self.reason.strip():
            object.__setattr__(self, "reason", None)
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))

        if self.new_state is InvestigationState.BLOCKED and self.blocker is None:
            raise ValueError("blocked state requires a blocker")
        if self.new_state is not InvestigationState.BLOCKED and self.blocker is not None:
            raise ValueError("blocker is only valid when entering blocked state")
        if self.new_state is InvestigationState.READY_FOR_PLAN and (
            self.reason is None or not self.reason.strip()
        ):
            raise ValueError("ready_for_plan requires a readiness reason")


VALID_TRANSITIONS: Mapping[InvestigationState, frozenset[InvestigationState]] = {
    InvestigationState.CREATED: frozenset({InvestigationState.INVESTIGATING}),
    InvestigationState.INVESTIGATING: frozenset(
        {InvestigationState.BLOCKED, InvestigationState.READY_FOR_PLAN}
    ),
    InvestigationState.BLOCKED: frozenset({InvestigationState.INVESTIGATING}),
    InvestigationState.READY_FOR_PLAN: frozenset(
        {InvestigationState.INVESTIGATING, InvestigationState.COMPLETE}
    ),
    InvestigationState.COMPLETE: frozenset(),
}


def validate_transition(
    prior_state: InvestigationState,
    new_state: InvestigationState,
    *,
    reason: str | None = None,
    blocker: Blocker | None = None,
) -> None:
    if new_state not in VALID_TRANSITIONS[prior_state]:
        raise ValueError(
            f"invalid investigation transition: {prior_state.value} -> {new_state.value}"
        )
    LifecycleTransition(
        investigation_id=UUID(int=0),
        prior_state=prior_state,
        new_state=new_state,
        transitioned_at=datetime.now(timezone.utc),
        reason=reason,
        blocker=blocker,
    )

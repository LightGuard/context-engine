"""Core Context Engine domain models.

These types contain domain semantics only. They deliberately know nothing about
SQLite, persistence adapters, repositories, or transport protocols.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Mapping
from enum import Enum
from uuid import UUID, uuid4

from context_engine.domain.work_item import WorkItemIntent


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


def _new_id() -> UUID:
    return uuid4()


def _immutable_mapping(value: Mapping[str, str] | None) -> Mapping[str, str]:
    if value is None:
        return MappingProxyType({})
    return MappingProxyType(dict(value))


@dataclass(frozen=True, slots=True)
class Entity:
    entity_type: str
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)
    attributes: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.entity_type.strip():
            raise ValueError("entity_type must not be empty")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))
        object.__setattr__(self, "attributes", _immutable_mapping(self.attributes))


@dataclass(frozen=True, slots=True)
class Relationship:
    source_id: UUID
    relationship_type: str
    target_id: UUID
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not self.relationship_type.strip():
            raise ValueError("relationship_type must not be empty")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))


@dataclass(frozen=True, slots=True)
class Provenance:
    """Required origin and repository-state identity for durable knowledge."""

    source_type: str
    source_id: str | None = None
    repository_id: str | None = None
    repository_state: str | None = None
    location: str | None = None
    content_hash: str | None = None

    def __post_init__(self) -> None:
        if not self.source_type.strip():
            raise ValueError("source_type must not be empty")
        if self.source_id is None or not self.source_id.strip():
            raise ValueError("provenance requires source_id")
        if self.repository_id is None or not self.repository_id.strip():
            raise ValueError("provenance requires repository_id")
        if self.repository_state is None or not self.repository_state.strip():
            raise ValueError("provenance requires repository_state")


@dataclass(frozen=True, slots=True)
class Investigation:
    intent: WorkItemIntent
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)
    context_id: UUID | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "created_at", _require_utc(self.created_at))


@dataclass(frozen=True, slots=True)
class Observation:
    content: str
    provenance: tuple[Provenance, ...]
    id: UUID = field(default_factory=_new_id)
    observed_at: datetime = field(default_factory=_utc_now)
    observer_type: str = "unknown"

    def __post_init__(self) -> None:
        if not self.content.strip():
            raise ValueError("observation content must not be empty")
        if not self.provenance:
            raise ValueError("observation requires provenance")
        if not self.observer_type.strip():
            raise ValueError("observer_type must not be empty")
        object.__setattr__(self, "observed_at", _require_utc(self.observed_at))
        object.__setattr__(self, "provenance", tuple(self.provenance))


@dataclass(frozen=True, slots=True)
class Evidence:
    provenance: Provenance
    id: UUID = field(default_factory=_new_id)
    captured_at: datetime = field(default_factory=_utc_now)
    content: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "captured_at", _require_utc(self.captured_at))


class FindingStatus(str, Enum):
    UNRESOLVED = "unresolved"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class FindingStatusChange:
    finding_id: UUID
    new_status: FindingStatus
    prior_status: FindingStatus | None
    changed_at: datetime = field(default_factory=_utc_now)
    evidence_ids: tuple[UUID, ...] = ()
    id: UUID = field(default_factory=_new_id)

    def __post_init__(self) -> None:
        if not isinstance(self.new_status, FindingStatus):
            raise ValueError("new_status must be a FindingStatus")
        if self.prior_status is not None and not isinstance(self.prior_status, FindingStatus):
            raise ValueError("prior_status must be a FindingStatus or None")
        object.__setattr__(self, "changed_at", _require_utc(self.changed_at))
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))


@dataclass(frozen=True, slots=True)
class Finding:
    statement: str
    investigation_id: UUID | None = None
    explanation: str | None = None
    status: FindingStatus = FindingStatus.UNRESOLVED
    observation_ids: tuple[UUID, ...] = ()
    evidence_ids: tuple[UUID, ...] = ()
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not self.statement.strip():
            raise ValueError("finding statement must not be empty")
        if not self.evidence_ids:
            raise ValueError("finding requires at least one supporting evidence reference")
        if not isinstance(self.status, FindingStatus):
            raise ValueError("finding status must be a FindingStatus")
        if self.explanation is not None and not self.explanation.strip():
            raise ValueError("finding explanation must not be empty when provided")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))
        object.__setattr__(self, "observation_ids", tuple(dict.fromkeys(self.observation_ids)))
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))


@dataclass(frozen=True, slots=True)
class Affordance:
    action: str
    rationale: str
    investigation_id: UUID
    generation_context: str
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)
    action_key: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("action", self.action),
            ("rationale", self.rationale),
            ("generation_context", self.generation_context),
        ):
            if not value.strip():
                raise ValueError(f"{name} must not be empty")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))

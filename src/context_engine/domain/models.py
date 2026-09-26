"""Core Context Engine domain models.

These types contain domain semantics only. They deliberately know nothing about
SQLite, persistence adapters, repositories, or transport protocols.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Mapping
from uuid import UUID, uuid4


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


def _new_id() -> UUID:
    # Python 3.12 has no stdlib UUIDv7 generator. UUIDv4 is therefore the
    # dependency-free MVP choice; the identifier remains opaque to the domain.
    return uuid4()


def _immutable_mapping(value: Mapping[str, str] | None) -> Mapping[str, str]:
    if value is None:
        return MappingProxyType({})
    return MappingProxyType(dict(value))


@dataclass(frozen=True, slots=True)
class Entity:
    """A generic durable object known to the engine."""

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
    """A directed, historically durable assertion between domain objects."""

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
    """Domain-level information identifying the source of knowledge."""

    source_type: str
    source_id: str | None = None
    location: str | None = None
    content_hash: str | None = None

    def __post_init__(self) -> None:
        if not self.source_type.strip():
            raise ValueError("source_type must not be empty")
        if self.source_id is None and self.location is None:
            raise ValueError("provenance requires source_id or location")


@dataclass(frozen=True, slots=True)
class Investigation:
    """Durable identity and intent for an investigation."""

    intent: str
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)
    context_id: UUID | None = None

    def __post_init__(self) -> None:
        if not self.intent.strip():
            raise ValueError("intent must not be empty")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))


@dataclass(frozen=True, slots=True)
class Observation:
    """A recorded observation, explicitly distinct from interpretation."""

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
    """Traceable source material that can support an observation or finding."""

    provenance: Provenance
    id: UUID = field(default_factory=_new_id)
    captured_at: datetime = field(default_factory=_utc_now)
    content: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "captured_at", _require_utc(self.captured_at))


@dataclass(frozen=True, slots=True)
class Finding:
    """An interpretation derived from recorded observations and/or evidence."""

    statement: str
    observation_ids: tuple[UUID, ...] = ()
    evidence_ids: tuple[UUID, ...] = ()
    id: UUID = field(default_factory=_new_id)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not self.statement.strip():
            raise ValueError("finding statement must not be empty")
        if not self.observation_ids and not self.evidence_ids:
            raise ValueError("finding requires at least one observation or evidence reference")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))
        object.__setattr__(self, "observation_ids", tuple(self.observation_ids))
        object.__setattr__(self, "evidence_ids", tuple(self.evidence_ids))


@dataclass(frozen=True, slots=True)
class Affordance:
    """A deterministic description of an available investigation action.

    Execution state is intentionally absent. Selection and execution activity
    belong to investigation action records rather than mutating this record.
    """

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

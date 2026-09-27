"""Investigation knowledge-state domain models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from context_engine.domain.models import Provenance


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


class KnowledgeCategory(str, Enum):
    FACT = "fact"
    HYPOTHESIS = "hypothesis"
    UNKNOWN = "unknown"


class QuestionStatus(str, Enum):
    OPEN = "open"
    RESOLVED = "resolved"


class ActionStatus(str, Enum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class KnowledgeItem:
    """Current knowledge assertion for one investigation."""

    investigation_id: UUID
    category: KnowledgeCategory
    statement: str
    evidence_ids: tuple[UUID, ...] = ()
    finding_ids: tuple[UUID, ...] = ()
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not self.statement.strip():
            raise ValueError("knowledge statement must not be empty")
        if not isinstance(self.category, KnowledgeCategory):
            raise ValueError("knowledge category must be a KnowledgeCategory")
        if self.category is KnowledgeCategory.FACT and not self.evidence_ids:
            raise ValueError("facts require at least one supporting evidence reference")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))
        object.__setattr__(self, "finding_ids", tuple(dict.fromkeys(self.finding_ids)))


@dataclass(frozen=True, slots=True)
class KnowledgeStateChange:
    """One append-only knowledge-state assertion/change."""

    knowledge_id: UUID
    investigation_id: UUID
    new_category: KnowledgeCategory
    prior_category: KnowledgeCategory | None
    changed_at: datetime = field(default_factory=_utc_now)
    evidence_ids: tuple[UUID, ...] = ()
    finding_ids: tuple[UUID, ...] = ()
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        if not isinstance(self.new_category, KnowledgeCategory):
            raise ValueError("new category must be a KnowledgeCategory")
        if self.prior_category is not None and not isinstance(
            self.prior_category, KnowledgeCategory
        ):
            raise ValueError("prior category must be a KnowledgeCategory or None")
        object.__setattr__(self, "changed_at", _require_utc(self.changed_at))
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))
        object.__setattr__(self, "finding_ids", tuple(dict.fromkeys(self.finding_ids)))


@dataclass(frozen=True, slots=True)
class InvestigationQuestion:
    """A first-class question retained after it is resolved."""

    investigation_id: UUID
    text: str
    status: QuestionStatus = QuestionStatus.OPEN
    evidence_ids: tuple[UUID, ...] = ()
    finding_ids: tuple[UUID, ...] = ()
    knowledge_ids: tuple[UUID, ...] = ()
    resolved_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("question text must not be empty")
        if not isinstance(self.status, QuestionStatus):
            raise ValueError("question status must be a QuestionStatus")
        if self.status is QuestionStatus.RESOLVED:
            if self.resolved_at is None:
                raise ValueError("resolved questions require resolved_at")
            if not (self.evidence_ids or self.finding_ids or self.knowledge_ids):
                raise ValueError("resolved questions require at least one resolution reference")
        elif self.resolved_at is not None:
            raise ValueError("open questions cannot have resolved_at")
        object.__setattr__(self, "created_at", _require_utc(self.created_at))
        if self.resolved_at is not None:
            object.__setattr__(self, "resolved_at", _require_utc(self.resolved_at))
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))
        object.__setattr__(self, "finding_ids", tuple(dict.fromkeys(self.finding_ids)))
        object.__setattr__(self, "knowledge_ids", tuple(dict.fromkeys(self.knowledge_ids)))


@dataclass(frozen=True, slots=True)
class InvestigationAction:
    """Historical record of an investigation action; not an execution engine."""

    investigation_id: UUID
    action_type: str
    started_at: datetime
    outcome: str
    provenance: Provenance
    status: ActionStatus = ActionStatus.COMPLETED
    completed_at: datetime | None = None
    evidence_ids: tuple[UUID, ...] = ()
    finding_ids: tuple[UUID, ...] = ()
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        if not self.action_type.strip():
            raise ValueError("action_type must not be empty")
        if not self.outcome.strip():
            raise ValueError("outcome must not be empty")
        if not isinstance(self.status, ActionStatus):
            raise ValueError("action status must be an ActionStatus")
        object.__setattr__(self, "started_at", _require_utc(self.started_at))
        if self.completed_at is not None:
            object.__setattr__(self, "completed_at", _require_utc(self.completed_at))
        if self.status in (ActionStatus.COMPLETED, ActionStatus.FAILED) and self.completed_at is None:
            raise ValueError("completed or failed actions require completed_at")
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValueError("completed_at must not precede started_at")
        object.__setattr__(self, "evidence_ids", tuple(dict.fromkeys(self.evidence_ids)))
        object.__setattr__(self, "finding_ids", tuple(dict.fromkeys(self.finding_ids)))


@dataclass(frozen=True, slots=True)
class SnapshotBudget:
    """Explicit record budget for bounded investigation retrieval."""

    max_records: int = 50

    def __post_init__(self) -> None:
        if self.max_records <= 0:
            raise ValueError("max_records must be greater than zero")


@dataclass(frozen=True, slots=True)
class InvestigationContextSnapshot:
    """Bounded, purpose-specific investigation context."""

    facts: tuple[KnowledgeItem, ...]
    hypotheses: tuple[KnowledgeItem, ...]
    unknowns: tuple[KnowledgeItem, ...]
    open_questions: tuple[InvestigationQuestion, ...]
    findings: tuple[UUID, ...]
    evidence: tuple[UUID, ...]
    actions: tuple[InvestigationAction, ...]
    truncated: bool = False

    @property
    def record_count(self) -> int:
        return sum(
            (
                len(self.facts),
                len(self.hypotheses),
                len(self.unknowns),
                len(self.open_questions),
                len(self.findings),
                len(self.evidence),
                len(self.actions),
            )
        )

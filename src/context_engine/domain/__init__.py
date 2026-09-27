"""Core domain vocabulary for Context Engine."""

from context_engine.domain.lifecycle import (
    Blocker,
    BlockerCategory,
    InvestigationState,
    LifecycleTransition,
    VALID_TRANSITIONS,
    validate_transition,
)
from context_engine.domain.knowledge import (
    ActionStatus,
    InvestigationAction,
    InvestigationContextSnapshot,
    InvestigationQuestion,
    KnowledgeCategory,
    KnowledgeItem,
    KnowledgeStateChange,
    QuestionStatus,
    SnapshotBudget,
)
from context_engine.domain.models import (
    Affordance,
    Entity,
    Evidence,
    Finding,
    FindingStatus,
    FindingStatusChange,
    Investigation,
    Observation,
    Provenance,
    Relationship,
)
from context_engine.domain.work_item import (
    CURRENT_INTENT_SCHEMA_VERSION,
    AcceptanceCriterion,
    WorkItemIntent,
)

__all__ = [
    "AcceptanceCriterion",
    "ActionStatus",
    "InvestigationAction",
    "InvestigationContextSnapshot",
    "InvestigationQuestion",
    "KnowledgeCategory",
    "KnowledgeItem",
    "KnowledgeStateChange",
    "Affordance",
    "Blocker",
    "BlockerCategory",
    "CURRENT_INTENT_SCHEMA_VERSION",
    "Entity",
    "Evidence",
    "Finding",
    "FindingStatus",
    "FindingStatusChange",
    "Investigation",
    "InvestigationState",
    "LifecycleTransition",
    "Observation",
    "Provenance",
    "Relationship",
    "QuestionStatus",
    "SnapshotBudget",
    "VALID_TRANSITIONS",
    "WorkItemIntent",
    "validate_transition",
]

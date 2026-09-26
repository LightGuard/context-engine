"""Core domain vocabulary for Context Engine."""

from context_engine.domain.lifecycle import (
    Blocker,
    BlockerCategory,
    InvestigationState,
    LifecycleTransition,
    VALID_TRANSITIONS,
    validate_transition,
)
from context_engine.domain.models import (
    Affordance,
    Entity,
    Evidence,
    Finding,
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
    "Affordance",
    "Blocker",
    "BlockerCategory",
    "CURRENT_INTENT_SCHEMA_VERSION",
    "Entity",
    "Evidence",
    "Finding",
    "Investigation",
    "InvestigationState",
    "LifecycleTransition",
    "Observation",
    "Provenance",
    "Relationship",
    "VALID_TRANSITIONS",
    "WorkItemIntent",
    "validate_transition",
]

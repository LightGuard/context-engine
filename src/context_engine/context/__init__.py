"""Agent-facing bounded context projection."""

from context_engine.context.snapshot import (
    ContextBudget,
    ContextSnapshot,
    ContextSnapshotProjector,
    SnapshotContext,
)

__all__ = [
    "ContextBudget",
    "ContextSnapshot",
    "ContextSnapshotProjector",
    "SnapshotContext",
]

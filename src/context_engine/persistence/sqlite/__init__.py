"""SQLite persistence adapter."""

from context_engine.persistence.sqlite.affordances import SQLiteAffordanceRepository
from context_engine.persistence.sqlite.database import SQLiteDatabase, SQLitePersistenceError
from context_engine.persistence.sqlite.graph import (
    INITIAL_RELATIONSHIP_TYPES,
    MAX_TRAVERSAL_DEPTH,
    SQLiteGraphRepository,
    TraversalStep,
)
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository
from context_engine.persistence.sqlite.investigations import SQLiteInvestigationRepository
from context_engine.persistence.sqlite.lifecycle import SQLiteInvestigationLifecycleRepository
from context_engine.persistence.sqlite.knowledge import SQLiteInvestigationKnowledgeRepository

__all__ = [
    "SQLiteAffordanceRepository",
    "INITIAL_RELATIONSHIP_TYPES",
    "MAX_TRAVERSAL_DEPTH",
    "SQLiteDatabase",
    "SQLiteGraphRepository",
    "SQLiteInvestigationKnowledgeRepository",
    "SQLiteInvestigationLifecycleRepository",
    "SQLiteInvestigationRepository",
    "SQLitePersistenceError",
    "SQLiteProvenanceRepository",
    "TraversalStep",
]

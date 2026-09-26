"""SQLite persistence adapter."""

from context_engine.persistence.sqlite.database import SQLiteDatabase, SQLitePersistenceError
from context_engine.persistence.sqlite.graph import (
    INITIAL_RELATIONSHIP_TYPES,
    MAX_TRAVERSAL_DEPTH,
    SQLiteGraphRepository,
    TraversalStep,
)
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository

__all__ = [
    "INITIAL_RELATIONSHIP_TYPES",
    "MAX_TRAVERSAL_DEPTH",
    "SQLiteDatabase",
    "SQLiteGraphRepository",
    "SQLitePersistenceError",
    "SQLiteProvenanceRepository",
    "TraversalStep",
]

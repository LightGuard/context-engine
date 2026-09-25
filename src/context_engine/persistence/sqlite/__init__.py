"""SQLite persistence adapter infrastructure."""

from context_engine.persistence.sqlite.database import SQLiteDatabase, SQLitePersistenceError

__all__ = ["SQLiteDatabase", "SQLitePersistenceError"]

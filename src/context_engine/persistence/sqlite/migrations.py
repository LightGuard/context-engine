"""Self-contained, deterministic SQLite schema migrations."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone


class MigrationError(RuntimeError):
    """Raised when the database schema cannot be migrated safely."""


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    statements: tuple[str, ...]


MIGRATIONS = (
    Migration(
        version=1,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS engine_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
        ),
    ),
    Migration(
        version=2,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS entities (
                id TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL,
                created_at TEXT NOT NULL,
                attributes_json TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS relationships (
                id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL REFERENCES entities(id),
                target_id TEXT NOT NULL REFERENCES entities(id),
                relationship_type TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS relationship_metadata (
                relationship_id TEXT NOT NULL REFERENCES relationships(id),
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                PRIMARY KEY (relationship_id, key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS relationship_provenance (
                relationship_id TEXT NOT NULL REFERENCES relationships(id),
                provenance_type TEXT NOT NULL CHECK (provenance_type IN ('observation', 'evidence')),
                provenance_id TEXT NOT NULL,
                PRIMARY KEY (relationship_id, provenance_type, provenance_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_relationships_source ON relationships(source_id)",
            "CREATE INDEX IF NOT EXISTS idx_relationships_target ON relationships(target_id)",
            "CREATE INDEX IF NOT EXISTS idx_relationships_type ON relationships(relationship_type)",
            "CREATE INDEX IF NOT EXISTS idx_relationship_provenance_source ON relationship_provenance(provenance_type, provenance_id)",
        ),
    ),
)

LATEST_SCHEMA_VERSION = MIGRATIONS[-1].version if MIGRATIONS else 0


def utc_timestamp() -> str:
    """Return a canonical UTC timestamp for persistence."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def apply_migrations(connection: sqlite3.Connection) -> None:
    """Apply all pending migrations, one transaction per migration."""
    _validate_migrations()
    current = int(connection.execute("PRAGMA user_version").fetchone()[0])

    if current < 0:
        raise MigrationError(f"Unsupported negative SQLite schema version: {current}")
    if current > LATEST_SCHEMA_VERSION:
        raise MigrationError(
            f"Unsupported SQLite schema version {current}; "
            f"this build supports through version {LATEST_SCHEMA_VERSION}"
        )

    for migration in MIGRATIONS:
        if migration.version <= current:
            continue
        try:
            connection.execute("BEGIN")
            for statement in migration.statements:
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {migration.version}")
            connection.commit()
            current = migration.version
        except sqlite3.Error as exc:
            connection.rollback()
            raise MigrationError(
                f"Migration {migration.version} failed; schema version remains {current}: {exc}"
            ) from exc


def _validate_migrations() -> None:
    expected = 1
    for migration in MIGRATIONS:
        if migration.version != expected:
            raise MigrationError(
                f"Migration versions must be contiguous; expected {expected}, "
                f"found {migration.version}"
            )
        expected += 1

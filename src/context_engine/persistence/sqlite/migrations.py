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
    Migration(
        version=3,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS observations (
                id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                observer_type TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS observation_provenance (
                observation_id TEXT NOT NULL REFERENCES observations(id),
                source_type TEXT NOT NULL,
                source_id TEXT NOT NULL,
                repository_id TEXT NOT NULL,
                repository_state TEXT NOT NULL,
                location TEXT,
                content_hash TEXT,
                PRIMARY KEY (observation_id, source_type, source_id, repository_id, repository_state, location)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS observation_investigations (
                observation_id TEXT NOT NULL REFERENCES observations(id),
                investigation_id TEXT NOT NULL,
                PRIMARY KEY (observation_id, investigation_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS evidence (
                id TEXT PRIMARY KEY,
                captured_at TEXT NOT NULL,
                content TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS evidence_provenance (
                evidence_id TEXT NOT NULL REFERENCES evidence(id),
                source_type TEXT NOT NULL,
                source_id TEXT NOT NULL,
                repository_id TEXT NOT NULL,
                repository_state TEXT NOT NULL,
                location TEXT,
                content_hash TEXT,
                PRIMARY KEY (evidence_id, source_type, source_id, repository_id, repository_state, location)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS findings (
                id TEXT PRIMARY KEY,
                statement TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS finding_support (
                finding_id TEXT NOT NULL REFERENCES findings(id),
                support_type TEXT NOT NULL CHECK (support_type IN ('observation', 'evidence')),
                support_id TEXT NOT NULL,
                PRIMARY KEY (finding_id, support_type, support_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_observation_provenance_source ON observation_provenance(source_type, source_id)",
            "CREATE INDEX IF NOT EXISTS idx_evidence_provenance_source ON evidence_provenance(source_type, source_id)",
            "CREATE INDEX IF NOT EXISTS idx_observation_investigation ON observation_investigations(investigation_id)",
            "CREATE INDEX IF NOT EXISTS idx_finding_support_source ON finding_support(support_type, support_id)",
        ),
    ),
    Migration(
        version=4,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS investigations (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS work_item_intents (
                investigation_id TEXT PRIMARY KEY REFERENCES investigations(id),
                schema_version INTEGER NOT NULL,
                provider TEXT NOT NULL,
                work_item_id TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                captured_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS acceptance_criteria (
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                criterion_id TEXT NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (investigation_id, criterion_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS intent_metadata (
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                PRIMARY KEY (investigation_id, key)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS intent_provenance (
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                source_type TEXT NOT NULL,
                source_id TEXT NOT NULL,
                repository_id TEXT NOT NULL,
                repository_state TEXT NOT NULL,
                location TEXT,
                content_hash TEXT,
                PRIMARY KEY (
                    investigation_id, source_type, source_id, repository_id,
                    repository_state, location
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_work_item_intents_external ON work_item_intents(provider, work_item_id)",
            "CREATE INDEX IF NOT EXISTS idx_intent_provenance_source ON intent_provenance(source_type, source_id)",
        ),
    ),,
    Migration(
        version=5,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS investigation_lifecycle (
                investigation_id TEXT PRIMARY KEY REFERENCES investigations(id),
                current_state TEXT NOT NULL CHECK (
                    current_state IN ('created', 'investigating', 'blocked', 'ready_for_plan', 'complete')
                ),
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS investigation_lifecycle_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                prior_state TEXT,
                new_state TEXT NOT NULL CHECK (
                    new_state IN ('created', 'investigating', 'blocked', 'ready_for_plan', 'complete')
                ),
                transitioned_at TEXT NOT NULL,
                reason TEXT,
                blocker_category TEXT,
                blocker_reason TEXT,
                blocker_created_at TEXT,
                metadata_json TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_lifecycle_history_investigation ON investigation_lifecycle_history(investigation_id, id)",
        ),
    )

)

LATEST_SCHEMA_VERSION = MIGRATIONS[-1].version if MIGRATIONS else 0


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def apply_migrations(connection: sqlite3.Connection) -> None:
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

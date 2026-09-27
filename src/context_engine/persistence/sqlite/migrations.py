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
    ),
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
    ),
    Migration(
        version=6,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS investigation_knowledge (
                id TEXT PRIMARY KEY,
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                category TEXT NOT NULL CHECK (category IN ('fact', 'hypothesis', 'unknown')),
                statement TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS investigation_knowledge_history (
                id TEXT PRIMARY KEY,
                knowledge_id TEXT NOT NULL REFERENCES investigation_knowledge(id),
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                prior_category TEXT CHECK (
                    prior_category IS NULL OR prior_category IN ('fact', 'hypothesis', 'unknown')
                ),
                new_category TEXT NOT NULL CHECK (new_category IN ('fact', 'hypothesis', 'unknown')),
                changed_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS knowledge_evidence (
                knowledge_id TEXT NOT NULL REFERENCES investigation_knowledge(id),
                evidence_id TEXT NOT NULL REFERENCES evidence(id),
                PRIMARY KEY (knowledge_id, evidence_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS knowledge_findings (
                knowledge_id TEXT NOT NULL REFERENCES investigation_knowledge(id),
                finding_id TEXT NOT NULL REFERENCES findings(id),
                PRIMARY KEY (knowledge_id, finding_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS knowledge_history_evidence (
                history_id TEXT NOT NULL REFERENCES investigation_knowledge_history(id),
                evidence_id TEXT NOT NULL REFERENCES evidence(id),
                PRIMARY KEY (history_id, evidence_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS knowledge_history_findings (
                history_id TEXT NOT NULL REFERENCES investigation_knowledge_history(id),
                finding_id TEXT NOT NULL REFERENCES findings(id),
                PRIMARY KEY (history_id, finding_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS investigation_questions (
                id TEXT PRIMARY KEY,
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                text TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
                created_at TEXT NOT NULL,
                resolved_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS question_evidence (
                question_id TEXT NOT NULL REFERENCES investigation_questions(id),
                evidence_id TEXT NOT NULL REFERENCES evidence(id),
                PRIMARY KEY (question_id, evidence_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS question_findings (
                question_id TEXT NOT NULL REFERENCES investigation_questions(id),
                finding_id TEXT NOT NULL REFERENCES findings(id),
                PRIMARY KEY (question_id, finding_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS question_knowledge (
                question_id TEXT NOT NULL REFERENCES investigation_questions(id),
                knowledge_id TEXT NOT NULL REFERENCES investigation_knowledge(id),
                PRIMARY KEY (question_id, knowledge_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS investigation_findings (
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                finding_id TEXT NOT NULL REFERENCES findings(id),
                PRIMARY KEY (investigation_id, finding_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS investigation_actions (
                id TEXT PRIMARY KEY,
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                action_type TEXT NOT NULL,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT NOT NULL CHECK (status IN ('started', 'completed', 'failed')),
                outcome TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS investigation_action_provenance (
                action_id TEXT PRIMARY KEY REFERENCES investigation_actions(id),
                source_type TEXT NOT NULL,
                source_id TEXT NOT NULL,
                repository_id TEXT NOT NULL,
                repository_state TEXT NOT NULL,
                location TEXT,
                content_hash TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS action_evidence (
                action_id TEXT NOT NULL REFERENCES investigation_actions(id),
                evidence_id TEXT NOT NULL REFERENCES evidence(id),
                PRIMARY KEY (action_id, evidence_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS action_findings (
                action_id TEXT NOT NULL REFERENCES investigation_actions(id),
                finding_id TEXT NOT NULL REFERENCES findings(id),
                PRIMARY KEY (action_id, finding_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_investigation_knowledge_investigation_category ON investigation_knowledge(investigation_id, category, created_at, id)",
            "CREATE INDEX IF NOT EXISTS idx_knowledge_history_knowledge ON investigation_knowledge_history(knowledge_id, changed_at, id)",
            "CREATE INDEX IF NOT EXISTS idx_questions_investigation_status ON investigation_questions(investigation_id, status, created_at, id)",
            "CREATE INDEX IF NOT EXISTS idx_investigation_findings_investigation ON investigation_findings(investigation_id, finding_id)",
            "CREATE INDEX IF NOT EXISTS idx_actions_investigation_completion ON investigation_actions(investigation_id, completed_at, started_at, id)",
        ),
    ),
    Migration(
        version=7,
        statements=(
            "ALTER TABLE findings ADD COLUMN explanation TEXT",
            "ALTER TABLE findings ADD COLUMN status TEXT NOT NULL DEFAULT 'unresolved' CHECK (status IN ('unresolved', 'confirmed', 'rejected'))",
            """
            CREATE TABLE IF NOT EXISTS finding_status_history (
                id TEXT PRIMARY KEY,
                finding_id TEXT NOT NULL REFERENCES findings(id),
                prior_status TEXT CHECK (
                    prior_status IS NULL OR prior_status IN ('unresolved', 'confirmed', 'rejected')
                ),
                new_status TEXT NOT NULL CHECK (new_status IN ('unresolved', 'confirmed', 'rejected')),
                changed_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS finding_status_evidence (
                history_id TEXT NOT NULL REFERENCES finding_status_history(id),
                evidence_id TEXT NOT NULL REFERENCES evidence(id),
                PRIMARY KEY (history_id, evidence_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_finding_status_history_finding ON finding_status_history(finding_id, changed_at, id)",
            "CREATE INDEX IF NOT EXISTS idx_finding_status_history_status ON finding_status_history(new_status, changed_at, id)",
        ),
    )
,
    Migration(
        version=8,
        statements=(
            """
            CREATE TABLE IF NOT EXISTS affordances (
                id TEXT NOT NULL,
                investigation_id TEXT NOT NULL REFERENCES investigations(id),
                kind TEXT NOT NULL,
                reason TEXT NOT NULL,
                prerequisites_json TEXT NOT NULL,
                expected_information_json TEXT NOT NULL,
                cost TEXT NOT NULL CHECK (cost IN ('low', 'medium', 'high')),
                risk TEXT NOT NULL CHECK (risk IN ('low', 'medium', 'high')),
                parameters_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (id, investigation_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_affordances_investigation ON affordances(investigation_id, kind, id)",
            "CREATE INDEX IF NOT EXISTS idx_affordances_identity ON affordances(id)",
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

"""SQLite persistence for investigations and immutable work-item intent."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from context_engine.domain import Investigation, Provenance, WorkItemIntent
from context_engine.persistence.sqlite.database import SQLiteDatabase


def _uuid(value: UUID) -> str:
    return str(value)


def _parse_uuid(value: str) -> UUID:
    return UUID(value)


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class SQLiteInvestigationRepository:
    """Persist an investigation and its initial intent atomically."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database

    def create(self, investigation: Investigation, provenance: Provenance) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO investigations (id, created_at) VALUES (?, ?)",
                (_uuid(investigation.id), investigation.created_at.isoformat().replace("+00:00", "Z")),
            )
            intent = investigation.intent
            connection.execute(
                """
                INSERT INTO work_item_intents
                    (investigation_id, schema_version, provider, work_item_id, title, description, captured_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _uuid(investigation.id),
                    intent.schema_version,
                    intent.provider,
                    intent.work_item_id,
                    intent.title,
                    intent.description,
                    investigation.created_at.isoformat().replace("+00:00", "Z"),
                ),
            )
            for criterion in intent.acceptance_criteria:
                connection.execute(
                    """
                    INSERT INTO acceptance_criteria (investigation_id, criterion_id, text)
                    VALUES (?, ?, ?)
                    """,
                    (_uuid(investigation.id), criterion.id, criterion.text),
                )
            for key, value in intent.metadata.items():
                connection.execute(
                    "INSERT INTO intent_metadata (investigation_id, key, value) VALUES (?, ?, ?)",
                    (_uuid(investigation.id), key, value),
                )
            connection.execute(
                """
                INSERT INTO investigation_lifecycle (investigation_id, current_state, updated_at)
                VALUES (?, 'created', ?)
                """,
                (
                    _uuid(investigation.id),
                    investigation.created_at.isoformat().replace("+00:00", "Z"),
                ),
            )
            connection.execute(
                """
                INSERT INTO investigation_lifecycle_history
                    (investigation_id, prior_state, new_state, transitioned_at, metadata_json)
                VALUES (?, NULL, 'created', ?, '{}')
                """,
                (
                    _uuid(investigation.id),
                    investigation.created_at.isoformat().replace("+00:00", "Z"),
                ),
            )
            connection.execute(
                """
                INSERT INTO intent_provenance
                    (investigation_id, source_type, source_id, repository_id, repository_state, location, content_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _uuid(investigation.id),
                    provenance.source_type,
                    provenance.source_id,
                    provenance.repository_id,
                    provenance.repository_state,
                    provenance.location,
                    provenance.content_hash,
                ),
            )

    def get(self, investigation_id: UUID) -> Investigation | None:
        with self.database.read() as connection:
            investigation_row = connection.execute(
                "SELECT id, created_at FROM investigations WHERE id = ?",
                (_uuid(investigation_id),),
            ).fetchone()
            if investigation_row is None:
                return None

            intent_row = connection.execute(
                """
                SELECT schema_version, provider, work_item_id, title, description
                FROM work_item_intents
                WHERE investigation_id = ?
                """,
                (_uuid(investigation_id),),
            ).fetchone()
            if intent_row is None:
                raise RuntimeError(f"investigation {investigation_id} has no work-item intent")

            criteria_rows = connection.execute(
                """
                SELECT criterion_id, text FROM acceptance_criteria
                WHERE investigation_id = ? ORDER BY criterion_id
                """,
                (_uuid(investigation_id),),
            ).fetchall()
            metadata_rows = connection.execute(
                """
                SELECT key, value FROM intent_metadata
                WHERE investigation_id = ? ORDER BY key
                """,
                (_uuid(investigation_id),),
            ).fetchall()
            provenance_row = connection.execute(
                """
                SELECT source_type, source_id, repository_id, repository_state, location, content_hash
                FROM intent_provenance
                WHERE investigation_id = ?
                ORDER BY source_type, source_id, repository_id, repository_state, COALESCE(location, '')
                LIMIT 1
                """,
                (_uuid(investigation_id),),
            ).fetchone()

        if provenance_row is None:
            raise RuntimeError(f"investigation {investigation_id} has no intent provenance")

        from context_engine.domain.work_item import AcceptanceCriterion

        intent = WorkItemIntent(
            schema_version=intent_row[0],
            provider=intent_row[1],
            work_item_id=intent_row[2],
            title=intent_row[3],
            description=intent_row[4],
            acceptance_criteria=tuple(
                AcceptanceCriterion(id=row[0], text=row[1]) for row in criteria_rows
            ),
            metadata=dict(metadata_rows),
        )
        return Investigation(
            id=_parse_uuid(investigation_row[0]),
            created_at=_timestamp(investigation_row[1]),
            intent=intent,
        )

    def get_intent_provenance(self, investigation_id: UUID) -> Provenance | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT source_type, source_id, repository_id, repository_state, location, content_hash
                FROM intent_provenance
                WHERE investigation_id = ?
                ORDER BY source_type, source_id, repository_id, repository_state, COALESCE(location, '')
                LIMIT 1
                """,
                (_uuid(investigation_id),),
            ).fetchone()
        if row is None:
            return None
        return Provenance(
            source_type=row[0],
            source_id=row[1],
            repository_id=row[2],
            repository_state=row[3],
            location=row[4],
            content_hash=row[5],
        )

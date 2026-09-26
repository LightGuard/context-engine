"""SQLite persistence for observations, evidence, findings, and provenance."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from context_engine.domain import Evidence, Finding, Investigation, Observation, Provenance
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.migrations import utc_timestamp


def _uuid(value: UUID) -> str:
    return str(value)


def _parse_uuid(value: str) -> UUID:
    return UUID(value)


def _timestamp(value: str):
    from datetime import datetime

    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class SQLiteProvenanceRepository:
    """Persist traceable observations and derived knowledge without rewriting history."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database

    def save_observation(
        self,
        observation: Observation,
        *,
        investigation_ids: tuple[UUID, ...] = (),
    ) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO observations (id, content, observed_at, observer_type)
                VALUES (?, ?, ?, ?)
                """,
                (
                    _uuid(observation.id),
                    observation.content,
                    observation.observed_at.isoformat().replace("+00:00", "Z"),
                    observation.observer_type,
                ),
            )
            self._insert_provenance(
                connection,
                table="observation_provenance",
                owner_column="observation_id",
                owner_id=observation.id,
                provenance=observation.provenance,
            )
            for investigation_id in investigation_ids:
                connection.execute(
                    """
                    INSERT INTO observation_investigations
                        (observation_id, investigation_id)
                    VALUES (?, ?)
                    """,
                    (_uuid(observation.id), _uuid(investigation_id)),
                )

    def get_observation(self, observation_id: UUID) -> Observation | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT id, content, observed_at, observer_type
                FROM observations
                WHERE id = ?
                """,
                (_uuid(observation_id),),
            ).fetchone()
            if row is None:
                return None

            provenance_rows = connection.execute(
                """
                SELECT source_type, source_id, location, content_hash
                FROM observation_provenance
                WHERE observation_id = ?
                ORDER BY source_type, COALESCE(source_id, ''), COALESCE(location, '')
                """,
                (_uuid(observation_id),),
            ).fetchall()

        return Observation(
            content=row[1],
            observed_at=_timestamp(row[2]),
            observer_type=row[3],
            id=_parse_uuid(row[0]),
            provenance=tuple(
                Provenance(
                    source_type=source_type,
                    source_id=source_id,
                    location=location,
                    content_hash=content_hash,
                )
                for source_type, source_id, location, content_hash in provenance_rows
            ),
        )

    def observation_investigations(self, observation_id: UUID) -> tuple[UUID, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT investigation_id
                FROM observation_investigations
                WHERE observation_id = ?
                ORDER BY investigation_id
                """,
                (_uuid(observation_id),),
            ).fetchall()
        return tuple(_parse_uuid(row[0]) for row in rows)

    def save_evidence(self, evidence: Evidence) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO evidence (id, captured_at, content)
                VALUES (?, ?, ?)
                """,
                (
                    _uuid(evidence.id),
                    evidence.captured_at.isoformat().replace("+00:00", "Z"),
                    evidence.content,
                ),
            )
            self._insert_provenance(
                connection,
                table="evidence_provenance",
                owner_column="evidence_id",
                owner_id=evidence.id,
                provenance=(evidence.provenance,),
            )

    def get_evidence(self, evidence_id: UUID) -> Evidence | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT id, captured_at, content
                FROM evidence
                WHERE id = ?
                """,
                (_uuid(evidence_id),),
            ).fetchone()
            if row is None:
                return None

            provenance_row = connection.execute(
                """
                SELECT source_type, source_id, location, content_hash
                FROM evidence_provenance
                WHERE evidence_id = ?
                ORDER BY source_type, COALESCE(source_id, ''), COALESCE(location, '')
                LIMIT 1
                """,
                (_uuid(evidence_id),),
            ).fetchone()

        if provenance_row is None:
            raise RuntimeError(f"evidence {evidence_id} has no provenance")

        return Evidence(
            id=_parse_uuid(row[0]),
            captured_at=_timestamp(row[1]),
            content=row[2],
            provenance=Provenance(
                source_type=provenance_row[0],
                source_id=provenance_row[1],
                location=provenance_row[2],
                content_hash=provenance_row[3],
            ),
        )

    def save_finding(self, finding: Finding) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO findings (id, statement, created_at)
                VALUES (?, ?, ?)
                """,
                (
                    _uuid(finding.id),
                    finding.statement,
                    finding.created_at.isoformat().replace("+00:00", "Z"),
                ),
            )

            for observation_id in finding.observation_ids:
                self._require_row(connection, "observations", observation_id)
                connection.execute(
                    """
                    INSERT INTO finding_support
                        (finding_id, support_type, support_id)
                    VALUES (?, 'observation', ?)
                    """,
                    (_uuid(finding.id), _uuid(observation_id)),
                )

            for evidence_id in finding.evidence_ids:
                self._require_row(connection, "evidence", evidence_id)
                connection.execute(
                    """
                    INSERT INTO finding_support
                        (finding_id, support_type, support_id)
                    VALUES (?, 'evidence', ?)
                    """,
                    (_uuid(finding.id), _uuid(evidence_id)),
                )

    def get_finding(self, finding_id: UUID) -> Finding | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT id, statement, created_at
                FROM findings
                WHERE id = ?
                """,
                (_uuid(finding_id),),
            ).fetchone()
            if row is None:
                return None

            support = connection.execute(
                """
                SELECT support_type, support_id
                FROM finding_support
                WHERE finding_id = ?
                ORDER BY support_type, support_id
                """,
                (_uuid(finding_id),),
            ).fetchall()

        return Finding(
            id=_parse_uuid(row[0]),
            statement=row[1],
            created_at=_timestamp(row[2]),
            observation_ids=tuple(
                _parse_uuid(value) for kind, value in support if kind == "observation"
            ),
            evidence_ids=tuple(
                _parse_uuid(value) for kind, value in support if kind == "evidence"
            ),
        )

    @staticmethod
    def _insert_provenance(
        connection: sqlite3.Connection,
        *,
        table: str,
        owner_column: str,
        owner_id: UUID,
        provenance: tuple[Provenance, ...],
    ) -> None:
        for source in provenance:
            connection.execute(
                f"""
                INSERT INTO {table}
                    ({owner_column}, source_type, source_id, location, content_hash)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    _uuid(owner_id),
                    source.source_type,
                    source.source_id,
                    source.location,
                    source.content_hash,
                ),
            )

    @staticmethod
    def _require_row(
        connection: sqlite3.Connection,
        table: str,
        entity_id: UUID,
    ) -> None:
        if connection.execute(
            f"SELECT 1 FROM {table} WHERE id = ?",
            (_uuid(entity_id),),
        ).fetchone() is None:
            raise ValueError(f"unknown {table[:-1]}: {entity_id}")

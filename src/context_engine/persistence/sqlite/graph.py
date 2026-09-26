"""SQLite persistence for entities and directed graph relationships."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from context_engine.domain import Entity, Relationship
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.migrations import utc_timestamp

INITIAL_RELATIONSHIP_TYPES = frozenset(
    {
        "contains",
        "observed_in",
        "derived_from",
        "supports",
        "affects",
        "depends_on",
        "changed_by",
        "discovered_during",
    }
)
MAX_TRAVERSAL_DEPTH = 1000


def _uuid(value: UUID) -> str:
    return str(value)


def _parse_uuid(value: str) -> UUID:
    return UUID(value)


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(frozen=True, slots=True)
class TraversalStep:
    entity_id: UUID
    relationship_id: UUID | None
    relationship_type: str | None
    depth: int


class SQLiteGraphRepository:
    """Persist generic entities and directed relationships in SQLite."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database

    def save_entity(self, entity: Entity) -> None:
        attributes = json.dumps(dict(entity.attributes), sort_keys=True, separators=(",", ":"))
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO entities (id, entity_type, created_at, attributes_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    entity_type = excluded.entity_type,
                    attributes_json = excluded.attributes_json
                """,
                (_uuid(entity.id), entity.entity_type, entity.created_at.isoformat().replace("+00:00", "Z"), attributes),
            )

    def get_entity(self, entity_id: UUID) -> Entity | None:
        with self.database.read() as connection:
            row = connection.execute(
                "SELECT id, entity_type, created_at, attributes_json FROM entities WHERE id = ?",
                (_uuid(entity_id),),
            ).fetchone()
        if row is None:
            return None
        return Entity(
            entity_type=row[1],
            id=_parse_uuid(row[0]),
            created_at=_timestamp(row[2]),
            attributes=json.loads(row[3]),
        )

    def find_entities(
        self,
        *,
        entity_type: str | None = None,
        attribute_key: str | None = None,
        attribute_value: str | None = None,
    ) -> list[Entity]:
        clauses: list[str] = []
        params: list[str] = []
        if entity_type is not None:
            clauses.append("entity_type = ?")
            params.append(entity_type)
        if attribute_key is not None:
            clauses.append("json_extract(attributes_json, ?) = ?")
            params.extend([f"$.{attribute_key}", attribute_value or ""])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.read() as connection:
            rows = connection.execute(
                f"SELECT id, entity_type, created_at, attributes_json FROM entities{where} ORDER BY id",
                params,
            ).fetchall()
        return [
            Entity(
                entity_type=row[1],
                id=_parse_uuid(row[0]),
                created_at=_timestamp(row[2]),
                attributes=json.loads(row[3]),
            )
            for row in rows
        ]

    def save_relationship(
        self,
        relationship: Relationship,
        *,
        metadata: dict[str, str] | None = None,
        provenance: list[tuple[str, UUID]] | None = None,
    ) -> None:
        if not relationship.relationship_type.strip():
            raise ValueError("relationship_type must not be empty")
        for key in metadata or {}:
            if not key.strip():
                raise ValueError("metadata keys must not be empty")
        for kind, _ in provenance or []:
            if kind not in {"observation", "evidence"}:
                raise ValueError("provenance type must be 'observation' or 'evidence'")

        with self.database.transaction() as connection:
            self._require_entity(connection, relationship.source_id)
            self._require_entity(connection, relationship.target_id)
            connection.execute(
                """
                INSERT INTO relationships
                    (id, source_id, target_id, relationship_type, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    _uuid(relationship.id),
                    _uuid(relationship.source_id),
                    _uuid(relationship.target_id),
                    relationship.relationship_type,
                    relationship.created_at.isoformat().replace("+00:00", "Z"),
                ),
            )
            for key, value in (metadata or {}).items():
                connection.execute(
                    """
                    INSERT INTO relationship_metadata (relationship_id, key, value)
                    VALUES (?, ?, ?)
                    """,
                    (_uuid(relationship.id), key, value),
                )
            for kind, source_id in provenance or []:
                connection.execute(
                    """
                    INSERT INTO relationship_provenance
                        (relationship_id, provenance_type, provenance_id)
                    VALUES (?, ?, ?)
                    """,
                    (_uuid(relationship.id), kind, _uuid(source_id)),
                )

    def find_relationships(
        self,
        *,
        source_id: UUID | None = None,
        target_id: UUID | None = None,
        relationship_type: str | None = None,
    ) -> list[Relationship]:
        clauses: list[str] = []
        params: list[str] = []
        if source_id is not None:
            clauses.append("source_id = ?")
            params.append(_uuid(source_id))
        if target_id is not None:
            clauses.append("target_id = ?")
            params.append(_uuid(target_id))
        if relationship_type is not None:
            clauses.append("relationship_type = ?")
            params.append(relationship_type)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.read() as connection:
            rows = connection.execute(
                f"""
                SELECT id, source_id, target_id, relationship_type, created_at
                FROM relationships{where}
                ORDER BY created_at, id
                """,
                params,
            ).fetchall()
        return [
            Relationship(
                source_id=_parse_uuid(row[1]),
                relationship_type=row[3],
                target_id=_parse_uuid(row[2]),
                id=_parse_uuid(row[0]),
                created_at=_timestamp(row[4]),
            )
            for row in rows
        ]

    def relationship_metadata(self, relationship_id: UUID) -> dict[str, str]:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT key, value FROM relationship_metadata WHERE relationship_id = ? ORDER BY key",
                (_uuid(relationship_id),),
            ).fetchall()
        return {row[0]: row[1] for row in rows}

    def relationship_provenance(self, relationship_id: UUID) -> list[tuple[str, UUID]]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT provenance_type, provenance_id
                FROM relationship_provenance
                WHERE relationship_id = ?
                ORDER BY provenance_type, provenance_id
                """,
                (_uuid(relationship_id),),
            ).fetchall()
        return [(row[0], _parse_uuid(row[1])) for row in rows]

    def traverse(
        self,
        start_id: UUID,
        *,
        max_depth: int,
        reverse: bool = False,
    ) -> list[TraversalStep]:
        if not isinstance(max_depth, int) or isinstance(max_depth, bool):
            raise ValueError("max_depth must be an integer")
        if max_depth < 0 or max_depth > MAX_TRAVERSAL_DEPTH:
            raise ValueError(f"max_depth must be between 0 and {MAX_TRAVERSAL_DEPTH}")
        if self.get_entity(start_id) is None:
            raise ValueError(f"unknown start entity: {start_id}")

        if reverse:
            join = "r.target_id = path.entity_id"
            next_id = "r.source_id"
        else:
            join = "r.source_id = path.entity_id"
            next_id = "r.target_id"

        with self.database.read() as connection:
            rows = connection.execute(
                f"""
                WITH RECURSIVE path(entity_id, relationship_id, relationship_type, depth) AS (
                    SELECT ?, NULL, NULL, 0
                    UNION ALL
                    SELECT {next_id}, r.id, r.relationship_type, path.depth + 1
                    FROM path
                    JOIN relationships r ON {join}
                    WHERE path.depth < ?
                )
                SELECT entity_id, relationship_id, relationship_type, depth
                FROM path
                ORDER BY depth, entity_id, relationship_id
                """,
                (_uuid(start_id), max_depth),
            ).fetchall()
        return [
            TraversalStep(
                entity_id=_parse_uuid(row[0]),
                relationship_id=_parse_uuid(row[1]) if row[1] else None,
                relationship_type=row[2],
                depth=row[3],
            )
            for row in rows
        ]

    @staticmethod
    def _require_entity(connection: sqlite3.Connection, entity_id: UUID) -> None:
        if connection.execute(
            "SELECT 1 FROM entities WHERE id = ?", (_uuid(entity_id),)
        ).fetchone() is None:
            raise ValueError(f"unknown entity: {entity_id}")

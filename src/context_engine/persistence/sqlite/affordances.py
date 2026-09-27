"""SQLite persistence for affordance contracts."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Mapping
from uuid import UUID

from context_engine.domain.affordance import (
    Affordance,
    AffordanceCost,
    AffordanceKind,
    AffordancePrerequisite,
    AffordanceRisk,
    ExpectedInformation,
    deterministic_affordance_id,
)
from context_engine.persistence.sqlite.database import SQLiteDatabase


def _uuid(value: UUID) -> str:
    return str(value)


def _parse_uuid(value: str) -> UUID:
    return UUID(value)


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


class SQLiteAffordanceRepository:
    """Persist affordances without mixing in execution lifecycle state."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database

    def save(self, affordance: Affordance) -> None:
        with self.database.transaction() as connection:
            self._require_investigation(connection, affordance.investigation_id)
            connection.execute(
                """
                INSERT OR IGNORE INTO affordances
                    (id, investigation_id, kind, reason, prerequisites_json,
                     expected_information_json, cost, risk, parameters_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _uuid(affordance.id),
                    _uuid(affordance.investigation_id),
                    affordance.kind.value,
                    affordance.reason,
                    json.dumps(
                        [item.as_dict() for item in affordance.prerequisites],
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    json.dumps(
                        [item.as_dict() for item in affordance.expected_information],
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    affordance.cost.value,
                    affordance.risk.value,
                    affordance.canonical_parameters(),
                    _iso(affordance.created_at),
                ),
            )

    def get(self, investigation_id: UUID, affordance_id: UUID) -> Affordance | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT id, investigation_id, kind, reason, prerequisites_json,
                       expected_information_json, cost, risk, parameters_json, created_at
                FROM affordances
                WHERE investigation_id = ? AND id = ?
                """,
                (_uuid(investigation_id), _uuid(affordance_id)),
            ).fetchone()
            return self._from_row(row) if row else None

    def list(self, investigation_id: UUID) -> tuple[Affordance, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT id, investigation_id, kind, reason, prerequisites_json,
                       expected_information_json, cost, risk, parameters_json, created_at
                FROM affordances
                WHERE investigation_id = ?
                ORDER BY kind, id
                """,
                (_uuid(investigation_id),),
            ).fetchall()
            return tuple(self._from_row(row) for row in rows)

    def find_equivalent(
        self,
        investigation_id: UUID,
        kind: AffordanceKind,
        parameters: Mapping[str, Any],
    ) -> Affordance | None:
        return self.get(
            investigation_id,
            deterministic_affordance_id(kind, parameters),
        )

    @staticmethod
    def _require_investigation(connection, investigation_id: UUID) -> None:
        if connection.execute(
            "SELECT 1 FROM investigations WHERE id = ?",
            (_uuid(investigation_id),),
        ).fetchone() is None:
            raise ValueError(f"unknown investigation: {investigation_id}")

    @staticmethod
    def _from_row(row) -> Affordance:
        return Affordance(
            id=_parse_uuid(row[0]),
            investigation_id=_parse_uuid(row[1]),
            kind=AffordanceKind(row[2]),
            reason=row[3],
            prerequisites=tuple(
                AffordancePrerequisite(**item) for item in json.loads(row[4])
            ),
            expected_information=tuple(
                ExpectedInformation(**item) for item in json.loads(row[5])
            ),
            cost=AffordanceCost(row[6]),
            risk=AffordanceRisk(row[7]),
            parameters=json.loads(row[8]),
            created_at=_timestamp(row[9]),
        )

"""SQLite persistence for investigation lifecycle state and append-only history."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import UUID

from context_engine.domain import (
    Blocker,
    BlockerCategory,
    InvestigationState,
    LifecycleTransition,
    validate_transition,
)
from context_engine.persistence.sqlite.database import SQLiteDatabase


class SQLiteInvestigationLifecycleRepository:
    """Persist deterministic lifecycle transitions atomically."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self.database = database

    def initialize(self, investigation_id: UUID, created_at: datetime) -> None:
        timestamp = _utc_iso(created_at)
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO investigation_lifecycle (investigation_id, current_state, updated_at)
                VALUES (?, ?, ?)
                """,
                (str(investigation_id), InvestigationState.CREATED.value, timestamp),
            )
            connection.execute(
                """
                INSERT INTO investigation_lifecycle_history
                    (investigation_id, prior_state, new_state, transitioned_at, metadata_json)
                VALUES (?, NULL, ?, ?, ?)
                """,
                (str(investigation_id), InvestigationState.CREATED.value, timestamp, "{}"),
            )

    def transition(
        self,
        investigation_id: UUID,
        new_state: InvestigationState,
        *,
        reason: str | None = None,
        blocker: Blocker | None = None,
        metadata: dict[str, str] | None = None,
        transitioned_at: datetime | None = None,
    ) -> LifecycleTransition:
        timestamp = transitioned_at or datetime.now(timezone.utc)
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT current_state FROM investigation_lifecycle
                WHERE investigation_id = ?
                """,
                (str(investigation_id),),
            ).fetchone()
            if row is None:
                raise ValueError(f"investigation {investigation_id} has no lifecycle state")

            prior_state = InvestigationState(row[0])
            validate_transition(prior_state, new_state, reason=reason, blocker=blocker)

            connection.execute(
                """
                UPDATE investigation_lifecycle
                SET current_state = ?, updated_at = ?
                WHERE investigation_id = ?
                """,
                (new_state.value, _utc_iso(timestamp), str(investigation_id)),
            )
            connection.execute(
                """
                INSERT INTO investigation_lifecycle_history
                    (investigation_id, prior_state, new_state, transitioned_at,
                     reason, blocker_category, blocker_reason, blocker_created_at, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(investigation_id),
                    prior_state.value,
                    new_state.value,
                    _utc_iso(timestamp),
                    reason,
                    blocker.category.value if blocker else None,
                    blocker.reason if blocker else None,
                    _utc_iso(blocker.created_at) if blocker else None,
                    json.dumps(metadata or {}, sort_keys=True, separators=(",", ":")),
                ),
            )

        return LifecycleTransition(
            investigation_id=investigation_id,
            prior_state=prior_state,
            new_state=new_state,
            transitioned_at=timestamp,
            reason=reason,
            blocker=blocker,
            metadata=metadata or {},
        )

    def current_state(self, investigation_id: UUID) -> InvestigationState | None:
        with self.database.read() as connection:
            row = connection.execute(
                """
                SELECT current_state FROM investigation_lifecycle
                WHERE investigation_id = ?
                """,
                (str(investigation_id),),
            ).fetchone()
        return InvestigationState(row[0]) if row else None

    def history(self, investigation_id: UUID) -> tuple[LifecycleTransition, ...]:
        with self.database.read() as connection:
            rows = connection.execute(
                """
                SELECT prior_state, new_state, transitioned_at, reason,
                       blocker_category, blocker_reason, blocker_created_at, metadata_json
                FROM investigation_lifecycle_history
                WHERE investigation_id = ?
                ORDER BY id
                """,
                (str(investigation_id),),
            ).fetchall()

        transitions: list[LifecycleTransition] = []
        for row in rows:
            blocker = None
            if row[4] is not None:
                blocker = Blocker(
                    category=BlockerCategory(row[4]),
                    reason=row[5],
                    created_at=_parse_timestamp(row[6]),
                )
            transitions.append(
                LifecycleTransition(
                    investigation_id=investigation_id,
                    prior_state=InvestigationState(row[0]) if row[0] else None,
                    new_state=InvestigationState(row[1]),
                    transitioned_at=_parse_timestamp(row[2]),
                    reason=row[3],
                    blocker=blocker,
                    metadata=json.loads(row[7]),
                )
            )
        return tuple(transitions)


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))

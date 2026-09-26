from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from context_engine.domain import (
    Blocker,
    BlockerCategory,
    InvestigationState,
    LifecycleTransition,
    validate_transition,
)
from context_engine.persistence.sqlite import SQLiteDatabase, SQLiteInvestigationLifecycleRepository


def test_transition_matrix_is_explicit() -> None:
    validate_transition(InvestigationState.CREATED, InvestigationState.INVESTIGATING)
    validate_transition(
        InvestigationState.INVESTIGATING,
        InvestigationState.BLOCKED,
        blocker=Blocker(BlockerCategory.EVIDENCE, "Evidence is unavailable.", datetime.now(timezone.utc)),
    )
    validate_transition(
        InvestigationState.INVESTIGATING,
        InvestigationState.READY_FOR_PLAN,
        reason="Evidence is sufficient for planning.",
    )
    validate_transition(InvestigationState.BLOCKED, InvestigationState.INVESTIGATING)
    validate_transition(InvestigationState.READY_FOR_PLAN, InvestigationState.INVESTIGATING)
    validate_transition(InvestigationState.READY_FOR_PLAN, InvestigationState.COMPLETE)

    with pytest.raises(ValueError):
        validate_transition(InvestigationState.CREATED, InvestigationState.COMPLETE)
    with pytest.raises(ValueError):
        validate_transition(InvestigationState.COMPLETE, InvestigationState.INVESTIGATING)


def test_blocked_requires_explicit_reason_and_category() -> None:
    now = datetime.now(timezone.utc)
    blocker = Blocker(BlockerCategory.EVIDENCE, "Need repository evidence.", now)

    with pytest.raises(ValueError):
        LifecycleTransition(uuid4(), InvestigationState.INVESTIGATING, InvestigationState.BLOCKED, now)

    transition = LifecycleTransition(
        uuid4(),
        InvestigationState.INVESTIGATING,
        InvestigationState.BLOCKED,
        now,
        blocker=blocker,
    )
    assert transition.blocker == blocker


def test_ready_for_plan_requires_reason() -> None:
    with pytest.raises(ValueError):
        validate_transition(
            InvestigationState.INVESTIGATING,
            InvestigationState.READY_FOR_PLAN,
        )

    validate_transition(
        InvestigationState.INVESTIGATING,
        InvestigationState.READY_FOR_PLAN,
        reason="Required evidence is established.",
    )


def test_persistence_preserves_state_and_history(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    repository = SQLiteInvestigationLifecycleRepository(database)
    investigation_id = uuid4()
    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO investigations (id, created_at) VALUES (?, ?)",
            (str(investigation_id), created.isoformat().replace("+00:00", "Z")),
        )

    repository.initialize(investigation_id, created)
    repository.transition(investigation_id, InvestigationState.INVESTIGATING)
    blocker = Blocker(
        BlockerCategory.ACTION,
        "Repository action is unavailable.",
        datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    repository.transition(
        investigation_id,
        InvestigationState.BLOCKED,
        blocker=blocker,
    )
    repository.transition(investigation_id, InvestigationState.INVESTIGATING)
    repository.transition(
        investigation_id,
        InvestigationState.READY_FOR_PLAN,
        reason="Investigation evidence is sufficient.",
    )
    repository.transition(investigation_id, InvestigationState.COMPLETE)

    assert repository.current_state(investigation_id) is InvestigationState.COMPLETE
    history = repository.history(investigation_id)
    assert [item.new_state for item in history] == [
        InvestigationState.CREATED,
        InvestigationState.INVESTIGATING,
        InvestigationState.BLOCKED,
        InvestigationState.INVESTIGATING,
        InvestigationState.READY_FOR_PLAN,
        InvestigationState.COMPLETE,
    ]
    assert history[2].blocker == blocker
    assert history[4].reason == "Investigation evidence is sufficient."


def test_invalid_transition_does_not_change_state_or_history(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    repository = SQLiteInvestigationLifecycleRepository(database)
    investigation_id = uuid4()
    created = datetime.now(timezone.utc)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO investigations (id, created_at) VALUES (?, ?)",
            (str(investigation_id), created.isoformat().replace("+00:00", "Z")),
        )
    repository.initialize(investigation_id, created)

    with pytest.raises(ValueError):
        repository.transition(investigation_id, InvestigationState.COMPLETE)

    assert repository.current_state(investigation_id) is InvestigationState.CREATED
    assert len(repository.history(investigation_id)) == 1


def test_transition_is_atomic_when_history_insert_fails(tmp_path: Path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    repository = SQLiteInvestigationLifecycleRepository(database)
    investigation_id = uuid4()
    created = datetime.now(timezone.utc)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO investigations (id, created_at) VALUES (?, ?)",
            (str(investigation_id), created.isoformat().replace("+00:00", "Z")),
        )
    repository.initialize(investigation_id, created)

    with database.transaction() as connection:
        connection.execute(
            """
            CREATE TRIGGER fail_lifecycle_history
            BEFORE INSERT ON investigation_lifecycle_history
            BEGIN
                SELECT RAISE(ABORT, 'forced lifecycle failure');
            END
            """
        )

    with pytest.raises(sqlite3.IntegrityError, match="forced lifecycle failure"):
        repository.transition(investigation_id, InvestigationState.INVESTIGATING)

    assert repository.current_state(investigation_id) is InvestigationState.CREATED
    assert len(repository.history(investigation_id)) == 1

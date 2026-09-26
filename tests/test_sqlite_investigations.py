from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from context_engine.domain import AcceptanceCriterion, Investigation, Provenance, WorkItemIntent
from context_engine.persistence.sqlite import SQLiteDatabase, SQLiteInvestigationRepository


def _repository(tmp_path: Path) -> tuple[SQLiteDatabase, SQLiteInvestigationRepository]:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    return database, SQLiteInvestigationRepository(database)


def _provenance() -> Provenance:
    return Provenance(
        source_type="work_item",
        source_id="azure_devops:12345",
        repository_id="repo-1",
        repository_state="commit-1",
    )


def test_investigation_create_and_retrieve_round_trip(tmp_path: Path) -> None:
    _, repository = _repository(tmp_path)
    intent = WorkItemIntent(
        provider="azure_devops",
        work_item_id="12345",
        title="Process an order",
        description="Order processing intent.",
        acceptance_criteria=(AcceptanceCriterion("criterion-1", "Order is accepted."),),
        metadata={"source": "local"},
    )
    investigation = Investigation(intent)

    repository.create(investigation, _provenance())
    restored = repository.get(investigation.id)

    assert restored == investigation
    assert repository.get_intent_provenance(investigation.id) == _provenance()


def test_investigation_missing_optional_fields_survive_persistence(tmp_path: Path) -> None:
    _, repository = _repository(tmp_path)
    investigation = Investigation(
        WorkItemIntent("azure_devops", "12345", "Process an order")
    )

    repository.create(investigation, _provenance())

    restored = repository.get(investigation.id)
    assert restored is not None
    assert restored.intent.description is None
    assert restored.intent.acceptance_criteria == ()


def test_investigation_identity_is_not_external_work_item_id(tmp_path: Path) -> None:
    _, repository = _repository(tmp_path)
    first = Investigation(WorkItemIntent("azure_devops", "12345", "First"))
    second = Investigation(WorkItemIntent("azure_devops", "12345", "Second"))

    repository.create(first, _provenance())
    repository.create(second, _provenance())

    assert first.id != second.id
    assert repository.get(first.id) == first
    assert repository.get(second.id) == second


def test_duplicate_investigation_does_not_overwrite_original_intent(tmp_path: Path) -> None:
    _, repository = _repository(tmp_path)
    investigation = Investigation(
        WorkItemIntent("azure_devops", "12345", "Original")
    )
    repository.create(investigation, _provenance())

    replacement = Investigation(
        WorkItemIntent("azure_devops", "12345", "Replacement"),
        id=investigation.id,
    )

    with pytest.raises(sqlite3.IntegrityError):
        repository.create(replacement, _provenance())

    restored = repository.get(investigation.id)
    assert restored is not None
    assert restored.intent.title == "Original"


def test_missing_investigation_returns_none(tmp_path: Path) -> None:
    _, repository = _repository(tmp_path)

    assert repository.get(uuid4()) is None


def test_create_is_atomic_when_a_later_write_fails(tmp_path: Path) -> None:
    database, repository = _repository(tmp_path)
    investigation = Investigation(
        WorkItemIntent(
            "azure_devops",
            "12345",
            "Process an order",
            metadata={"source": "local"},
        )
    )

    with database.transaction() as connection:
        connection.execute(
            """
            CREATE TRIGGER fail_after_intent_insert
            AFTER INSERT ON work_item_intents
            BEGIN
                SELECT RAISE(ABORT, 'forced failure');
            END
            """
        )

    with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
        repository.create(investigation, _provenance())

    assert repository.get(investigation.id) is None


def test_investigation_creation_initializes_created_lifecycle(tmp_path: Path) -> None:
    database, repository = _repository(tmp_path)
    investigation = Investigation(
        WorkItemIntent("azure_devops", "12345", "Process an order")
    )

    repository.create(investigation, _provenance())

    from context_engine.persistence.sqlite import SQLiteInvestigationLifecycleRepository
    from context_engine.domain import InvestigationState

    lifecycle = SQLiteInvestigationLifecycleRepository(database)
    assert lifecycle.current_state(investigation.id) is InvestigationState.CREATED
    history = lifecycle.history(investigation.id)
    assert len(history) == 1
    assert history[0].prior_state is None
    assert history[0].new_state is InvestigationState.CREATED

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

import pytest

from context_engine.domain import Investigation, Provenance, WorkItemIntent
from context_engine.investigation import RepositoryActionOutcome, RepositoryInvestigationAction
from context_engine.observation.repository import RepositoryObserver
from context_engine.persistence.sqlite import (
    SQLiteDatabase,
    SQLiteInvestigationKnowledgeRepository,
    SQLiteInvestigationLifecycleRepository,
    SQLiteInvestigationRepository,
    SQLiteProvenanceRepository,
)


class CountingObserver:
    def __init__(self, observer: RepositoryObserver) -> None:
        self._observer = observer
        self.repository_root = observer.repository_root
        self.observe_calls = 0

    def configuration_fingerprint(self) -> str:
        return self._observer.configuration_fingerprint()

    def inspect(self):
        return self._observer.inspect()

    def observe(self, *, inspection):
        self.observe_calls += 1
        return self._observer.observe(inspection=inspection)


@pytest.fixture
def stores(tmp_path: Path):
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    provenance = SQLiteProvenanceRepository(database)
    knowledge = SQLiteInvestigationKnowledgeRepository(database)
    lifecycle = SQLiteInvestigationLifecycleRepository(database)
    investigations = SQLiteInvestigationRepository(database)
    return database, provenance, knowledge, lifecycle, investigations


def make_investigation(investigations: SQLiteInvestigationRepository, index: str) -> Investigation:
    investigation = Investigation(
        WorkItemIntent(provider="test", work_item_id=index, title="Inspect repository")
    )
    investigations.create(
        investigation,
        Provenance(
            source_type="work_item",
            source_id=index,
            repository_id="test-repository",
            repository_state="test-state",
        ),
    )
    return investigation


def make_action(root: Path, stores, *, observer=None) -> tuple[RepositoryInvestigationAction, CountingObserver]:
    database, provenance, knowledge, lifecycle, _ = stores
    if observer is None:
        observer = CountingObserver(
            RepositoryObserver(root, 
                __import__("context_engine.persistence.sqlite.graph", fromlist=["SQLiteGraphRepository"]).SQLiteGraphRepository(database),
                __import__("context_engine.persistence.sqlite.graph", fromlist=["SQLiteGraphRepository"]).SQLiteGraphRepository(database),
                provenance,
                provenance,
            )
        )
    action = RepositoryInvestigationAction(observer, provenance, knowledge, lifecycle)
    return action, observer


def test_repository_action_observes_persists_and_records_history(tmp_path: Path, stores) -> None:
    database, provenance, knowledge, lifecycle, investigations = stores
    root = tmp_path / "repo"
    root.mkdir()
    (root / "payment.py").write_text("pay()", encoding="utf-8")
    investigation = make_investigation(investigations, "1")

    action, observer = make_action(root, stores)
    result = action.execute(investigation.id)

    assert result.outcome is RepositoryActionOutcome.COMPLETED
    assert result.performed is True
    assert result.reused is False
    assert result.observation_id is not None
    assert result.observed_items >= 2
    assert observer.observe_calls == 1
    assert provenance.observation_investigations(result.observation_id) == (investigation.id,)
    assert len(knowledge.actions(investigation.id)) == 1
    assert lifecycle.current_state(investigation.id).value == "created"


def test_equivalent_repository_observation_is_reused_across_investigations(
    tmp_path: Path, stores
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "payment.py").write_text("pay()", encoding="utf-8")
    _, provenance, knowledge, _, investigations = stores
    first = make_investigation(investigations, "1")
    second = make_investigation(investigations, "2")

    action, observer = make_action(root, stores)
    first_result = action.execute(first.id)
    second_result = action.execute(second.id)

    assert first_result.observation_id == second_result.observation_id
    assert second_result.outcome is RepositoryActionOutcome.REUSED
    assert second_result.performed is False
    assert second_result.reused is True
    assert observer.observe_calls == 1
    assert provenance.observation_investigations(first_result.observation_id) == (first.id, second.id)
    assert len(knowledge.actions(first.id)) == 1
    assert len(knowledge.actions(second.id)) == 1


def test_partial_repository_observation_is_persisted_and_reported(
    tmp_path: Path, stores, monkeypatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    original_scandir = os.scandir

    def failing_scandir(path):
        if Path(path) == root:
            raise PermissionError("permission denied")
        return original_scandir(path)

    monkeypatch.setattr(os, "scandir", failing_scandir)
    investigation = make_investigation(stores[4], "partial")

    action, observer = make_action(root, stores)
    result = action.execute(investigation.id)

    assert result.outcome is RepositoryActionOutcome.PARTIAL
    assert result.partial is True
    assert result.failure_count == 1
    assert result.failure_evidence_ids
    assert result.observation_id is not None
    assert observer.observe_calls == 1
    assert len(knowledge_actions := stores[2].actions(investigation.id)) == 1
    assert knowledge_actions[0].outcome == "partial"


def test_complete_investigation_cannot_execute_repository_action(tmp_path: Path, stores) -> None:
    _, _, _, lifecycle, investigations = stores
    investigation = make_investigation(investigations, "complete")
    lifecycle.transition(investigation.id, __import__("context_engine.domain", fromlist=["InvestigationState"]).InvestigationState.INVESTIGATING)
    lifecycle.transition(investigation.id, __import__("context_engine.domain", fromlist=["InvestigationState"]).InvestigationState.READY_FOR_PLAN, reason="ready")
    lifecycle.transition(investigation.id, __import__("context_engine.domain", fromlist=["InvestigationState"]).InvestigationState.COMPLETE)

    action, _ = make_action(tmp_path, stores)
    with pytest.raises(ValueError, match="is complete"):
        action.execute(investigation.id)


def test_concurrent_repository_actions_are_serialized_and_reuse_result(
    tmp_path: Path, stores
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "payment.py").write_text("pay()", encoding="utf-8")
    investigations = stores[4]
    first = make_investigation(investigations, "concurrent-1")
    second = make_investigation(investigations, "concurrent-2")

    action, observer = make_action(root, stores)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(action.execute, (first.id, second.id)))

    assert sorted(result.outcome.value for result in results) == ["completed", "reused"]
    assert observer.observe_calls == 1
    assert results[0].observation_id == results[1].observation_id

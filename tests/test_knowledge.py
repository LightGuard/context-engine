from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

import pytest

from context_engine.domain import Evidence, Finding, Investigation, Provenance, WorkItemIntent
from context_engine.domain.knowledge import (
    ActionStatus,
    InvestigationAction,
    InvestigationQuestion,
    KnowledgeCategory,
    KnowledgeItem,
    QuestionStatus,
    SnapshotBudget,
)
from context_engine.persistence.sqlite import SQLiteDatabase
from context_engine.persistence.sqlite.knowledge import SQLiteInvestigationKnowledgeRepository
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository
from context_engine.persistence.sqlite.investigations import SQLiteInvestigationRepository


def provenance(**overrides):
    values = {
        "source_type": "file",
        "source_id": "src-1",
        "repository_id": "repo-1",
        "repository_state": "commit-1",
    }
    values.update(overrides)
    return Provenance(**values)


@pytest.fixture
def store(tmp_path):
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    investigation_repo = SQLiteInvestigationRepository(database)
    investigation = Investigation(
        WorkItemIntent(provider="test", work_item_id="1", title="Investigate"),
    )
    investigation_repo.create(investigation, provenance(source_type="work_item", source_id="1"))
    return database, investigation


def save_evidence(store, investigation):
    database, _ = store
    evidence = Evidence(provenance=provenance(location="src/app.py"), content="support")
    SQLiteProvenanceRepository(database).save_evidence(evidence)
    return evidence


def test_knowledge_categories_and_fact_support(store):
    _, investigation = store
    evidence = save_evidence(store, investigation)
    repository = SQLiteInvestigationKnowledgeRepository(store[0])

    fact = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.FACT,
        statement="Payments call the gateway.",
        evidence_ids=(evidence.id,),
    )
    repository.save_knowledge(fact)

    assert repository.facts(investigation.id) == (fact,)
    assert repository.get_knowledge(fact.id) == fact


def test_hypothesis_does_not_auto_promote_and_unknown_can_have_explanatory_evidence(store):
    _, investigation = store
    evidence = save_evidence(store, investigation)
    repository = SQLiteInvestigationKnowledgeRepository(store[0])

    hypothesis = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.HYPOTHESIS,
        statement="Payments may be retried.",
        evidence_ids=(evidence.id,),
    )
    unknown = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.UNKNOWN,
        statement="Retry policy is not established.",
        evidence_ids=(evidence.id,),
    )
    repository.save_knowledge(hypothesis)
    repository.save_knowledge(unknown)

    assert repository.hypotheses(investigation.id) == (hypothesis,)
    assert repository.unknowns(investigation.id) == (unknown,)
    assert repository.get_knowledge(hypothesis.id).category is KnowledgeCategory.HYPOTHESIS


def test_knowledge_history_preserves_state_changes(store):
    _, investigation = store
    evidence = save_evidence(store, investigation)
    repository = SQLiteInvestigationKnowledgeRepository(store[0])

    item = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.UNKNOWN,
        statement="Retry policy is unknown.",
    )
    repository.save_knowledge(item)
    repository.change_knowledge_state(
        item.id, KnowledgeCategory.HYPOTHESIS, evidence_ids=(evidence.id,)
    )
    repository.change_knowledge_state(
        item.id, KnowledgeCategory.FACT, evidence_ids=(evidence.id,)
    )

    history = repository.knowledge_history(item.id)
    assert [change.new_category for change in history] == [
        KnowledgeCategory.UNKNOWN,
        KnowledgeCategory.HYPOTHESIS,
        KnowledgeCategory.FACT,
    ]
    assert history[1].prior_category is KnowledgeCategory.UNKNOWN
    assert history[2].prior_category is KnowledgeCategory.HYPOTHESIS
    assert repository.get_knowledge(item.id).category is KnowledgeCategory.FACT


def test_invalid_reference_is_atomic(store):
    _, investigation = store
    repository = SQLiteInvestigationKnowledgeRepository(store[0])
    item = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.FACT,
        statement="Unsupported fact.",
        evidence_ids=(uuid4(),),
    )

    with pytest.raises(ValueError, match="unknown evidence"):
        repository.save_knowledge(item)

    assert repository.get_knowledge(item.id) is None


def test_question_resolution_is_retained(store):
    _, investigation = store
    evidence = save_evidence(store, investigation)
    repository = SQLiteInvestigationKnowledgeRepository(store[0])
    question = InvestigationQuestion(investigation_id=investigation.id, text="Where is payment retried?")
    repository.save_question(question)
    resolved = repository.resolve_question(question.id, evidence_ids=(evidence.id,))

    assert resolved.status is QuestionStatus.RESOLVED
    assert repository.get_question(question.id) == resolved
    assert repository.open_questions(investigation.id) == ()


def test_finding_association_and_supporting_evidence(store):
    database, investigation = store
    evidence = save_evidence(store, investigation)
    finding = Finding(
        statement="Payment delegates to the gateway.",
        evidence_ids=(evidence.id,),
    )
    SQLiteProvenanceRepository(database).save_finding(finding)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    repository.associate_finding(investigation.id, finding.id)

    retrieved = repository.findings(investigation.id)
    assert len(retrieved) == 1
    assert retrieved[0].id == finding.id
    assert retrieved[0].investigation_id == investigation.id
    assert retrieved[0].evidence_ids == finding.evidence_ids
    assert repository.supporting_evidence(investigation.id) == (evidence,)


def test_action_round_trip_and_completed_filter(store):
    database, investigation = store
    repository = SQLiteInvestigationKnowledgeRepository(database)
    started = datetime.now(timezone.utc)
    action = InvestigationAction(
        investigation_id=investigation.id,
        action_type="inspect_repository",
        started_at=started,
        completed_at=started + timedelta(seconds=1),
        status=ActionStatus.COMPLETED,
        outcome="completed",
        provenance=provenance(source_type="repository", source_id="repo-1"),
    )
    repository.save_action(action)

    assert repository.actions(investigation.id, completed_only=True) == (action,)


def test_snapshot_is_explicitly_bounded(store):
    database, investigation = store
    evidence = save_evidence(store, investigation)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    for index in range(3):
        repository.save_knowledge(
            KnowledgeItem(
                investigation_id=investigation.id,
                category=KnowledgeCategory.FACT,
                statement=f"Fact {index}",
                evidence_ids=(evidence.id,),
            )
        )

    snapshot = repository.snapshot(investigation.id, budget=SnapshotBudget(max_records=2))

    assert snapshot.record_count <= 2
    assert snapshot.truncated is True


def test_domain_knowledge_is_immutable():
    knowledge = KnowledgeItem(
        investigation_id=uuid4(),
        category=KnowledgeCategory.UNKNOWN,
        statement="Unknown",
    )
    with pytest.raises(AttributeError):
        knowledge.statement = "changed"


def test_invalid_question_resolution_reference_is_atomic(store):
    database, investigation = store
    repository = SQLiteInvestigationKnowledgeRepository(database)
    question = InvestigationQuestion(investigation_id=investigation.id, text="Which gateway is used?")
    repository.save_question(question)

    with pytest.raises(ValueError, match="unknown evidence"):
        repository.resolve_question(question.id, evidence_ids=(uuid4(),))

    restored = repository.get_question(question.id)
    assert restored == question
    assert repository.open_questions(investigation.id) == (question,)


def test_action_with_invalid_reference_is_atomic(store):
    database, investigation = store
    repository = SQLiteInvestigationKnowledgeRepository(database)
    started = datetime.now(timezone.utc)
    action = InvestigationAction(
        investigation_id=investigation.id,
        action_type="inspect_repository",
        started_at=started,
        completed_at=started + timedelta(seconds=1),
        status=ActionStatus.COMPLETED,
        outcome="completed",
        provenance=provenance(source_type="repository", source_id="repo-1"),
        evidence_ids=(uuid4(),),
    )

    with pytest.raises(ValueError, match="unknown evidence"):
        repository.save_action(action)

    assert repository.actions(investigation.id) == ()


def test_fact_state_change_without_evidence_is_rejected_without_history_change(store):
    _, investigation = store
    repository = SQLiteInvestigationKnowledgeRepository(store[0])
    item = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.UNKNOWN,
        statement="Gateway ownership is unknown.",
    )
    repository.save_knowledge(item)

    with pytest.raises(ValueError, match="facts require"):
        repository.change_knowledge_state(item.id, KnowledgeCategory.FACT)

    assert repository.get_knowledge(item.id).category is KnowledgeCategory.UNKNOWN
    assert len(repository.knowledge_history(item.id)) == 1


def test_domain_rejects_invalid_question_resolution_state():
    with pytest.raises(ValueError, match="resolved_at"):
        InvestigationQuestion(
            investigation_id=uuid4(),
            text="Unresolved",
            status=QuestionStatus.RESOLVED,
        )


def test_snapshot_does_not_return_more_records_than_budget(store):
    _, investigation = store
    repository = SQLiteInvestigationKnowledgeRepository(store[0])
    for index in range(10):
        repository.save_knowledge(
            KnowledgeItem(
                investigation_id=investigation.id,
                category=KnowledgeCategory.UNKNOWN,
                statement=f"Unknown {index}",
            )
        )

    snapshot = repository.snapshot(investigation.id, budget=SnapshotBudget(max_records=3))

    assert snapshot.record_count == 3
    assert snapshot.truncated is True


def test_concurrent_knowledge_changes_are_serialized(store):
    database, investigation = store
    evidence = save_evidence(store, investigation)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    item = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.UNKNOWN,
        statement="Retry policy is being investigated.",
    )
    repository.save_knowledge(item)

    def change(category):
        return SQLiteInvestigationKnowledgeRepository(database).change_knowledge_state(
            item.id,
            category,
            evidence_ids=(evidence.id,),
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                change,
                (KnowledgeCategory.HYPOTHESIS, KnowledgeCategory.FACT),
            )
        )

    assert len(results) == 2
    history = repository.knowledge_history(item.id)
    assert len(history) == 3
    assert history[0].new_category is KnowledgeCategory.UNKNOWN
    assert history[1].prior_category is history[0].new_category
    assert history[2].prior_category is history[1].new_category

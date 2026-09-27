from __future__ import annotations

from uuid import uuid4

import pytest

from context_engine.domain import (
    Evidence,
    Finding,
    FindingStatus,
    Investigation,
    Provenance,
    Relationship,
    WorkItemIntent,
)
from context_engine.persistence.sqlite import SQLiteDatabase
from context_engine.persistence.sqlite.knowledge import SQLiteInvestigationKnowledgeRepository
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository


def source(**overrides):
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
    investigation = Investigation(
        WorkItemIntent(provider="test", work_item_id="1", title="Investigate"),
    )
    # Reuse the lifecycle repository's prerequisite-free investigation creation path.
    from context_engine.persistence.sqlite.investigations import SQLiteInvestigationRepository
    SQLiteInvestigationRepository(database).create(
        investigation, source(source_type="work_item", source_id="1")
    )
    return database, investigation


def evidence(database):
    item = Evidence(
        content="gateway call observed",
        provenance=source(location="src/payment.py"),
    )
    SQLiteProvenanceRepository(database).save_evidence(item)
    return item


def test_finding_requires_evidence():
    with pytest.raises(ValueError, match="supporting evidence"):
        Finding(statement="unsupported", observation_ids=(uuid4(),))


def test_save_finding_round_trip_and_investigation_scope(store):
    database, investigation = store
    item = evidence(database)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    finding = Finding(
        investigation_id=investigation.id,
        statement="Payment delegates to the gateway.",
        explanation="The repository evidence shows the gateway call.",
        evidence_ids=(item.id,),
    )

    repository.save_finding(finding, investigation_id=investigation.id)

    assert repository.get_finding(finding.id) == finding
    assert repository.findings(investigation.id) == (finding,)


def test_finding_status_changes_are_historical_and_evidence_backed(store):
    database, investigation = store
    item = evidence(database)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    finding = Finding(
        investigation_id=investigation.id,
        statement="Payment delegates to the gateway.",
        evidence_ids=(item.id,),
    )
    repository.save_finding(finding, investigation_id=investigation.id)

    confirmed = repository.change_finding_status(
        finding.id, FindingStatus.CONFIRMED, evidence_ids=(item.id,)
    )
    rejected = repository.change_finding_status(
        finding.id, FindingStatus.REJECTED, evidence_ids=(item.id,)
    )

    assert confirmed.status is FindingStatus.CONFIRMED
    assert rejected.status is FindingStatus.REJECTED
    history = repository.finding_status_history(finding.id)
    assert [entry.new_status for entry in history] == [
        FindingStatus.UNRESOLVED,
        FindingStatus.CONFIRMED,
        FindingStatus.REJECTED,
    ]
    assert history[1].prior_status is FindingStatus.UNRESOLVED


def test_status_change_without_evidence_is_atomic(store):
    database, investigation = store
    item = evidence(database)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    finding = Finding(
        investigation_id=investigation.id,
        statement="Payment delegates to the gateway.",
        evidence_ids=(item.id,),
    )
    repository.save_finding(finding, investigation_id=investigation.id)

    with pytest.raises(ValueError, match="supporting evidence"):
        repository.change_finding_status(finding.id, FindingStatus.CONFIRMED, evidence_ids=())

    assert repository.get_finding(finding.id).status is FindingStatus.UNRESOLVED
    assert len(repository.finding_status_history(finding.id)) == 1


def test_contradictory_findings_coexist_without_overwrite(store):
    database, investigation = store
    item = evidence(database)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    first = Finding(
        investigation_id=investigation.id,
        statement="Payment retries automatically.",
        evidence_ids=(item.id,),
    )
    second = Finding(
        investigation_id=investigation.id,
        statement="Payment does not retry automatically.",
        evidence_ids=(item.id,),
    )
    repository.save_finding(first, investigation_id=investigation.id)
    repository.save_finding(second, investigation_id=investigation.id)

    relationship = repository.add_finding_relationship(
        first.id,
        "contradicts",
        second.id,
        target_kind="finding",
        evidence_ids=(item.id,),
    )

    assert relationship.relationship_type == "contradicts"
    assert repository.get_finding(first.id) == first
    assert repository.get_finding(second.id) == second
    assert len(repository.findings(investigation.id)) == 2
    assert repository.database is database


def test_finding_relationships_are_graph_relationships_with_provenance(store):
    database, investigation = store
    item = evidence(database)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    finding = Finding(
        investigation_id=investigation.id,
        statement="Payment delegates to the gateway.",
        evidence_ids=(item.id,),
    )
    repository.save_finding(finding, investigation_id=investigation.id)

    # A knowledge/question target can be supplied by the existing #11 store.
    from context_engine.domain.knowledge import InvestigationQuestion, KnowledgeCategory, KnowledgeItem
    question = InvestigationQuestion(investigation_id=investigation.id, text="Where is the gateway called?")
    knowledge = KnowledgeItem(
        investigation_id=investigation.id,
        category=KnowledgeCategory.HYPOTHESIS,
        statement="The payment service owns the gateway call.",
        evidence_ids=(item.id,),
    )
    repository.save_question(question)
    repository.save_knowledge(knowledge)

    supports = repository.add_finding_relationship(
        finding.id,
        "supports",
        knowledge.id,
        target_kind="knowledge",
        evidence_ids=(item.id,),
    )
    addresses = repository.add_finding_relationship(
        finding.id,
        "addresses",
        question.id,
        target_kind="question",
        evidence_ids=(item.id,),
    )

    from context_engine.persistence.sqlite.graph import SQLiteGraphRepository
    graph = SQLiteGraphRepository(database)
    assert graph.relationship_provenance(supports.id) == [("evidence", item.id)]
    assert graph.relationship_provenance(addresses.id) == [("evidence", item.id)]


def test_findings_can_be_filtered_by_status(store):
    database, investigation = store
    item = evidence(database)
    repository = SQLiteInvestigationKnowledgeRepository(database)
    unresolved = Finding(
        investigation_id=investigation.id,
        statement="Retry behavior is unresolved.",
        evidence_ids=(item.id,),
    )
    confirmed = Finding(
        investigation_id=investigation.id,
        statement="Gateway is used.",
        evidence_ids=(item.id,),
    )
    repository.save_finding(unresolved, investigation_id=investigation.id)
    repository.save_finding(confirmed, investigation_id=investigation.id)
    repository.change_finding_status(
        confirmed.id, FindingStatus.CONFIRMED, evidence_ids=(item.id,)
    )

    assert repository.findings_by_status(
        investigation.id, FindingStatus.UNRESOLVED
    ) == (unresolved,)
    assert repository.findings_by_status(
        investigation.id, FindingStatus.CONFIRMED
    )[0].status is FindingStatus.CONFIRMED
    assert repository.findings_by_status(
        investigation.id, FindingStatus.CONFIRMED
    )[0].id == confirmed.id

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

from context_engine.context import ContextBudget, ContextSnapshotProjector, SnapshotContext
from context_engine.domain import Evidence, Investigation, InvestigationState, Provenance, WorkItemIntent
from context_engine.domain.knowledge import KnowledgeCategory, KnowledgeItem


def make_context() -> SnapshotContext:
    investigation = Investigation(
        intent=WorkItemIntent(
            provider="test", work_item_id="42",
            title="Process payment", description="Understand payment processing",
        )
    )
    evidence = Evidence(
        content="repository evidence",
        provenance=Provenance(
            source_type="repository_observer", source_id="observation-1",
            repository_id="/repo", repository_state="state-1",
        ),
    )
    fact = KnowledgeItem(
        investigation_id=investigation.id, category=KnowledgeCategory.FACT,
        statement="Payment processing is present", evidence_ids=(evidence.id,),
    )
    return SnapshotContext(
        investigation=investigation, state=InvestigationState.CREATED,
        facts=(fact,), evidence=(evidence,),
    )


def test_snapshot_contains_required_categories() -> None:
    snapshot = ContextSnapshotProjector().project(make_context())
    payload = snapshot.as_dict()
    assert payload["objective"]["title"] == "Process payment"
    assert payload["state"] == "created"
    assert len(payload["facts"]) == 1
    assert len(payload["evidence"]) == 1
    assert payload["affordances"] == []
    assert "budget" in payload
    assert "provenance" in payload


def test_evidence_is_limited_to_referenced_records() -> None:
    context = make_context()
    unrelated = Evidence(
        content="raw unrelated repository dump",
        provenance=Provenance(
            source_type="repository_observer", source_id="observation-2",
            repository_id="/repo", repository_state="state-1",
        ),
    )
    snapshot = ContextSnapshotProjector().project(replace(
        context, evidence=(context.evidence[0], unrelated)
    ))
    assert len(snapshot.evidence) == 1
    assert snapshot.evidence[0]["content"] == "repository evidence"


def test_budget_omits_lower_priority_content_deterministically() -> None:
    snapshot = ContextSnapshotProjector().project(
        make_context(), budget=ContextBudget(max_tokens=120)
    )
    assert snapshot.budget["truncated"] is True
    assert snapshot.budget["omitted_counts"]
    assert snapshot.objective["title"] == "Process payment"


def test_serialization_is_deterministic() -> None:
    projector = ContextSnapshotProjector()
    assert projector.project(make_context()).to_json() == projector.project(make_context()).to_json()


def test_snapshot_excludes_raw_repository_content_and_history() -> None:
    payload = ContextSnapshotProjector().project(make_context()).as_dict()
    assert "repository_dump" not in payload
    assert "history" not in payload


def test_empty_state_is_valid_and_affordances_are_consumed_only() -> None:
    context = make_context()
    empty = replace(context, facts=(), evidence=())
    snapshot = ContextSnapshotProjector().project(empty)
    assert snapshot.facts == ()
    assert snapshot.evidence == ()


def test_budget_rejects_required_core_context_that_cannot_fit() -> None:
    context = make_context()
    try:
        ContextSnapshotProjector().project(context, budget=ContextBudget(max_tokens=1))
    except ValueError as exc:
        assert "objective" in str(exc)
    else:
        raise AssertionError("expected core budget failure")


def test_provenance_is_compact() -> None:
    snapshot = ContextSnapshotProjector().project(make_context())
    assert snapshot.provenance[0]["source_id"] == "observation-1"
    assert "content_hash" not in snapshot.provenance[0]

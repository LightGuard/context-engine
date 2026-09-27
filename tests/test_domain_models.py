from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from context_engine.domain import (
    Affordance,
    AffordanceCost,
    AffordanceKind,
    AffordancePrerequisite,
    AffordanceRisk,
    ExpectedInformation,
    Entity,
    Evidence,
    Finding,
    Investigation,
    Observation,
    Provenance,
    Relationship,
    WorkItemIntent,
)


def provenance(**overrides):
    values = {
        "source_type": "git",
        "source_id": "abc123",
        "repository_id": "repo-1",
        "repository_state": "commit-1",
    }
    values.update(overrides)
    return Provenance(**values)


def test_entity_is_generic_and_has_stable_identity_and_utc_timestamp() -> None:
    entity = Entity("repository", attributes={"name": "context-engine"})

    assert isinstance(entity.id, UUID)
    assert entity.id.version == 4
    assert entity.created_at.tzinfo is not None
    assert entity.created_at.utcoffset() == timezone.utc.utcoffset(entity.created_at)
    assert entity.attributes["name"] == "context-engine"


def test_entity_attributes_are_immutable() -> None:
    entity = Entity("file", attributes={"path": "README.md"})
    with pytest.raises(TypeError):
        entity.attributes["path"] = "other.md"  # type: ignore[index]


def test_relationship_is_directed_and_has_independent_identity() -> None:
    source = Entity("file")
    target = Entity("commit")
    first = Relationship(source.id, "changed_by", target.id)
    second = Relationship(source.id, "changed_by", target.id)

    assert first.source_id == second.source_id
    assert first.target_id == second.target_id
    assert first.relationship_type == second.relationship_type
    assert first.id != second.id


def test_investigation_records_structured_intent_without_sqlite_dependency() -> None:
    intent = WorkItemIntent(
        provider="azure_devops",
        work_item_id="12345",
        title="Understand order processing",
    )
    investigation = Investigation(intent)

    assert investigation.intent == intent
    assert investigation.intent.title == "Understand order processing"
    assert investigation.context_id is None


def test_provenance_requires_source_and_repository_identity_and_state() -> None:
    with pytest.raises(ValueError, match="source_id"):
        Provenance("git", repository_id="repo-1", repository_state="commit-1")
    with pytest.raises(ValueError, match="repository_id"):
        Provenance("git", source_id="abc", repository_state="commit-1")
    with pytest.raises(ValueError, match="repository_state"):
        Provenance("git", source_id="abc", repository_id="repo-1")


def test_observation_and_evidence_require_traceable_provenance() -> None:
    source = provenance(location="src/app.py")
    observation = Observation("Function calls payment service", (source,), observer_type="repository")
    evidence = Evidence(provenance=source, content="source excerpt")

    assert observation.provenance == (source,)
    assert evidence.provenance == source


def test_observation_is_not_a_finding() -> None:
    source = provenance()
    observation = Observation("Method calls payment service", (source,))
    finding = Finding(
        "Payment processing is part of this workflow",
        observation_ids=(observation.id,),
        evidence_ids=(uuid4(),),
    )

    assert observation.content != finding.statement
    assert finding.observation_ids == (observation.id,)


def test_finding_requires_supporting_records() -> None:
    with pytest.raises(ValueError, match="requires at least one"):
        Finding("Unsupported conclusion")


def test_affordance_contains_contract_fields_but_no_execution_state() -> None:
    investigation = Investigation(
        WorkItemIntent(
            provider="azure_devops",
            work_item_id="12345",
            title="Understand payment workflow",
        )
    )
    affordance = Affordance(
        investigation_id=investigation.id,
        kind=AffordanceKind.INSPECT_REPOSITORY,
        reason="The current findings leave the payment boundary uncertain.",
        prerequisites=(
            AffordancePrerequisite("finding", "payment-boundary-v1"),
        ),
        expected_information=(
            ExpectedInformation("repository-evidence", "Payment handler implementation details"),
        ),
        cost=AffordanceCost.LOW,
        risk=AffordanceRisk.LOW,
        parameters={"path": "src/payment.py"},
    )

    assert affordance.investigation_id == investigation.id
    assert affordance.action == "inspect-repository"
    assert affordance.prerequisites[0].reference_type == "finding"
    assert affordance.expected_information[0].information_type == "repository-evidence"
    assert not hasattr(affordance, "status")
    assert not hasattr(affordance, "completed")


def test_domain_models_use_utc_normalization() -> None:
    local = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    evidence = Evidence(provenance(), captured_at=local)
    finding = Finding(
        "Observed behavior is consistent with payment processing",
        evidence_ids=(evidence.id,),
        created_at=local,
    )

    assert finding.created_at.tzinfo is timezone.utc


def test_domain_imports_without_persistence_module() -> None:
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-c", "import context_engine.domain; import sys; assert not any(name.startswith('context_engine.persistence') for name in sys.modules)"],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr

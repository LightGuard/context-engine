from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest

from context_engine.domain import (
    Affordance,
    Entity,
    Evidence,
    Finding,
    Investigation,
    Observation,
    Provenance,
    Relationship,
)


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


def test_investigation_records_intent_without_sqlite_dependency() -> None:
    investigation = Investigation("Understand order processing")

    assert investigation.intent == "Understand order processing"
    assert investigation.context_id is None


def test_observation_and_evidence_require_traceable_provenance() -> None:
    provenance = Provenance(source_type="git", source_id="abc123", location="src/app.py")
    observation = Observation("Function calls payment service", (provenance,), observer_type="repository")
    evidence = Evidence(provenance=provenance, content="source excerpt")

    assert observation.provenance == (provenance,)
    assert evidence.provenance == provenance


def test_observation_is_not_a_finding() -> None:
    provenance = Provenance(source_type="git", source_id="abc123")
    observation = Observation("Method calls payment service", (provenance,))
    finding = Finding("Payment processing is part of this workflow", observation_ids=(observation.id,))

    assert observation.content != finding.statement
    assert finding.observation_ids == (observation.id,)


def test_finding_requires_supporting_records() -> None:
    with pytest.raises(ValueError, match="requires at least one"):
        Finding("Unsupported conclusion")


def test_affordance_contains_generation_context_but_no_execution_state() -> None:
    investigation = Investigation("Understand payment workflow")
    affordance = Affordance(
        action="inspect payment handler",
        rationale="The current findings leave the payment boundary uncertain.",
        investigation_id=investigation.id,
        generation_context="finding:payment-boundary-v1",
        action_key="inspect-payment-handler",
    )

    assert affordance.investigation_id == investigation.id
    assert affordance.generation_context
    assert not hasattr(affordance, "status")
    assert not hasattr(affordance, "completed")


def test_domain_models_use_utc_normalization() -> None:
    local = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    evidence = Evidence(Provenance("git", source_id="abc"))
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

from __future__ import annotations

import sqlite3
from uuid import uuid4

import pytest

from context_engine.domain import Evidence, Finding, Observation, Provenance
from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.provenance import SQLiteProvenanceRepository


@pytest.fixture
def provenance(tmp_path) -> SQLiteProvenanceRepository:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    return SQLiteProvenanceRepository(database)


def test_observation_round_trip_preserves_content_and_all_provenance(provenance):
    observation = Observation(
        content="repository contains an application entry point",
        observer_type="repository",
        provenance=(
            Provenance(source_type="repository", source_id="repo-1"),
            Provenance(source_type="file", location="src/main.py", content_hash="abc123"),
        ),
    )
    investigation_id = uuid4()

    provenance.save_observation(
        observation,
        investigation_ids=(investigation_id,),
    )

    assert provenance.get_observation(observation.id) == observation
    assert provenance.observation_investigations(observation.id) == (investigation_id,)


def test_missing_observation_returns_none(provenance):
    assert provenance.get_observation(uuid4()) is None


def test_observation_write_is_atomic(provenance):
    observation = Observation(
        content="partial writes must not survive",
        observer_type="repository",
        provenance=(Provenance(source_type="file", location="src/main.py"),),
    )
    investigation_id = uuid4()

    with pytest.raises(sqlite3.IntegrityError):
        provenance.save_observation(
            observation,
            investigation_ids=(investigation_id, investigation_id),
        )

    assert provenance.get_observation(observation.id) is None


def test_observation_history_is_not_silently_overwritten(provenance):
    observation = Observation(
        content="original",
        observer_type="repository",
        provenance=(Provenance(source_type="file", location="src/main.py"),),
    )
    provenance.save_observation(observation)

    replacement = Observation(
        id=observation.id,
        content="replacement",
        observed_at=observation.observed_at,
        observer_type="repository",
        provenance=observation.provenance,
    )

    with pytest.raises(sqlite3.IntegrityError):
        provenance.save_observation(replacement)

    assert provenance.get_observation(observation.id) == observation


def test_evidence_round_trip_preserves_provenance(provenance):
    evidence = Evidence(
        content="file metadata captured during repository observation",
        provenance=Provenance(
            source_type="file",
            location="src/example.py",
            content_hash="deadbeef",
        ),
    )

    provenance.save_evidence(evidence)

    assert provenance.get_evidence(evidence.id) == evidence


def test_finding_round_trip_preserves_supporting_observations_and_evidence(provenance):
    observation = Observation(
        content="payment handler calls gateway",
        observer_type="repository",
        provenance=(Provenance(source_type="file", location="src/payment.py"),),
    )
    evidence = Evidence(
        content="matching source fragment",
        provenance=Provenance(source_type="file", location="src/payment.py"),
    )
    provenance.save_observation(observation)
    provenance.save_evidence(evidence)

    finding = Finding(
        statement="Payment processing delegates to the gateway.",
        observation_ids=(observation.id,),
        evidence_ids=(evidence.id,),
    )
    provenance.save_finding(finding)

    assert provenance.get_finding(finding.id) == finding


def test_finding_requires_persisted_support(provenance):
    finding = Finding(
        statement="unsupported finding",
        observation_ids=(uuid4(),),
    )

    with pytest.raises(ValueError, match="unknown observation"):
        provenance.save_finding(finding)

    assert provenance.get_finding(finding.id) is None


def test_finding_write_is_atomic_when_one_support_reference_is_invalid(provenance):
    observation = Observation(
        content="known observation",
        observer_type="repository",
        provenance=(Provenance(source_type="file", location="src/main.py"),),
    )
    provenance.save_observation(observation)

    finding = Finding(
        statement="partially supported finding",
        observation_ids=(observation.id, uuid4()),
    )

    with pytest.raises(ValueError, match="unknown observation"):
        provenance.save_finding(finding)

    assert provenance.get_finding(finding.id) is None

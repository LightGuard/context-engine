from __future__ import annotations

import json
from dataclasses import replace

from context_engine.context import ContextBudget, ContextSnapshotProjector
from context_engine.measurement import (
    BASELINE_SCHEMA_VERSION,
    BaselineMeasurement,
    MeasurementValue,
    OperationMeasurement,
    ScenarioMeasurement,
    measure_serialized,
)


def test_measure_serialized_uses_context_snapshot_estimator() -> None:
    projector = ContextSnapshotProjector()

    measurement = measure_serialized(
        {"text": "hello"},
        token_estimator=projector.estimate_tokens,
    )

    assert measurement.characters == len('{"text":"hello"}')
    assert measurement.bytes == measurement.characters
    assert measurement.approximate_tokens == projector.estimate_tokens({"text": "hello"})


def test_measurement_artifact_has_comparison_stable_structure() -> None:
    artifact = BaselineMeasurement(
        engine_version="0.1.0",
        source_revision="test-revision",
        started_at_utc="2026-01-01T00:00:00+00:00",
        run_id="test-run",
        fixture={"kind": "deterministic"},
        configuration={"snapshot_budget_tokens": 120},
        scenarios=(
            ScenarioMeasurement(
                scenario="snapshot",
                description="bounded snapshot",
                metrics={"included": {"facts": 1}},
                operations=(
                    OperationMeasurement(
                        "project",
                        1.23456,
                        {"estimated_tokens": 10},
                    ),
                ),
            ),
        ),
    )

    payload = json.loads(artifact.to_json())

    assert payload["schema_version"] == BASELINE_SCHEMA_VERSION
    assert payload["engine"]["source_revision"] == "test-revision"
    assert payload["scenarios"][0]["metrics"]["included"]["facts"] == 1
    assert payload["scenarios"][0]["operations"][0]["elapsed_ms"] == 1.235
    assert payload["informational"] == []


def test_measurement_value_rejects_negative_values() -> None:
    try:
        MeasurementValue(characters=-1, bytes=0, approximate_tokens=0)
    except ValueError as exc:
        assert "negative" in str(exc)
    else:
        raise AssertionError("expected negative measurement rejection")


def test_context_projector_exposes_pre_budget_representation() -> None:
    from context_engine.context import SnapshotContext
    from context_engine.domain import Investigation, InvestigationState, WorkItemIntent

    investigation = Investigation(
        WorkItemIntent(
            provider="test",
            work_item_id="42",
            title="Process payment",
            description="Understand payment processing",
        )
    )
    context = SnapshotContext(
        investigation=investigation,
        state=InvestigationState.CREATED,
    )
    projector = ContextSnapshotProjector()

    available = projector.available_representation(context)
    snapshot = projector.project(context, budget=ContextBudget(max_tokens=1200))

    assert available["objective"]["title"] == snapshot.objective["title"]
    assert available["state"] == snapshot.state
    assert available["facts"] == []
    assert available["evidence"] == []

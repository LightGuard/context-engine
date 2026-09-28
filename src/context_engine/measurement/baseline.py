"""Small, schema-stable data structures for context-efficiency measurements."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Mapping, Sequence


BASELINE_SCHEMA_VERSION = 1


def canonical_json(value: object) -> str:
    """Return the canonical JSON representation used by measurement artifacts."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


@dataclass(frozen=True, slots=True)
class MeasurementValue:
    """Size measurements for one canonical serialized representation."""

    characters: int
    bytes: int
    approximate_tokens: int

    def __post_init__(self) -> None:
        if min(self.characters, self.bytes, self.approximate_tokens) < 0:
            raise ValueError("measurement values must not be negative")

    def as_dict(self) -> dict[str, int]:
        return {
            "characters": self.characters,
            "bytes": self.bytes,
            "approximate_tokens": self.approximate_tokens,
        }


def measure_serialized(value: object, *, token_estimator) -> MeasurementValue:
    """Measure a value using the supplied #18 deterministic token estimator."""
    serialized = canonical_json(value)
    encoded = serialized.encode("utf-8")
    return MeasurementValue(
        characters=len(serialized),
        bytes=len(encoded),
        approximate_tokens=token_estimator(value),
    )


@dataclass(frozen=True, slots=True)
class OperationMeasurement:
    name: str
    elapsed_ms: float
    metrics: Mapping[str, object] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "elapsed_ms": round(self.elapsed_ms, 3),
            "metrics": dict(self.metrics),
        }


@dataclass(frozen=True, slots=True)
class ScenarioMeasurement:
    scenario: str
    description: str
    metrics: Mapping[str, object]
    operations: Sequence[OperationMeasurement] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "scenario": self.scenario,
            "description": self.description,
            "metrics": dict(self.metrics),
            "operations": [operation.as_dict() for operation in self.operations],
        }


@dataclass(frozen=True, slots=True)
class BaselineMeasurement:
    engine_version: str
    source_revision: str
    started_at_utc: str
    run_id: str
    fixture: Mapping[str, object]
    configuration: Mapping[str, object]
    scenarios: Sequence[ScenarioMeasurement]
    informational: Sequence[ScenarioMeasurement] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": BASELINE_SCHEMA_VERSION,
            "run": {
                "run_id": self.run_id,
                "started_at_utc": self.started_at_utc,
            },
            "engine": {
                "version": self.engine_version,
                "source_revision": self.source_revision,
            },
            "fixture": dict(self.fixture),
            "configuration": dict(self.configuration),
            "scenarios": [scenario.as_dict() for scenario in self.scenarios],
            "informational": [
                scenario.as_dict() for scenario in self.informational
            ],
        }

    def to_json(self) -> str:
        return canonical_json(self.as_dict())

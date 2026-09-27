"""MVP affordance contract."""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any, Mapping
from uuid import UUID, NAMESPACE_URL, uuid5

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)

def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)

def _freeze_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({str(k): _freeze_json(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(v) for v in value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    raise ValueError("affordance parameters must contain JSON-compatible values")

def _json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(v) for v in value]
    return value

def _canonical_parameters(parameters: Mapping[str, Any]) -> str:
    return json.dumps(_json_value(parameters), sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)

class AffordanceKind(str, Enum):
    INSPECT_REPOSITORY = "inspect-repository"

class AffordanceCost(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

class AffordanceRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

@dataclass(frozen=True, slots=True)
class AffordancePrerequisite:
    reference_type: str
    reference_id: str
    satisfied: bool = True
    def __post_init__(self) -> None:
        if not self.reference_type.strip():
            raise ValueError("prerequisite reference_type must not be empty")
        if not self.reference_id.strip():
            raise ValueError("prerequisite reference_id must not be empty")
    def as_dict(self) -> dict[str, Any]:
        return {"reference_type": self.reference_type, "reference_id": self.reference_id, "satisfied": self.satisfied}

@dataclass(frozen=True, slots=True)
class ExpectedInformation:
    information_type: str
    description: str
    def __post_init__(self) -> None:
        if not self.information_type.strip():
            raise ValueError("expected information_type must not be empty")
        if not self.description.strip():
            raise ValueError("expected information description must not be empty")
    def as_dict(self) -> dict[str, str]:
        return {"information_type": self.information_type, "description": self.description}

AFFORDANCE_ID_NAMESPACE = uuid5(NAMESPACE_URL, "https://lightguard.dev/context-engine/affordance")

def deterministic_affordance_id(kind: AffordanceKind | str, parameters: Mapping[str, Any]) -> UUID:
    normalized_kind = kind.value if isinstance(kind, AffordanceKind) else str(kind)
    return uuid5(AFFORDANCE_ID_NAMESPACE, f"{normalized_kind}:{_canonical_parameters(parameters)}")

@dataclass(frozen=True, slots=True)
class Affordance:
    investigation_id: UUID
    kind: AffordanceKind
    reason: str
    prerequisites: tuple[AffordancePrerequisite, ...]
    expected_information: tuple[ExpectedInformation, ...]
    cost: AffordanceCost
    risk: AffordanceRisk
    parameters: Mapping[str, Any]
    id: UUID | None = None
    created_at: datetime = field(default_factory=_utc_now)

    def __post_init__(self) -> None:
        if not isinstance(self.kind, AffordanceKind):
            raise ValueError("kind must be an AffordanceKind")
        if not self.reason.strip():
            raise ValueError("reason must not be empty")
        if not self.prerequisites:
            raise ValueError("affordance requires at least one prerequisite")
        if not self.expected_information:
            raise ValueError("affordance requires expected_information")
        if not isinstance(self.cost, AffordanceCost):
            raise ValueError("cost must be an AffordanceCost")
        if not isinstance(self.risk, AffordanceRisk):
            raise ValueError("risk must be an AffordanceRisk")
        frozen = _freeze_json(self.parameters)
        if not isinstance(frozen, Mapping) or not frozen:
            raise ValueError("parameters must be a non-empty JSON object")
        object.__setattr__(self, "parameters", frozen)
        object.__setattr__(self, "prerequisites", tuple(self.prerequisites))
        object.__setattr__(self, "expected_information", tuple(self.expected_information))
        object.__setattr__(self, "created_at", _require_utc(self.created_at))
        expected_id = deterministic_affordance_id(self.kind, self.parameters)
        if self.id is not None and self.id != expected_id:
            raise ValueError("affordance id does not match deterministic action identity")
        object.__setattr__(self, "id", expected_id)

    @property
    def action(self) -> str:
        return self.kind.value

    def canonical_parameters(self) -> str:
        return _canonical_parameters(self.parameters)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id), "kind": self.kind.value, "reason": self.reason,
            "prerequisites": [x.as_dict() for x in self.prerequisites],
            "expected_information": [x.as_dict() for x in self.expected_information],
            "cost": self.cost.value, "risk": self.risk.value,
            "parameters": _json_value(self.parameters),
        }

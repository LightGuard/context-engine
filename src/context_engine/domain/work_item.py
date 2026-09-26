"""Versioned canonical work-item intent domain model."""

from __future__ import annotations

import json
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping


CURRENT_INTENT_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class AcceptanceCriterion:
    id: str
    text: str

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("criterion id must not be empty")
        if not self.text.strip():
            raise ValueError("criterion text must not be empty")


@dataclass(frozen=True, slots=True)
class WorkItemIntent:
    provider: str
    work_item_id: str
    title: str
    description: str | None = None
    acceptance_criteria: tuple[AcceptanceCriterion, ...] = ()
    schema_version: int = CURRENT_INTENT_SCHEMA_VERSION
    metadata: Mapping[str, str] = MappingProxyType({})

    def __post_init__(self) -> None:
        if self.schema_version != CURRENT_INTENT_SCHEMA_VERSION:
            raise ValueError(f"unsupported work-item intent schema version: {self.schema_version}")
        for name, value in (("provider", self.provider), ("work_item_id", self.work_item_id), ("title", self.title)):
            if not value.strip():
                raise ValueError(f"{name} must not be empty")
        if self.description is not None and not self.description.strip():
            object.__setattr__(self, "description", None)
        criteria = tuple(self.acceptance_criteria)
        ids = [criterion.id for criterion in criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("acceptance criterion ids must be unique")
        object.__setattr__(self, "acceptance_criteria", criteria)
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "WorkItemIntent":
        version = payload.get("schema_version", CURRENT_INTENT_SCHEMA_VERSION)
        if not isinstance(version, int) or isinstance(version, bool):
            raise ValueError("schema_version must be an integer")
        criteria_payload = payload.get("acceptance_criteria", [])
        if criteria_payload is None:
            criteria_payload = []
        if not isinstance(criteria_payload, list):
            raise ValueError("acceptance_criteria must be an array")
        criteria: list[AcceptanceCriterion] = []
        for index, item in enumerate(criteria_payload, start=1):
            if not isinstance(item, Mapping):
                raise ValueError(f"acceptance_criteria[{index - 1}] must be an object")
            criterion_id = item.get("id", f"criterion-{index}")
            text = item.get("text")
            if not isinstance(criterion_id, str) or not isinstance(text, str):
                raise ValueError(f"acceptance_criteria[{index - 1}] requires string id and text")
            criteria.append(AcceptanceCriterion(criterion_id, text))
        metadata = payload.get("metadata", {})
        if not isinstance(metadata, Mapping) or any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in metadata.items()
        ):
            raise ValueError("metadata must be an object of string values")
        return cls(
            provider=_required_string(payload, "provider"),
            work_item_id=_required_string(payload, "work_item_id"),
            title=_required_string(payload, "title"),
            description=_optional_string(payload, "description"),
            acceptance_criteria=tuple(criteria),
            schema_version=version,
            metadata=metadata,
        )

    @classmethod
    def from_json(cls, text: str) -> "WorkItemIntent":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("work-item intent must contain valid JSON") from exc
        if not isinstance(payload, Mapping):
            raise ValueError("work-item intent JSON must contain an object")
        return cls.from_dict(payload)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "provider": self.provider,
            "work_item_id": self.work_item_id,
            "title": self.title,
            "description": self.description,
            "acceptance_criteria": [
                {"id": criterion.id, "text": criterion.text}
                for criterion in self.acceptance_criteria
            ],
            "metadata": dict(self.metadata),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


def _required_string(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _optional_string(payload: Mapping[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string when provided")
    return value

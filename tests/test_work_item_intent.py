from __future__ import annotations

import json

import pytest

from context_engine.domain import AcceptanceCriterion, WorkItemIntent


def test_canonical_intent_round_trips_deterministically() -> None:
    intent = WorkItemIntent(
        provider="azure_devops",
        work_item_id="12345",
        title="Process an order",
        description="Capture the order-processing intent.",
        acceptance_criteria=(AcceptanceCriterion("criterion-1", "Order is accepted."),),
    )

    restored = WorkItemIntent.from_json(intent.to_json())

    assert restored == intent
    assert json.loads(intent.to_json())["schema_version"] == 1


def test_missing_optional_intent_fields_are_explicitly_absent() -> None:
    intent = WorkItemIntent.from_dict(
        {"provider": "azure_devops", "work_item_id": "12345", "title": "Process an order"}
    )

    assert intent.description is None
    assert intent.acceptance_criteria == ()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"provider": "azure_devops", "work_item_id": "12345"},
        {"provider": "azure_devops", "work_item_id": "12345", "title": ""},
        {"provider": "azure_devops", "work_item_id": "12345", "title": "x", "acceptance_criteria": "bad"},
    ],
)
def test_required_or_structured_intent_input_is_rejected(payload) -> None:
    with pytest.raises(ValueError):
        WorkItemIntent.from_dict(payload)


def test_criterion_ids_are_unique() -> None:
    with pytest.raises(ValueError, match="unique"):
        WorkItemIntent(
            provider="azure_devops",
            work_item_id="12345",
            title="Process an order",
            acceptance_criteria=(
                AcceptanceCriterion("same", "First"),
                AcceptanceCriterion("same", "Second"),
            ),
        )


def test_intent_is_immutable() -> None:
    intent = WorkItemIntent("azure_devops", "12345", "Process an order")

    with pytest.raises((AttributeError, TypeError)):
        intent.title = "Changed"  # type: ignore[misc]
    with pytest.raises(TypeError):
        intent.metadata["x"] = "y"  # type: ignore[index]

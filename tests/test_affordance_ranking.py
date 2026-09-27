from __future__ import annotations

from uuid import uuid4

import pytest

from context_engine.affordances import (
    AffordanceRankingContext,
    AffordanceRankingPolicy,
    AffordanceRankingWeights,
    DeterministicAffordanceRanker,
)
from context_engine.domain import (
    Affordance,
    AffordanceCost,
    AffordanceKind,
    AffordancePrerequisite,
    AffordanceRisk,
    ExpectedInformation,
    WorkItemIntent,
)
from context_engine.domain.knowledge import InvestigationQuestion, KnowledgeCategory, KnowledgeItem


class Context:
    def __init__(self, value: AffordanceRankingContext) -> None:
        self.value = value

    def context(self, investigation_id):
        return self.value


def make_context(investigation_id, *, unresolved: bool = True):
    intent = WorkItemIntent(
        provider="test",
        work_item_id="1",
        title="Process payment",
        description="Inspect repository payment workflow",
    )
    unknowns = (
        KnowledgeItem(
            investigation_id=investigation_id,
            category=KnowledgeCategory.UNKNOWN,
            statement="Payment workflow is not yet understood",
        ),
    ) if unresolved else ()
    questions = (
        InvestigationQuestion(
            investigation_id=investigation_id,
            text="Where is payment processing implemented?",
        ),
    ) if unresolved else ()
    return AffordanceRankingContext(
        investigation_id=investigation_id,
        intent=intent,
        unknowns=unknowns,
        open_questions=questions,
    )


def make_affordance(
    investigation_id,
    *,
    cost=AffordanceCost.LOW,
    risk=AffordanceRisk.LOW,
    satisfied=True,
    suffix="",
):
    return Affordance(
        investigation_id=investigation_id,
        kind=AffordanceKind.INSPECT_REPOSITORY,
        reason="Need current repository evidence",
        prerequisites=(
            AffordancePrerequisite(
                reference_type="repository",
                reference_id="/repo",
                satisfied=satisfied,
            ),
        ),
        expected_information=(
            ExpectedInformation(
                information_type="repository-observation",
                description="Current repository evidence",
            ),
        ),
        cost=cost,
        risk=risk,
        parameters={
            "repository_id": "/repo",
            "repository_state": f"state-{suffix or '1'}",
            "configuration_fingerprint": "config-1",
        },
    )


def test_ranking_is_deterministic_and_bounded() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(
        Context(make_context(investigation_id)),
        policy=AffordanceRankingPolicy(default_limit=3, safety_maximum=5),
    )
    candidates = tuple(
        make_affordance(investigation_id, suffix=str(index))
        for index in range(5)
    )

    first = ranker.rank(investigation_id, candidates)
    second = ranker.rank(investigation_id, candidates)

    assert len(first) == 3
    assert [(item.affordance.id, item.score.total) for item in first] == [
        (item.affordance.id, item.score.total) for item in second
    ]


def test_default_limit_is_three_and_safety_maximum_is_hard() -> None:
    policy = AffordanceRankingPolicy()
    assert policy.default_limit == 3
    assert policy.safety_maximum == 10

    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(Context(make_context(investigation_id)))

    with pytest.raises(ValueError, match="safety maximum"):
        ranker.rank(
            investigation_id,
            (make_affordance(investigation_id),),
            limit=11,
        )


def test_unsatisfied_prerequisites_are_filtered_before_scoring() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(Context(make_context(investigation_id)))
    candidate = make_affordance(investigation_id, satisfied=False)
    assert ranker.rank(investigation_id, (candidate,)) == ()


def test_candidates_from_another_investigation_are_filtered() -> None:
    investigation_id = uuid4()
    other = uuid4()
    ranker = DeterministicAffordanceRanker(Context(make_context(investigation_id)))
    assert ranker.rank(investigation_id, (make_affordance(other),)) == ()


def test_lower_cost_and_risk_improve_score() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(Context(make_context(investigation_id)))
    low = make_affordance(investigation_id, suffix="low")
    high = make_affordance(
        investigation_id,
        cost=AffordanceCost.HIGH,
        risk=AffordanceRisk.HIGH,
        suffix="high",
    )
    ranked = ranker.rank(investigation_id, (high, low), limit=2)
    assert ranked[0].affordance.id == low.id
    assert ranked[0].score.cost > ranked[1].score.cost
    assert ranked[0].score.risk > ranked[1].score.risk


def test_ranking_exposes_score_components_and_rationale() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(Context(make_context(investigation_id)))
    score = ranker.rank(
        investigation_id, (make_affordance(investigation_id),)
    )[0].score
    payload = score.as_dict()
    assert payload["affordance_id"] == str(score.affordance_id)
    assert 0.0 <= score.total <= 1.0
    assert all(term in score.rationale for term in (
        "relevance=", "information_gain=", "cost=", "risk="
    ))


def test_empty_and_small_candidate_sets_are_supported() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(Context(make_context(investigation_id)))
    assert ranker.rank(investigation_id, ()) == ()
    assert len(ranker.rank(
        investigation_id, (make_affordance(investigation_id),)
    )) == 1


def test_stable_id_breaks_ties() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(
        Context(make_context(investigation_id)),
        policy=AffordanceRankingPolicy(
            weights=AffordanceRankingWeights(
                relevance=0, information_gain=0, cost=1, risk=0
            ),
        ),
    )
    first = make_affordance(investigation_id, suffix="a")
    second = make_affordance(investigation_id, suffix="b")
    ranked = ranker.rank(investigation_id, (second, first), limit=2)
    assert [item.affordance.id for item in ranked] == sorted(
        [first.id, second.id], key=str
    )


def test_context_investigation_mismatch_is_rejected() -> None:
    investigation_id = uuid4()
    ranker = DeterministicAffordanceRanker(
        Context(make_context(uuid4()))
    )
    with pytest.raises(ValueError, match="does not match"):
        ranker.rank(investigation_id, ())


def test_ranker_does_not_mutate_context() -> None:
    investigation_id = uuid4()
    context = make_context(investigation_id)
    ranker = DeterministicAffordanceRanker(Context(context))
    before = context
    ranker.rank(investigation_id, (make_affordance(investigation_id),))
    assert context == before

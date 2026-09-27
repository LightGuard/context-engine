"""Deterministic MVP affordance ranking and bounding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from context_engine.domain import Affordance, Finding, InvestigationQuestion, KnowledgeItem, WorkItemIntent
from context_engine.domain.knowledge import KnowledgeCategory, QuestionStatus


@dataclass(frozen=True, slots=True)
class AffordanceRankingWeights:
    """Deterministic internal weights; callers may supply a future-compatible policy."""

    relevance: float = 0.40
    information_gain: float = 0.30
    cost: float = 0.20
    risk: float = 0.10

    def __post_init__(self) -> None:
        values = (self.relevance, self.information_gain, self.cost, self.risk)
        if any(value < 0 for value in values):
            raise ValueError("ranking weights must not be negative")
        if sum(values) <= 0:
            raise ValueError("ranking weights must contain a positive value")


@dataclass(frozen=True, slots=True)
class AffordanceRankingPolicy:
    """Bounding and scoring policy for one ranking request."""

    weights: AffordanceRankingWeights = AffordanceRankingWeights()
    default_limit: int = 3
    safety_maximum: int = 10

    def __post_init__(self) -> None:
        if self.default_limit <= 0:
            raise ValueError("default_limit must be greater than zero")
        if self.safety_maximum <= 0:
            raise ValueError("safety_maximum must be greater than zero")
        if self.default_limit > self.safety_maximum:
            raise ValueError("default_limit must not exceed safety_maximum")


@dataclass(frozen=True, slots=True)
class AffordanceRankingContext:
    """Persisted investigation state exposed to the ranker."""

    intent: WorkItemIntent
    unknowns: tuple[KnowledgeItem, ...] = ()
    open_questions: tuple[InvestigationQuestion, ...] = ()
    findings: tuple[Finding, ...] = ()


class RankingContextPort(Protocol):
    def context(self, investigation_id: UUID) -> AffordanceRankingContext: ...


@dataclass(frozen=True, slots=True)
class AffordanceScore:
    """Inspectable normalized score components for one candidate."""

    affordance_id: UUID
    relevance: float
    information_gain: float
    cost: float
    risk: float
    total: float
    rationale: str

    def as_dict(self) -> dict[str, object]:
        return {
            "affordance_id": str(self.affordance_id),
            "relevance": self.relevance,
            "information_gain": self.information_gain,
            "cost": self.cost,
            "risk": self.risk,
            "total": self.total,
            "rationale": self.rationale,
        }


@dataclass(frozen=True, slots=True)
class RankedAffordance:
    """A valid affordance paired with its deterministic ranking explanation."""

    affordance: Affordance
    score: AffordanceScore


class DeterministicAffordanceRanker:
    """Filter, score, order, and bound deterministic affordance candidates."""

    def __init__(
        self,
        context: RankingContextPort,
        *,
        policy: AffordanceRankingPolicy = AffordanceRankingPolicy(),
    ) -> None:
        self.context = context
        self.policy = policy

    def rank(
        self,
        investigation_id: UUID,
        candidates: tuple[Affordance, ...],
        *,
        limit: int | None = None,
    ) -> tuple[RankedAffordance, ...]:
        selected_limit = self.policy.default_limit if limit is None else limit
        if selected_limit <= 0:
            raise ValueError("limit must be greater than zero")
        if selected_limit > self.policy.safety_maximum:
            raise ValueError("limit exceeds ranking safety maximum")

        context = self.context.context(investigation_id)
        ranked = [
            self._score(candidate, context)
            for candidate in candidates
            if candidate.investigation_id == investigation_id
            and self._prerequisites_satisfied(candidate)
        ]
        ranked.sort(
            key=lambda item: (-item.score.total, str(item.affordance.id))
        )
        return tuple(ranked[:selected_limit])

    def _score(
        self,
        affordance: Affordance,
        context: AffordanceRankingContext,
    ) -> RankedAffordance:
        relevance = self._relevance(affordance, context)
        information_gain = self._information_gain(affordance, context)
        cost = self._inverse_level(affordance.cost.value)
        risk = self._inverse_level(affordance.risk.value)
        weights = self.policy.weights
        total = (
            relevance * weights.relevance
            + information_gain * weights.information_gain
            + cost * weights.cost
            + risk * weights.risk
        )
        total = round(total, 12)
        rationale = (
            f"relevance={relevance:.3f}, information_gain={information_gain:.3f}, "
            f"cost={cost:.3f}, risk={risk:.3f}; total={total:.3f}"
        )
        return RankedAffordance(
            affordance=affordance,
            score=AffordanceScore(
                affordance_id=affordance.id,
                relevance=relevance,
                information_gain=information_gain,
                cost=cost,
                risk=risk,
                total=total,
                rationale=rationale,
            ),
        )

    @staticmethod
    def _prerequisites_satisfied(affordance: Affordance) -> bool:
        return bool(affordance.prerequisites) and all(
            prerequisite.satisfied for prerequisite in affordance.prerequisites
        )

    @staticmethod
    def _relevance(
        affordance: Affordance,
        context: AffordanceRankingContext,
    ) -> float:
        """Measure explicit overlap between the candidate and persisted context."""

        text = " ".join(
            (
                context.intent.title,
                context.intent.description or "",
                *(criterion.text for criterion in context.intent.acceptance_criteria),
                *(item.statement for item in context.unknowns),
                *(question.text for question in context.open_questions),
                *(finding.statement for finding in context.findings),
            )
        ).lower()
        if not text:
            return 0.0

        candidate_terms = {
            token
            for token in (
                affordance.kind.value.replace("-", " "),
                *affordance.action.replace("-", " ").split(),
                *(
                    str(value).replace("-", " ")
                    for value in affordance.parameters.values()
                    if isinstance(value, str)
                ),
            )
            for token in token.split()
            if len(token) >= 4
        }
        if not candidate_terms:
            return 0.0

        matches = sum(1 for term in candidate_terms if term in text)
        return min(1.0, matches / max(1, min(3, len(candidate_terms))))

    @staticmethod
    def _information_gain(
        affordance: Affordance,
        context: AffordanceRankingContext,
    ) -> float:
        """Estimate unresolved information addressed by the declared output."""

        if not context.unknowns and not context.open_questions:
            return 0.25

        expected_types = {
            item.information_type
            for item in affordance.expected_information
        }
        if "repository-observation" in expected_types:
            # Repository observation provides direct evidence for every current
            # repository-state investigation, and therefore has useful gain when
            # explicit unresolved knowledge exists.
            return 1.0

        return 0.5

    @staticmethod
    def _inverse_level(value: str) -> float:
        return {"low": 1.0, "medium": 0.5, "high": 0.0}[value]

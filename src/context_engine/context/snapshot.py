"""Deterministic, bounded investigation context projection."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from context_engine.domain import (
    Affordance,
    Evidence,
    Finding,
    Investigation,
    InvestigationQuestion,
    InvestigationState,
    KnowledgeItem,
    Provenance,
)


@dataclass(frozen=True, slots=True)
class ContextBudget:
    max_tokens: int = 1200
    estimator_version: str = "utf8-bytes-div-4-v1"

    def __post_init__(self) -> None:
        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be greater than zero")
        if not self.estimator_version.strip():
            raise ValueError("estimator_version must not be empty")


@dataclass(frozen=True, slots=True)
class SnapshotContext:
    investigation: Investigation
    state: InvestigationState
    facts: tuple[KnowledgeItem, ...] = ()
    hypotheses: tuple[KnowledgeItem, ...] = ()
    unknowns: tuple[KnowledgeItem, ...] = ()
    open_questions: tuple[InvestigationQuestion, ...] = ()
    findings: tuple[Finding, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    affordances: tuple[Affordance, ...] = ()


@dataclass(frozen=True, slots=True)
class ContextSnapshot:
    objective: dict[str, object]
    state: str
    facts: tuple[dict[str, object], ...]
    hypotheses: tuple[dict[str, object], ...]
    unknowns: tuple[dict[str, object], ...]
    open_questions: tuple[dict[str, object], ...]
    findings: tuple[dict[str, object], ...]
    evidence: tuple[dict[str, object], ...]
    affordances: tuple[dict[str, object], ...]
    provenance: tuple[dict[str, object], ...]
    budget: dict[str, object]

    def as_dict(self) -> dict[str, object]:
        return {
            "objective": self.objective,
            "state": self.state,
            "facts": list(self.facts),
            "hypotheses": list(self.hypotheses),
            "unknowns": list(self.unknowns),
            "open_questions": list(self.open_questions),
            "findings": list(self.findings),
            "evidence": list(self.evidence),
            "affordances": list(self.affordances),
            "provenance": list(self.provenance),
            "budget": self.budget,
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class ContextProjectionPort(Protocol):
    def project(self, context: SnapshotContext, *, budget: ContextBudget) -> ContextSnapshot: ...


class ContextSnapshotProjector:
    """Project explicit canonical state into a bounded agent-facing view."""

    _ORDER = (
        ("unknowns", "uncertainties"),
        ("open_questions", "uncertainties"),
        ("findings", "findings"),
        ("facts", "facts"),
        ("hypotheses", "facts"),
        ("evidence", "evidence"),
        ("affordances", "affordances"),
        ("provenance", "provenance"),
    )

    def project(self, context: SnapshotContext, *, budget: ContextBudget = ContextBudget()) -> ContextSnapshot:
        objective = self._objective(context.investigation)
        core = {"objective": objective, "state": context.state.value}
        if self._estimate(core) > budget.max_tokens:
            raise ValueError("objective and investigation state exceed context budget")

        selected = {name: [] for name, _ in self._ORDER}
        omitted = {name: 0 for name, _ in self._ORDER}
        records = {
            "unknowns": tuple(sorted(context.unknowns, key=lambda x: str(x.id))),
            "open_questions": tuple(sorted(context.open_questions, key=lambda x: str(x.id))),
            "findings": tuple(sorted(context.findings, key=lambda x: str(x.id))),
            "facts": tuple(sorted(context.facts, key=lambda x: str(x.id))),
            "hypotheses": tuple(sorted(context.hypotheses, key=lambda x: str(x.id))),
            "evidence": self._relevant_evidence(context),
            "affordances": tuple(sorted(context.affordances, key=lambda x: str(x.id))),
            "provenance": self._provenance_records(context),
        }
        serializers = {
            "unknowns": self._knowledge,
            "open_questions": self._question,
            "findings": self._finding,
            "facts": self._knowledge,
            "hypotheses": self._knowledge,
            "evidence": self._evidence,
            "affordances": lambda x: x.as_dict(),
            "provenance": lambda x: x,
        }
        for name, _priority in self._ORDER:
            for value in records[name]:
                candidate = serializers[name](value)
                trial = {key: list(values) for key, values in selected.items()}
                trial[name].append(candidate)
                if self._fits(core, trial, omitted, budget):
                    selected[name].append(candidate)
                else:
                    omitted[name] += 1

        budget_meta = {
            "max_tokens": budget.max_tokens,
            "estimated_tokens": 0,
            "truncated": any(omitted.values()),
            "omitted_counts": {key: value for key, value in omitted.items() if value},
            "estimator_version": budget.estimator_version,
        }
        snapshot = ContextSnapshot(
            objective=objective,
            state=context.state.value,
            facts=tuple(selected["facts"]),
            hypotheses=tuple(selected["hypotheses"]),
            unknowns=tuple(selected["unknowns"]),
            open_questions=tuple(selected["open_questions"]),
            findings=tuple(selected["findings"]),
            evidence=tuple(selected["evidence"]),
            affordances=tuple(selected["affordances"]),
            provenance=tuple(selected["provenance"]),
            budget=budget_meta,
        )
        estimated = self._estimate(snapshot.as_dict())
        if estimated > budget.max_tokens:
            raise ValueError("snapshot budget metadata exceeds configured context budget")
        budget_meta["estimated_tokens"] = estimated
        return snapshot

    def available_representation(self, context: SnapshotContext) -> dict[str, object]:
        """Return the pre-budget candidates consumed by the snapshot projector.

        This is a measurement/diagnostic view of the same candidates used by
        project(). It does not select additional context or mutate state.
        """
        objective = self._objective(context.investigation)
        records = {
            "unknowns": tuple(sorted(context.unknowns, key=lambda x: str(x.id))),
            "open_questions": tuple(sorted(context.open_questions, key=lambda x: str(x.id))),
            "findings": tuple(sorted(context.findings, key=lambda x: str(x.id))),
            "facts": tuple(sorted(context.facts, key=lambda x: str(x.id))),
            "hypotheses": tuple(sorted(context.hypotheses, key=lambda x: str(x.id))),
            "evidence": self._relevant_evidence(context),
            "affordances": tuple(sorted(context.affordances, key=lambda x: str(x.id))),
            "provenance": self._provenance_records(context),
        }
        serializers = {
            "unknowns": self._knowledge,
            "open_questions": self._question,
            "findings": self._finding,
            "facts": self._knowledge,
            "hypotheses": self._knowledge,
            "evidence": self._evidence,
            "affordances": lambda x: x.as_dict(),
            "provenance": lambda x: x,
        }
        return {
            "objective": objective,
            "state": context.state.value,
            **{
                name: [serializers[name](value) for value in values]
                for name, values in records.items()
            },
        }

    @staticmethod
    def estimate_tokens(value: object) -> int:
        """Estimate tokens using the deterministic MVP estimator."""
        data = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode()
        return (len(data) + 3) // 4

    @staticmethod
    def _fits(core, selected, omitted, budget) -> bool:
        payload = dict(core)
        payload.update(selected)
        payload["budget"] = {
            "max_tokens": budget.max_tokens,
            "estimated_tokens": 0,
            "truncated": any(omitted.values()),
            "omitted_counts": {key: value for key, value in omitted.items() if value},
            "estimator_version": budget.estimator_version,
        }
        return ContextSnapshotProjector.estimate_tokens(payload) <= budget.max_tokens

    @staticmethod
    def _estimate(value: object) -> int:
        return ContextSnapshotProjector.estimate_tokens(value)

    @staticmethod
    def _objective(investigation: Investigation) -> dict[str, object]:
        intent = investigation.intent
        return {
            "provider": intent.provider,
            "work_item_id": intent.work_item_id,
            "title": intent.title,
            "description": intent.description,
            "acceptance_criteria": [
                {"id": item.id, "text": item.text}
                for item in sorted(intent.acceptance_criteria, key=lambda x: x.id)
            ],
        }

    @staticmethod
    def _knowledge(item: KnowledgeItem) -> dict[str, object]:
        return {
            "id": str(item.id), "category": item.category.value, "statement": item.statement,
            "evidence_ids": [str(x) for x in sorted(item.evidence_ids, key=str)],
            "finding_ids": [str(x) for x in sorted(item.finding_ids, key=str)],
        }

    @staticmethod
    def _question(item: InvestigationQuestion) -> dict[str, object]:
        return {
            "id": str(item.id), "text": item.text, "status": item.status.value,
            "evidence_ids": [str(x) for x in sorted(item.evidence_ids, key=str)],
            "finding_ids": [str(x) for x in sorted(item.finding_ids, key=str)],
            "knowledge_ids": [str(x) for x in sorted(item.knowledge_ids, key=str)],
        }

    @staticmethod
    def _finding(item: Finding) -> dict[str, object]:
        return {
            "id": str(item.id), "statement": item.statement, "explanation": item.explanation,
            "status": item.status.value,
            "evidence_ids": [str(x) for x in sorted(item.evidence_ids, key=str)],
            "observation_ids": [str(x) for x in sorted(item.observation_ids, key=str)],
        }

    @staticmethod
    def _evidence(item: Evidence) -> dict[str, object]:
        return {"id": str(item.id), "content": item.content, "provenance": ContextSnapshotProjector._provenance(item.provenance)}

    @staticmethod
    def _provenance(value: Provenance) -> dict[str, object]:
        return {
            "source_type": value.source_type, "source_id": value.source_id,
            "repository_id": value.repository_id, "repository_state": value.repository_state,
            "location": value.location,
        }

    @staticmethod
    def _provenance_records(context: SnapshotContext) -> tuple[dict[str, object], ...]:
        values = {
            (x.provenance.source_type, x.provenance.source_id, x.provenance.repository_state)
            for x in context.evidence
        }
        return tuple(
            ContextSnapshotProjector._provenance(
                next(
                    e.provenance
                    for e in context.evidence
                    if (
                        e.provenance.source_type,
                        e.provenance.source_id,
                        e.provenance.repository_state,
                    ) == key
                )
            )
            for key in sorted(values, key=str)
        )

    @staticmethod
    def _relevant_evidence(context: SnapshotContext) -> tuple[Evidence, ...]:
        ids: set[UUID] = set()
        for item in (*context.facts, *context.hypotheses, *context.unknowns):
            ids.update(item.evidence_ids)
        for item in context.open_questions:
            ids.update(item.evidence_ids)
        for item in context.findings:
            ids.update(item.evidence_ids)
        by_id = {item.id: item for item in context.evidence}
        return tuple(by_id[item_id] for item_id in sorted(ids, key=str) if item_id in by_id)

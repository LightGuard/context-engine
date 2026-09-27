"""Deterministic MVP affordance generation rules."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from context_engine.domain import Affordance, AffordanceCost, AffordanceKind, AffordancePrerequisite, AffordanceRisk, ExpectedInformation
from context_engine.domain.knowledge import ActionStatus, InvestigationAction


class RepositoryStatePort(Protocol):
    def inspect(self): ...


class AffordanceStore(Protocol):
    def save(self, affordance: Affordance) -> None: ...


class ExistingObservationPort(Protocol):
    def find_observation_by_repository_state(
        self,
        repository_id: str,
        repository_state: str,
        *,
        configuration_fingerprint: str,
    ) -> UUID | None: ...


class InvestigationActionPort(Protocol):
    def actions(
        self,
        investigation_id: UUID,
        *,
        completed_only: bool = False,
        limit: int = 20,
    ) -> tuple[InvestigationAction, ...]: ...


class DeterministicAffordanceGenerator:
    """Generate only grounded, executable MVP affordance candidates."""

    def __init__(
        self,
        repository: RepositoryStatePort,
        observations: ExistingObservationPort,
        actions: InvestigationActionPort,
        affordances: AffordanceStore | None = None,
    ) -> None:
        self.repository = repository
        self.observations = observations
        self.actions = actions
        self.affordances = affordances

    def generate(self, investigation_id: UUID) -> tuple[Affordance, ...]:
        inspection = self.repository.inspect()

        existing_observation = self.observations.find_observation_by_repository_state(
            inspection.repository_id,
            inspection.repository_state,
            configuration_fingerprint=inspection.configuration_fingerprint,
        )

        matching_action = self._matching_action(
            investigation_id,
            inspection.repository_id,
            inspection.repository_state,
            inspection.configuration_fingerprint,
        )
        if existing_observation is not None and matching_action != "partial":
            return ()
        if matching_action == "completed":
            return ()

        affordance = Affordance(
            investigation_id=investigation_id,
            kind=AffordanceKind.INSPECT_REPOSITORY,
            reason=(
                "The current repository state has no completed repository "
                "investigation result for this investigation."
            ),
            prerequisites=(
                AffordancePrerequisite(
                    reference_type="repository",
                    reference_id=inspection.repository_id,
                    satisfied=True,
                ),
            ),
            expected_information=(
                ExpectedInformation(
                    information_type="repository-observation",
                    description="Current repository structure and repository-state evidence.",
                ),
            ),
            cost=AffordanceCost.LOW,
            risk=AffordanceRisk.LOW,
            parameters={
                "repository_id": inspection.repository_id,
                "repository_state": inspection.repository_state,
                "configuration_fingerprint": inspection.configuration_fingerprint,
            },
        )

        self._validate(affordance)

        if self.affordances is not None:
            self.affordances.save(affordance)

        return (affordance,)

    def _matching_action(
        self,
        investigation_id: UUID,
        repository_id: str,
        repository_state: str,
        configuration_fingerprint: str,
    ) -> str | None:
        for action in self.actions.actions(
            investigation_id,
            completed_only=True,
            limit=100,
        ):
            if action.action_type != "repository_observation":
                continue
            provenance = action.provenance
            if (
                provenance.repository_id == repository_id
                and provenance.repository_state == repository_state
                and provenance.content_hash == configuration_fingerprint
                and action.status is ActionStatus.COMPLETED
            ):
                if action.outcome == "partial":
                    return "partial"
                if action.outcome in {"completed", "reused"}:
                    return "completed"
        return None

    @staticmethod
    def _validate(affordance: Affordance) -> None:
        if not affordance.prerequisites or not all(
            prerequisite.satisfied for prerequisite in affordance.prerequisites
        ):
            raise ValueError("generated affordance contains an unsatisfied prerequisite")
        if affordance.kind is not AffordanceKind.INSPECT_REPOSITORY:
            raise ValueError("unsupported MVP affordance kind")

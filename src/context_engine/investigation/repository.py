"""Application boundary for repository-backed investigation actions."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Protocol
from uuid import UUID

from context_engine.domain import InvestigationState, Provenance
from context_engine.domain.knowledge import ActionStatus, InvestigationAction


class RepositoryActionOutcome(StrEnum):
    COMPLETED = "completed"
    REUSED = "reused"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RepositoryInvestigationResult:
    action_id: UUID
    investigation_id: UUID
    outcome: RepositoryActionOutcome
    performed: bool
    reused: bool
    repository_id: str
    repository_state: str
    observation_id: UUID | None
    observed_items: int
    reused_items: int
    failure_count: int
    partial: bool
    diagnostics: tuple[str, ...] = ()
    failure_evidence_ids: tuple[UUID, ...] = ()


class RepositoryObservationInspection(Protocol):
    repository_id: str
    repository_state: str
    configuration_fingerprint: str
    entries: tuple[object, ...]
    failures: tuple[tuple[str, str], ...]


class RepositoryObservationResult(Protocol):
    observation_id: UUID
    repository_id: str
    repository_state: str
    entity_ids: tuple[UUID, ...]
    relationship_ids: tuple[UUID, ...]
    failure_evidence_ids: tuple[UUID, ...]


class RepositoryObservationPort(Protocol):
    repository_root: Path

    def configuration_fingerprint(self) -> str: ...

    def inspect(self) -> RepositoryObservationInspection: ...

    def observe(
        self,
        *,
        inspection: RepositoryObservationInspection,
    ) -> RepositoryObservationResult: ...


class ObservationReusePort(Protocol):
    def find_observation_by_repository_state(
        self,
        repository_id: str,
        repository_state: str,
        *,
        configuration_fingerprint: str,
    ) -> UUID | None: ...

    def associate_observation(self, observation_id: UUID, investigation_id: UUID) -> None: ...


class ActionRecordPort(Protocol):
    def save_action(self, action: InvestigationAction) -> None: ...


class LifecycleReader(Protocol):
    def current_state(self, investigation_id: UUID) -> InvestigationState | None: ...


class RepositoryInvestigationAction:
    """Coordinate one repository observation without owning lifecycle policy."""

    _locks: dict[tuple[str, str], threading.Lock] = {}
    _locks_guard = threading.Lock()

    def __init__(
        self,
        observer: RepositoryObservationPort,
        provenance: ObservationReusePort,
        knowledge: ActionRecordPort,
        lifecycle: LifecycleReader,
    ) -> None:
        self.observer = observer
        self.provenance = provenance
        self.knowledge = knowledge
        self.lifecycle = lifecycle

    def execute(self, investigation_id: UUID) -> RepositoryInvestigationResult:
        state = self.lifecycle.current_state(investigation_id)
        if state is None:
            raise ValueError(f"investigation {investigation_id} has no lifecycle state")
        if state is InvestigationState.COMPLETE:
            raise ValueError(f"investigation {investigation_id} is complete")

        repository_id = str(self.observer.repository_root)
        configuration_fingerprint = self.observer.configuration_fingerprint()
        lock = self._repository_lock(repository_id, configuration_fingerprint)

        with lock:
            inspection = self.observer.inspect()
            existing = self.provenance.find_observation_by_repository_state(
                inspection.repository_id,
                inspection.repository_state,
                configuration_fingerprint=inspection.configuration_fingerprint,
            )
            started_at = datetime.now(timezone.utc)

            if existing is not None:
                self.provenance.associate_observation(existing, investigation_id)
                action = InvestigationAction(
                    investigation_id=investigation_id,
                    action_type="repository_observation",
                    started_at=started_at,
                    completed_at=datetime.now(timezone.utc),
                    status=ActionStatus.COMPLETED,
                    outcome=RepositoryActionOutcome.REUSED.value,
                    provenance=self._action_provenance(
                        existing,
                        inspection.repository_id,
                        inspection.repository_state,
                        inspection.configuration_fingerprint,
                    ),
                )
                self.knowledge.save_action(action)
                return RepositoryInvestigationResult(
                    action_id=action.id,
                    investigation_id=investigation_id,
                    outcome=RepositoryActionOutcome.REUSED,
                    performed=False,
                    reused=True,
                    repository_id=inspection.repository_id,
                    repository_state=inspection.repository_state,
                    observation_id=existing,
                    observed_items=0,
                    reused_items=1,
                    failure_count=0,
                    partial=False,
                )

            try:
                result = self.observer.observe(inspection=inspection)
            except RuntimeError as exc:
                action = InvestigationAction(
                    investigation_id=investigation_id,
                    action_type="repository_observation",
                    started_at=started_at,
                    completed_at=datetime.now(timezone.utc),
                    status=ActionStatus.FAILED,
                    outcome=RepositoryActionOutcome.FAILED.value,
                    provenance=self._action_provenance(
                        None,
                        repository_id,
                        "unavailable",
                        configuration_fingerprint,
                    ),
                )
                self.knowledge.save_action(action)
                return RepositoryInvestigationResult(
                    action_id=action.id,
                    investigation_id=investigation_id,
                    outcome=RepositoryActionOutcome.FAILED,
                    performed=False,
                    reused=False,
                    repository_id=repository_id,
                    repository_state="unavailable",
                    observation_id=None,
                    observed_items=0,
                    reused_items=0,
                    failure_count=1,
                    partial=False,
                    diagnostics=(str(exc),),
                )

            self.provenance.associate_observation(result.observation_id, investigation_id)
            outcome = (
                RepositoryActionOutcome.PARTIAL
                if result.failure_evidence_ids
                else RepositoryActionOutcome.COMPLETED
            )
            action = InvestigationAction(
                investigation_id=investigation_id,
                action_type="repository_observation",
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
                status=ActionStatus.COMPLETED,
                outcome=outcome.value,
                provenance=self._action_provenance(
                    result.observation_id,
                    result.repository_id,
                    result.repository_state,
                    inspection.configuration_fingerprint,
                ),
                evidence_ids=result.failure_evidence_ids,
            )
            self.knowledge.save_action(action)
            return RepositoryInvestigationResult(
                action_id=action.id,
                investigation_id=investigation_id,
                outcome=outcome,
                performed=True,
                reused=False,
                repository_id=result.repository_id,
                repository_state=result.repository_state,
                observation_id=result.observation_id,
                observed_items=len(result.entity_ids),
                reused_items=0,
                failure_count=len(result.failure_evidence_ids),
                partial=bool(result.failure_evidence_ids),
                diagnostics=(
                    (f"{len(result.failure_evidence_ids)} repository unit(s) could not be observed",)
                    if result.failure_evidence_ids
                    else ()
                ),
                failure_evidence_ids=result.failure_evidence_ids,
            )

    def _action_provenance(
        self,
        observation_id: UUID | None,
        repository_id: str,
        repository_state: str,
        configuration_fingerprint: str,
    ) -> Provenance:
        return Provenance(
            source_type="repository_observation",
            source_id=str(observation_id or repository_id),
            repository_id=repository_id,
            repository_state=repository_state,
            content_hash=configuration_fingerprint,
        )

    @classmethod
    def _repository_lock(
        cls,
        repository_id: str,
        configuration_fingerprint: str,
    ) -> threading.Lock:
        key = (repository_id, configuration_fingerprint)
        with cls._locks_guard:
            return cls._locks.setdefault(key, threading.Lock())

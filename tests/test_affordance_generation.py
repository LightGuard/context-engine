from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from context_engine.affordances import DeterministicAffordanceGenerator
from context_engine.domain import AffordanceKind, Provenance
from context_engine.domain.knowledge import ActionStatus, InvestigationAction


@dataclass(frozen=True)
class Inspection:
    repository_id: str = "/repo"
    repository_state: str = "state-1"
    configuration_fingerprint: str = "config-1"


class Repository:
    def __init__(self, inspection: Inspection) -> None:
        self.inspection = inspection

    def inspect(self) -> Inspection:
        return self.inspection


class Observations:
    def __init__(self, observation_id: UUID | None = None) -> None:
        self.observation_id = observation_id

    def find_observation_by_repository_state(
        self,
        repository_id: str,
        repository_state: str,
        *,
        configuration_fingerprint: str,
    ) -> UUID | None:
        return self.observation_id


class Actions:
    def __init__(self, values: tuple[InvestigationAction, ...] = ()) -> None:
        self.values = values

    def actions(self, investigation_id: UUID, *, completed_only: bool = False, limit: int = 20):
        return self.values


class AffordanceStore:
    def __init__(self) -> None:
        self.saved = []

    def save(self, affordance) -> None:
        self.saved.append(affordance)


def action(
    investigation_id: UUID,
    *,
    state: str = "state-1",
    config: str = "config-1",
    outcome: str = "completed",
    status: ActionStatus = ActionStatus.COMPLETED,
) -> InvestigationAction:
    return InvestigationAction(
        investigation_id=investigation_id,
        action_type="repository_observation",
        started_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        completed_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        status=status,
        outcome=outcome,
        provenance=Provenance(
            source_type="repository_observation",
            source_id=str(uuid4()),
            repository_id="/repo",
            repository_state=state,
            content_hash=config,
        ),
    )


def generator(
    investigation_id: UUID,
    *,
    observation_id: UUID | None = None,
    actions: tuple[InvestigationAction, ...] = (),
    state: str = "state-1",
) -> tuple[DeterministicAffordanceGenerator, AffordanceStore]:
    store = AffordanceStore()
    return (
        DeterministicAffordanceGenerator(
            Repository(Inspection(repository_state=state)),
            Observations(observation_id),
            Actions(actions),
            store,
        ),
        store,
    )


def test_generates_inspect_repository_when_current_state_is_unobserved() -> None:
    investigation_id = uuid4()
    generator_instance, store = generator(investigation_id)

    first = generator_instance.generate(investigation_id)
    second = generator_instance.generate(investigation_id)

    assert len(first) == 1
    assert first[0].kind is AffordanceKind.INSPECT_REPOSITORY
    assert first[0].parameters["repository_state"] == "state-1"
    assert first[0].prerequisites[0].satisfied is True
    assert first[0].expected_information[0].information_type == "repository-observation"
    assert first[0].id == second[0].id
    assert first[0].as_dict() == second[0].as_dict()
    assert len(store.saved) == 2


def test_stale_repository_state_generates_a_new_candidate() -> None:
    investigation_id = uuid4()
    generator_instance, _ = generator(
        investigation_id,
        observation_id=None,
        state="state-2",
    )

    candidates = generator_instance.generate(investigation_id)

    assert len(candidates) == 1
    assert candidates[0].parameters["repository_state"] == "state-2"


def test_completed_equivalent_action_suppresses_candidate() -> None:
    investigation_id = uuid4()
    completed = action(investigation_id)
    generator_instance, store = generator(
        investigation_id,
        actions=(completed,),
    )

    candidates = generator_instance.generate(investigation_id)

    assert candidates == ()
    assert store.saved == []


def test_durable_observation_suppresses_candidate() -> None:
    investigation_id = uuid4()
    generator_instance, store = generator(
        investigation_id,
        observation_id=uuid4(),
    )

    assert generator_instance.generate(investigation_id) == ()
    assert store.saved == []


def test_partial_action_does_not_suppress_candidate() -> None:
    investigation_id = uuid4()
    partial = action(investigation_id, outcome="partial")
    generator_instance, store = generator(
        investigation_id,
        observation_id=uuid4(),
        actions=(partial,),
    )

    candidates = generator_instance.generate(investigation_id)

    assert len(candidates) == 1
    assert len(store.saved) == 1


def test_failed_action_does_not_suppress_candidate() -> None:
    investigation_id = uuid4()
    failed = action(
        investigation_id,
        outcome="failed",
        status=ActionStatus.FAILED,
    )
    generator_instance, _ = generator(
        investigation_id,
        actions=(failed,),
    )

    assert len(generator_instance.generate(investigation_id)) == 1


def test_only_supported_mvp_kind_is_generated() -> None:
    investigation_id = uuid4()
    generator_instance, _ = generator(investigation_id)

    candidates = generator_instance.generate(investigation_id)

    assert {candidate.kind for candidate in candidates} == {
        AffordanceKind.INSPECT_REPOSITORY
    }
    assert all(candidate.action != "inspect-history" for candidate in candidates)


def test_generation_does_not_mutate_investigation_knowledge() -> None:
    investigation_id = uuid4()
    generator_instance, _ = generator(investigation_id)

    generator_instance.generate(investigation_id)

    # The generator has no knowledge-state port and therefore cannot create,
    # resolve, or rewrite facts, hypotheses, unknowns, or questions.
    assert generator_instance.actions.values == ()

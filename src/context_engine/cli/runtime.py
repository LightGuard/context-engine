"""CLI dependency composition for Context Engine."""

from __future__ import annotations

from dataclasses import dataclass

from context_engine.affordances import (
    AffordanceRankingContext,
    DeterministicAffordanceGenerator,
    DeterministicAffordanceRanker,
)
from context_engine.config import Settings
from context_engine.context import ContextSnapshotProjector
from context_engine.domain import UUID  # type: ignore[attr-defined]
from context_engine.investigation import RepositoryInvestigationAction
from context_engine.observation import GitObserver, RepositoryObserver
from context_engine.persistence.sqlite import (
    SQLiteAffordanceRepository,
    SQLiteDatabase,
    SQLiteGraphRepository,
    SQLiteInvestigationKnowledgeRepository,
    SQLiteInvestigationLifecycleRepository,
    SQLiteInvestigationRepository,
    SQLiteProvenanceRepository,
)


class SQLiteRankingContext:
    """Build the narrow persisted context required by affordance ranking."""

    def __init__(
        self,
        investigations: SQLiteInvestigationRepository,
        knowledge: SQLiteInvestigationKnowledgeRepository,
    ) -> None:
        self.investigations = investigations
        self.knowledge = knowledge

    def context(self, investigation_id):
        investigation = self.investigations.get(investigation_id)
        if investigation is None:
            raise ValueError(f"investigation {investigation_id} was not found")
        return AffordanceRankingContext(
            investigation_id=investigation_id,
            intent=investigation.intent,
            unknowns=self.knowledge.unknowns(investigation_id),
            open_questions=self.knowledge.open_questions(investigation_id),
            findings=self.knowledge.findings(investigation_id),
        )


@dataclass(frozen=True, slots=True)
class CliRuntime:
    settings: Settings
    database: SQLiteDatabase
    graph: SQLiteGraphRepository
    provenance: SQLiteProvenanceRepository
    investigations: SQLiteInvestigationRepository
    lifecycle: SQLiteInvestigationLifecycleRepository
    knowledge: SQLiteInvestigationKnowledgeRepository
    affordances: SQLiteAffordanceRepository
    repository_observer: RepositoryObserver
    git_observer: GitObserver
    repository_action: RepositoryInvestigationAction
    affordance_generator: DeterministicAffordanceGenerator
    affordance_ranker: DeterministicAffordanceRanker
    snapshot_projector: ContextSnapshotProjector
    ranking_context: SQLiteRankingContext


def build_runtime(settings: Settings) -> CliRuntime:
    database = SQLiteDatabase(settings.database)
    database.initialize()

    graph = SQLiteGraphRepository(database)
    provenance = SQLiteProvenanceRepository(database)
    investigations = SQLiteInvestigationRepository(database)
    lifecycle = SQLiteInvestigationLifecycleRepository(database)
    knowledge = SQLiteInvestigationKnowledgeRepository(database)
    affordances = SQLiteAffordanceRepository(database)

    repository_observer = RepositoryObserver(
        settings.repository,
        graph,
        graph,
        provenance,
        provenance,
    )
    git_observer = GitObserver(
        settings.repository,
        graph,
        graph,
        provenance,
    )
    repository_action = RepositoryInvestigationAction(
        repository_observer,
        provenance,
        knowledge,
        lifecycle,
    )
    affordance_generator = DeterministicAffordanceGenerator(
        repository_observer,
        provenance,
        knowledge,
        affordances,
    )
    ranking_context = SQLiteRankingContext(investigations, knowledge)

    return CliRuntime(
        settings=settings,
        database=database,
        graph=graph,
        provenance=provenance,
        investigations=investigations,
        lifecycle=lifecycle,
        knowledge=knowledge,
        affordances=affordances,
        repository_observer=repository_observer,
        git_observer=git_observer,
        repository_action=repository_action,
        affordance_generator=affordance_generator,
        affordance_ranker=DeterministicAffordanceRanker(ranking_context),
        snapshot_projector=ContextSnapshotProjector(),
        ranking_context=ranking_context,
    )

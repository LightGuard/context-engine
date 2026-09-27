from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from context_engine.cli.runtime import build_runtime
from context_engine.config import resolve_settings
from context_engine.domain import (
    Evidence,
    Finding,
    Investigation,
    WorkItemIntent,
    KnowledgeCategory,
    KnowledgeItem,
    Provenance,
)
from context_engine.domain.affordance import AffordanceKind
from context_engine.context import ContextBudget
from context_engine.persistence.sqlite import SQLiteDatabase


FIXTURE = Path(__file__).parent / "fixtures" / "walking-skeleton" / "work-item-intent.json"


def _git_repository(tmp_path: Path) -> Path:
    repository = tmp_path / "fixture-repository"
    repository.mkdir()
    (repository / "README.md").write_text(
        "walking skeleton fixture repository\n",
        encoding="utf-8",
    )
    (repository / "scenario.txt").write_text(
        "The repository fixture is intentionally deterministic.\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=Context Engine Tests",
            "-c",
            "user.email=tests@example.invalid",
            "commit",
            "-q",
            "-m",
            "walking skeleton fixture",
        ],
        check=True,
    )
    return repository


def _settings(repository: Path, database: Path):
    return resolve_settings(repository=str(repository), database=str(database))


def _cli(
    repository: Path,
    database: Path,
    *arguments: str,
) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        "-c",
        "from context_engine.cli.main import main; raise SystemExit(main())",
        "--repository",
        str(repository),
        "--database",
        str(database),
        *arguments,
    ]
    return subprocess.run(command, check=False, capture_output=True, text=True)


def _json_output(result: subprocess.CompletedProcess[str]) -> dict[str, object]:
    return json.loads(result.stdout)


def _record_grounded_finding(repository: Path, database: Path, investigation_id):
    runtime = build_runtime(_settings(repository, database))
    inspection = runtime.repository_observer.inspect()
    readme = next(
        entry for entry in inspection.entries
        if entry.relative_path == "README.md"
    )
    evidence = Evidence(
        content=(
            f"Repository observation reports README.md as a {readme.kind} "
            f"at {readme.relative_path}."
        ),
        provenance=Provenance(
            source_type="repository_observer",
            source_id="walking-skeleton-readme",
            repository_id=inspection.repository_id,
            repository_state=inspection.repository_state,
            location=readme.relative_path,
        ),
    )
    runtime.provenance.save_evidence(evidence)

    finding = Finding(
        statement="The fixture repository contains the observed README.md entry.",
        explanation="The statement is derived directly from the repository observation.",
        investigation_id=investigation_id,
        evidence_ids=(evidence.id,),
    )
    runtime.knowledge.save_finding(finding, investigation_id=investigation_id)

    fact = KnowledgeItem(
        investigation_id=investigation_id,
        category=KnowledgeCategory.FACT,
        statement="README.md was observed in the fixture repository.",
        evidence_ids=(evidence.id,),
    )
    runtime.knowledge.save_knowledge(fact)
    return finding, evidence, fact


def test_walking_skeleton_reconstructs_bounded_context_after_restart(tmp_path: Path) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context-engine.db"

    runtime = build_runtime(_settings(repository, database))
    repository_observation = runtime.repository_observer.observe()
    git_observation = runtime.git_observer.observe()
    (repository / "walking-skeleton-marker.txt").write_text(
        "created after the initial observation to make that observation stale\n",
        encoding="utf-8",
    )

    intent = WorkItemIntent.from_json(FIXTURE.read_text(encoding="utf-8"))
    investigation = Investigation(intent)
    runtime.investigations.create(
        investigation,
        Provenance(
            source_type="work_item",
            source_id=f"{intent.provider}:{intent.work_item_id}",
            repository_id=git_observation.repository_id,
            repository_state=git_observation.repository_state,
        ),
    )

    generated = runtime.affordance_generator.generate(investigation.id)
    assert len(generated) == 1
    assert generated[0].kind is AffordanceKind.INSPECT_REPOSITORY

    ranked = runtime.affordance_ranker.rank(
        investigation.id,
        generated,
        limit=1,
    )
    assert len(ranked) == 1
    assert ranked[0].affordance.id == generated[0].id

    action = runtime.repository_action.execute(investigation.id)
    assert action.performed is True
    assert action.outcome.value == "completed"
    assert action.observation_id is not None
    assert action.repository_id == repository_observation.repository_id

    regenerated = runtime.affordance_generator.generate(investigation.id)
    assert regenerated == ()

    finding, evidence, fact = _record_grounded_finding(
        repository,
        database,
        investigation.id,
    )

    retrieved_finding = runtime.knowledge.findings(investigation.id)
    assert [item.id for item in retrieved_finding] == [finding.id]
    assert retrieved_finding[0].evidence_ids == (evidence.id,)

    runtime = None
    restarted = _cli(
        repository,
        database,
        "context",
        str(investigation.id),
        "--json",
    )
    assert restarted.returncode == 0, restarted.stderr
    snapshot = _json_output(restarted)["data"]

    assert snapshot["objective"]["work_item_id"] == "walking-skeleton-1"
    assert snapshot["state"] == "created"
    assert any(item["id"] == str(finding.id) for item in snapshot["findings"])
    assert any(item["id"] == str(fact.id) for item in snapshot["facts"])
    assert any(item["id"] == str(evidence.id) for item in snapshot["evidence"])
    assert snapshot["provenance"]
    assert snapshot["budget"]["max_tokens"] == 1200
    assert snapshot["budget"]["estimated_tokens"] > 0
    assert snapshot["budget"]["estimated_tokens"] <= snapshot["budget"]["max_tokens"]

    persisted = SQLiteDatabase(database)
    persisted.initialize()
    assert persisted.schema_version() > 0

    findings = _cli(
        repository,
        database,
        "findings",
        str(investigation.id),
        "--json",
    )
    assert findings.returncode == 0
    finding_payload = _json_output(findings)["data"]["findings"]
    assert finding_payload[0]["id"] == str(finding.id)
    assert finding_payload[0]["evidence_ids"] == [str(evidence.id)]


def test_walking_skeleton_measurement_shows_bounded_projection(tmp_path: Path) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context-engine.db"
    runtime = build_runtime(_settings(repository, database))

    repository_observation = runtime.repository_observer.observe()
    git_observation = runtime.git_observer.observe()
    (repository / "walking-skeleton-marker.txt").write_text(
        "created after the initial observation to make that observation stale\n",
        encoding="utf-8",
    )
    intent = WorkItemIntent.from_json(FIXTURE.read_text(encoding="utf-8"))
    investigation = Investigation(intent)
    runtime.investigations.create(
        investigation,
        Provenance(
            source_type="work_item",
            source_id=f"{intent.provider}:{intent.work_item_id}",
            repository_id=git_observation.repository_id,
            repository_state=git_observation.repository_state,
        ),
    )
    action = runtime.repository_action.execute(investigation.id)
    assert action.observation_id is not None
    finding, evidence, _ = _record_grounded_finding(
        repository,
        database,
        investigation.id,
    )

    snapshot = runtime.snapshot_projector.project(
        runtime_snapshot_context(
            runtime,
            investigation.id,
        ),
        budget=ContextBudget(),
    )

    raw_files = {
        str(path.relative_to(repository)): path.read_text(encoding="utf-8")
        for path in repository.rglob("*")
        if path.is_file() and ".git" not in path.parts
    }
    raw_state = {
        "repository_observation": {
            "id": str(repository_observation.observation_id),
            "repository_state": repository_observation.repository_state,
            "entity_count": len(repository_observation.entity_ids),
        },
        "git_observation": {
            "id": str(git_observation.observation_id),
            "repository_state": git_observation.repository_state,
            "commit_sha": git_observation.commit_sha,
        },
        "files": raw_files,
        "finding": str(finding.id),
        "evidence": str(evidence.id),
    }
    raw_size = len(json.dumps(raw_state, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    bounded_size = len(snapshot.to_json().encode("utf-8"))

    assert bounded_size > 0
    assert raw_size > bounded_size
    assert snapshot.budget["estimated_tokens"] <= snapshot.budget["max_tokens"]


def runtime_snapshot_context(runtime, investigation_id):
    investigation = runtime.investigations.get(investigation_id)
    assert investigation is not None
    state = runtime.lifecycle.current_state(investigation_id)
    assert state is not None
    from context_engine.context import SnapshotContext

    return SnapshotContext(
        investigation=investigation,
        state=state,
        facts=runtime.knowledge.facts(investigation_id),
        hypotheses=runtime.knowledge.hypotheses(investigation_id),
        unknowns=runtime.knowledge.unknowns(investigation_id),
        open_questions=runtime.knowledge.open_questions(investigation_id),
        findings=runtime.knowledge.findings(investigation_id),
        evidence=runtime.knowledge.supporting_evidence(investigation_id),
        affordances=runtime.affordances.list(investigation_id),
    )

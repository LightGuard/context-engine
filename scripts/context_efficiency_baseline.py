#!/usr/bin/env python3
"""Collect the MVP context-efficiency baseline without external services."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from context_engine.cli.runtime import build_runtime
from context_engine.config import resolve_settings
from context_engine.context import ContextBudget, SnapshotContext
from context_engine.domain import (
    Evidence,
    Finding,
    Investigation,
    KnowledgeCategory,
    KnowledgeItem,
    Provenance,
    WorkItemIntent,
)
from context_engine.measurement import (
    BaselineMeasurement,
    OperationMeasurement,
    ScenarioMeasurement,
    canonical_json,
    measure_serialized,
)


FIXTURE_FILES = {
    "README.md": "# Context Engine baseline fixture\n\nDeterministic fixture repository.\n",
    "src/order.py": "def process_order(order):\n    return order.total\n",
    "src/payment.py": "def process_payment(payment):\n    return payment.amount\n",
    "src/customer.py": "def load_customer(customer_id):\n    return customer_id\n",
    "tests/test_payment.py": "def test_payment():\n    assert True\n",
}

FIXTURE_INTENT = WorkItemIntent(
    provider="local",
    work_item_id="context-efficiency-baseline",
    title="Measure bounded context",
    description="Establish a deterministic context-efficiency baseline.",
)


def _engine_version() -> str:
    try:
        return importlib.metadata.version("context-engine")
    except importlib.metadata.PackageNotFoundError:
        return "0.1.0"


def _source_revision() -> str:
    configured = os.environ.get("GITHUB_SHA")
    if configured:
        return configured
    try:
        root = Path(__file__).resolve().parents[1]
        return subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _run_git(repository: Path, *arguments: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(
        ["git", *arguments],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )


def create_fixture_repository(root: Path) -> None:
    """Create the same small Git repository for every baseline run."""
    root.mkdir(parents=True, exist_ok=True)
    for relative_path, content in FIXTURE_FILES.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    _run_git(root, "init", "-q", "-b", "main")
    _run_git(root, "config", "user.name", "Context Engine Fixture")
    _run_git(root, "config", "user.email", "fixture@example.invalid")
    _run_git(root, "add", ".")
    env = os.environ.copy()
    env["GIT_AUTHOR_DATE"] = "2000-01-01T00:00:00Z"
    env["GIT_COMMITTER_DATE"] = "2000-01-01T00:00:00Z"
    _run_git(root, "commit", "-q", "-m", "Create deterministic baseline fixture", env=env)


def _runtime(repository: Path, database: Path):
    return build_runtime(
        resolve_settings(repository=str(repository), database=str(database))
    )


def _investigation(runtime, suffix: str) -> Investigation:
    investigation = Investigation(
        intent=replace_intent(FIXTURE_INTENT, suffix),
        id=uuid5(NAMESPACE_URL, f"context-engine:baseline-investigation:{suffix}"),
    )
    runtime.investigations.create(
        investigation,
        Provenance(
            source_type="baseline",
            source_id=f"context-efficiency:{suffix}",
            repository_id=str(runtime.settings.repository),
            repository_state="baseline",
        ),
    )
    return investigation


def replace_intent(intent: WorkItemIntent, suffix: str) -> WorkItemIntent:
    return WorkItemIntent(
        provider=intent.provider,
        work_item_id=f"{intent.work_item_id}-{suffix}",
        title=intent.title,
        description=intent.description,
        acceptance_criteria=intent.acceptance_criteria,
        metadata=intent.metadata,
    )


def _finding_payload(findings: tuple[Finding, ...]) -> list[dict[str, object]]:
    return [
        {
            "id": str(item.id),
            "statement": item.statement,
            "explanation": item.explanation,
            "status": item.status.value,
            "evidence_ids": [str(value) for value in sorted(item.evidence_ids, key=str)],
            "observation_ids": [str(value) for value in sorted(item.observation_ids, key=str)],
        }
        for item in findings
    ]


def _knowledge_payload(items: tuple[KnowledgeItem, ...]) -> list[dict[str, object]]:
    return [
        {
            "id": str(item.id),
            "category": item.category.value,
            "statement": item.statement,
            "evidence_ids": [str(value) for value in sorted(item.evidence_ids, key=str)],
            "finding_ids": [str(value) for value in sorted(item.finding_ids, key=str)],
        }
        for item in items
    ]


def _timed(name: str, operation, *, metrics=None):
    started = time.perf_counter()
    result = operation()
    elapsed_ms = (time.perf_counter() - started) * 1000
    return result, OperationMeasurement(name, elapsed_ms, metrics or {})


def scenario_initial_observation(repository: Path, database: Path) -> ScenarioMeasurement:
    runtime = _runtime(repository, database)
    repository_result, repository_op = _timed(
        "repository_observation",
        runtime.repository_observer.observe,
    )
    git_result, git_op = _timed("git_observation", runtime.git_observer.observe)

    return ScenarioMeasurement(
        scenario="initial-observation",
        description="Initial repository and Git observation against the deterministic fixture.",
        metrics={
            "requested_observer_executions": 2,
            "actual_observer_executions": 2,
            "reused_observations": 0,
            "repository_items_observed": len(repository_result.entity_ids),
            "repository_failures": len(repository_result.failure_evidence_ids),
            "git_changed_files": len(git_result.changed_files),
        },
        operations=(repository_op, git_op),
    )


def scenario_repeated_work(repository: Path, database: Path) -> ScenarioMeasurement:
    runtime = _runtime(repository, database)
    first = _investigation(runtime, "reuse-a")
    second = _investigation(runtime, "reuse-b")

    first_result, first_op = _timed(
        "repository_action_first",
        lambda: runtime.repository_action.execute(first.id),
    )
    second_result, second_op = _timed(
        "repository_action_second",
        lambda: runtime.repository_action.execute(second.id),
    )

    first_git, first_git_op = _timed("git_observation_first", runtime.git_observer.observe)
    second_git, second_git_op = _timed("git_observation_second", runtime.git_observer.observe)

    return ScenarioMeasurement(
        scenario="repeated-work-reuse",
        description="Repeated repository and Git requests reuse equivalent durable observations.",
        metrics={
            "requested_action_executions": 2,
            "performed_action_executions": int(first_result.performed) + int(second_result.performed),
            "reused_action_results": int(first_result.reused) + int(second_result.reused),
            "requested_git_observations": 2,
            "performed_git_observations": int(not first_git.reused_existing_observation)
            + int(not second_git.reused_existing_observation),
            "reused_git_observations": int(first_git.reused_existing_observation)
            + int(second_git.reused_existing_observation),
            "suppressed_equivalent_work": int(second_result.reused)
            + int(second_git.reused_existing_observation),
        },
        operations=(first_op, second_op, first_git_op, second_git_op),
    )


def scenario_focused_retrieval(repository: Path, database: Path) -> ScenarioMeasurement:
    runtime = _runtime(repository, database)
    investigation = _investigation(runtime, "focused-retrieval")
    evidence = Evidence(
        id=uuid5(NAMESPACE_URL, "context-engine:baseline-evidence:focused"),
        content="The payment path is represented by the fixture payment module.",
        provenance=Provenance(
            source_type="baseline",
            source_id="focused-retrieval",
            repository_id=str(repository),
            repository_state="fixture",
            location="src/payment.py",
        ),
    )
    runtime.provenance.save_evidence(evidence)
    finding = Finding(
        id=uuid5(NAMESPACE_URL, "context-engine:baseline-finding:focused"),
        investigation_id=investigation.id,
        statement="The fixture contains a payment processing entry point.",
        explanation="The finding is directly supported by the fixture evidence.",
        evidence_ids=(evidence.id,),
    )
    runtime.knowledge.save_finding(finding, investigation_id=investigation.id)

    findings, operation = _timed(
        "focused_finding_retrieval",
        lambda: runtime.knowledge.findings(investigation.id),
    )
    payload = {
        "findings": _finding_payload(findings),
        "knowledge": _knowledge_payload(runtime.knowledge.facts(investigation.id)),
    }
    representation = measure_serialized(
        payload,
        token_estimator=runtime.snapshot_projector.estimate_tokens,
    )

    return ScenarioMeasurement(
        scenario="focused-finding-retrieval",
        description="Focused retrieval returns only the finding/knowledge records requested by the scenario.",
        metrics={
            "findings_returned": len(findings),
            "knowledge_records_returned": len(runtime.knowledge.facts(investigation.id)),
            "retrieval_representation": representation.as_dict(),
        },
        operations=(operation,),
    )


def scenario_bounded_snapshot(repository: Path, database: Path) -> ScenarioMeasurement:
    runtime = _runtime(repository, database)
    investigation = _investigation(runtime, "bounded-snapshot")

    evidence_items = []
    for index in range(8):
        evidence = Evidence(
            id=uuid5(NAMESPACE_URL, f"context-engine:baseline-evidence:snapshot:{index}"),
            content=(
                f"Fixture evidence item {index} documents a deterministic repository fact "
                "for bounded-context measurement."
            ),
            provenance=Provenance(
                source_type="baseline",
                source_id=f"snapshot-evidence-{index}",
                repository_id=str(repository),
                repository_state="fixture",
                location=f"src/file-{index}.py",
            ),
        )
        runtime.provenance.save_evidence(evidence)
        evidence_items.append(evidence)

        runtime.knowledge.save_knowledge(
            KnowledgeItem(
                id=uuid5(NAMESPACE_URL, f"context-engine:baseline-fact:{index}"),
                investigation_id=investigation.id,
                category=KnowledgeCategory.FACT,
                statement=(
                    f"Fixture fact {index} is intentionally verbose enough to exercise "
                    "bounded context selection."
                ),
                evidence_ids=(evidence.id,),
            )
        )

    facts = runtime.knowledge.facts(investigation.id)
    evidence = runtime.knowledge.supporting_evidence(investigation.id)
    context = SnapshotContext(
        investigation=investigation,
        state=runtime.lifecycle.current_state(investigation.id),
        facts=facts,
        evidence=evidence,
    )
    budget = ContextBudget(max_tokens=220)

    available = runtime.snapshot_projector.available_representation(context)
    snapshot, operation = _timed(
        "bounded_snapshot_generation",
        lambda: runtime.snapshot_projector.project(context, budget=budget),
    )
    available_measurement = measure_serialized(
        available,
        token_estimator=runtime.snapshot_projector.estimate_tokens,
    )
    bounded_measurement = measure_serialized(
        snapshot.as_dict(),
        token_estimator=runtime.snapshot_projector.estimate_tokens,
    )

    included = {
        category: len(snapshot.as_dict()[category])
        for category in (
            "facts",
            "hypotheses",
            "unknowns",
            "open_questions",
            "findings",
            "evidence",
            "affordances",
            "provenance",
        )
    }
    available_counts = {
        category: len(available[category])
        for category in included
    }
    excluded = {
        category: available_counts[category] - included[category]
        for category in included
        if available_counts[category] > included[category]
    }
    excluded_ids = {}
    for category in excluded:
        available_ids = {
            item["id"] for item in available[category] if isinstance(item, dict) and "id" in item
        }
        included_ids = {
            item["id"] for item in snapshot.as_dict()[category]
            if isinstance(item, dict) and "id" in item
        }
        excluded_ids[category] = sorted(available_ids - included_ids)

    return ScenarioMeasurement(
        scenario="bounded-context-snapshot",
        description="Bounded snapshot generation compared with the same projector's pre-budget candidate representation.",
        metrics={
            "requested_context_budget_tokens": budget.max_tokens,
            "consumed_context_budget_tokens": snapshot.budget["estimated_tokens"],
            "available_representation": available_measurement.as_dict(),
            "bounded_snapshot": bounded_measurement.as_dict(),
            "included_counts": included,
            "available_counts": available_counts,
            "excluded_by_budget_counts": excluded,
            "excluded_by_budget": {
                category: {
                    "reason": "context-budget",
                    "identifiers": identifiers,
                }
                for category, identifiers in excluded_ids.items()
            },
            "findings_returned": len(runtime.knowledge.findings(investigation.id)),
            "knowledge_records_returned": len(facts),
        },
        operations=(operation,),
    )


def _fixture_baseline(root: Path) -> BaselineMeasurement:
    database = root / "context.db"
    fixture = root / "repository"
    create_fixture_repository(fixture)

    scenarios = (
        scenario_initial_observation(fixture, database),
        scenario_repeated_work(fixture, root / "reuse.db"),
        scenario_focused_retrieval(fixture, root / "focused.db"),
        scenario_bounded_snapshot(fixture, root / "snapshot.db"),
    )
    return BaselineMeasurement(
        engine_version=_engine_version(),
        source_revision=_source_revision(),
        started_at_utc=datetime.now(timezone.utc).isoformat(),
        run_id=str(uuid5(NAMESPACE_URL, "context-engine:baseline-run")),
        fixture={
            "kind": "deterministic-git-fixture",
            "file_count": len(FIXTURE_FILES),
            "repository_state": "fixed-content-and-commit-metadata",
        },
        configuration={
            "snapshot_budget_tokens": 220,
            "token_estimator": "utf8-bytes-div-4-v1",
        },
        scenarios=scenarios,
    )


def _informational_current_repository(repository: Path, root: Path) -> ScenarioMeasurement:
    database = root / "current-repository.db"
    scenario = scenario_initial_observation(repository, database)
    return ScenarioMeasurement(
        scenario="current-repository-informational",
        description="Informational measurement of the supplied repository; not CI-comparable.",
        metrics={**scenario.metrics, "comparability": "informational-only"},
        operations=scenario.operations,
    )


def _summary(measurement: BaselineMeasurement) -> str:
    lines = [
        "Context-efficiency baseline",
        f"engine={measurement.engine_version} revision={measurement.source_revision}",
        "",
    ]
    for scenario in measurement.scenarios:
        metrics = scenario.metrics
        lines.append(f"- {scenario.scenario}")
        if "bounded_snapshot" in metrics:
            bounded = metrics["bounded_snapshot"]
            available = metrics["available_representation"]
            lines.append(
                f"  snapshot: {bounded['bytes']} bytes / {bounded['approximate_tokens']} tokens "
                f"(available: {available['bytes']} bytes / {available['approximate_tokens']} tokens)"
            )
            lines.append(
                f"  budget: {metrics['consumed_context_budget_tokens']} / "
                f"{metrics['requested_context_budget_tokens']} tokens"
            )
            lines.append(f"  excluded: {metrics['excluded_by_budget_counts'] or 'none'}")
        elif "performed_action_executions" in metrics:
            lines.append(
                f"  actions: {metrics['performed_action_executions']} performed / "
                f"{metrics['reused_action_results']} reused of {metrics['requested_action_executions']}"
            )
            lines.append(
                f"  git: {metrics['performed_git_observations']} performed / "
                f"{metrics['reused_git_observations']} reused of {metrics['requested_git_observations']}"
            )
        elif "findings_returned" in metrics:
            value = metrics["retrieval_representation"]
            lines.append(
                f"  retrieval: {metrics['findings_returned']} findings / "
                f"{metrics['knowledge_records_returned']} knowledge records; "
                f"{value['bytes']} bytes / {value['approximate_tokens']} tokens"
            )
        else:
            lines.append(
                f"  observers: {metrics['actual_observer_executions']} executed / "
                f"{metrics['requested_observer_executions']} requested"
            )
    for scenario in measurement.informational:
        lines.append(f"- {scenario.scenario}: informational only")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository",
        type=Path,
        help="Optional current repository to measure as an informational scenario.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the machine-readable JSON artifact to this path.",
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="context-engine-baseline-") as directory:
        measurement = _fixture_baseline(Path(directory))
        if args.repository:
            informational_root = Path(directory) / "informational"
            informational_root.mkdir()
            measurement = BaselineMeasurement(
                engine_version=measurement.engine_version,
                source_revision=measurement.source_revision,
                started_at_utc=measurement.started_at_utc,
                run_id=measurement.run_id,
                fixture=measurement.fixture,
                configuration=measurement.configuration,
                scenarios=measurement.scenarios,
                informational=(
                    _informational_current_repository(
                        args.repository.resolve(),
                        informational_root,
                    ),
                ),
            )

        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(measurement.to_json() + "\n", encoding="utf-8")

        print(_summary(measurement))
        if not args.output:
            print("")
            print(canonical_json(measurement.as_dict()))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

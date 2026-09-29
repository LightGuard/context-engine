"""CLI command handlers for the Context Engine."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TextIO
from uuid import UUID

from context_engine.context import ContextBudget, SnapshotContext
from context_engine.domain import FindingStatus, Investigation, Provenance, WorkItemIntent
from context_engine.cli.runtime import CliRuntime


def init(runtime: CliRuntime) -> dict[str, object]:
    return {
        "repository": str(runtime.settings.repository),
        "database": str(runtime.settings.database),
        "schema_version": runtime.database.schema_version(),
        "initialized": True,
    }


def observe(runtime: CliRuntime) -> dict[str, object]:
    repository = runtime.repository_observer.observe()
    git = runtime.git_observer.observe()
    return {
        "database": str(runtime.settings.database),
        "repository": {
            "observation_id": str(repository.observation_id),
            "repository_id": repository.repository_id,
            "repository_state": repository.repository_state,
            "observed_items": len(repository.entity_ids),
            "failure_count": len(repository.failure_evidence_ids),
        },
        "git": {
            "observation_id": str(git.observation_id),
            "repository_id": git.repository_id,
            "repository_state": git.repository_state,
            "commit_sha": git.commit_sha,
            "branch": git.branch,
            "detached": git.detached,
            "changed_file_count": len(git.changed_files),
            "reused": git.reused_existing_observation,
        },
    }


def investigate(
    runtime: CliRuntime,
    intent_source: str,
    *,
    stdin: TextIO | None = None,
) -> dict[str, object]:
    intent = _read_intent(intent_source, stdin=stdin)

    git = runtime.git_observer.observe()
    investigation = Investigation(intent)
    runtime.investigations.create(
        investigation,
        Provenance(
            source_type="work_item",
            source_id=f"{intent.provider}:{intent.work_item_id}",
            repository_id=git.repository_id,
            repository_state=git.repository_state,
        ),
    )

    candidates = runtime.affordance_generator.generate(investigation.id)
    ranked = runtime.affordance_ranker.rank(investigation.id, candidates)

    action = runtime.repository_action.execute(investigation.id)
    snapshot = build_snapshot(runtime, investigation.id, budget=ContextBudget())

    return {
        "investigation_id": str(investigation.id),
        "state": runtime.lifecycle.current_state(investigation.id).value,
        "repository": {
            "repository_id": git.repository_id,
            "repository_state": git.repository_state,
            "commit_sha": git.commit_sha,
        },
        "affordances": [
            {
                "affordance": item.affordance.as_dict(),
                "score": item.score.as_dict(),
            }
            for item in ranked
        ],
        "action": _action_result(action),
        "snapshot": snapshot.as_dict(),
    }


def context(
    runtime: CliRuntime,
    investigation_id: str,
    *,
    budget: int,
) -> dict[str, object]:
    parsed_id = _parse_uuid(investigation_id)
    snapshot = build_snapshot(runtime, parsed_id, budget=ContextBudget(max_tokens=budget))
    return snapshot.as_dict()


def affordances(
    runtime: CliRuntime,
    investigation_id: str,
    *,
    limit: int | None,
) -> dict[str, object]:
    parsed_id = _parse_uuid(investigation_id)
    _require_investigation(runtime, parsed_id)

    candidates = runtime.affordances.list(parsed_id)
    ranked = runtime.affordance_ranker.rank(parsed_id, candidates, limit=limit)
    return {
        "investigation_id": str(parsed_id),
        "affordances": [
            {
                "affordance": item.affordance.as_dict(),
                "score": item.score.as_dict(),
            }
            for item in ranked
        ],
    }


def findings(
    runtime: CliRuntime,
    investigation_id: str,
    *,
    status: str | None,
    limit: int,
) -> dict[str, object]:
    parsed_id = _parse_uuid(investigation_id)
    _require_investigation(runtime, parsed_id)

    if status is None:
        values = runtime.knowledge.findings(parsed_id)
    else:
        values = runtime.knowledge.findings_by_status(
            parsed_id,
            FindingStatus(status),
        )

    return {
        "investigation_id": str(parsed_id),
        "findings": [_finding(item) for item in values[:limit]],
        "truncated": len(values) > limit,
    }


def build_snapshot(
    runtime: CliRuntime,
    investigation_id: UUID,
    *,
    budget: ContextBudget,
):
    investigation = _require_investigation(runtime, investigation_id)
    state = runtime.lifecycle.current_state(investigation_id)
    if state is None:
        raise ValueError(f"investigation {investigation_id} has no lifecycle state")

    context = SnapshotContext(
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
    return runtime.snapshot_projector.project(context, budget=budget)


def _read_intent(source: str, *, stdin: TextIO | None) -> WorkItemIntent:
    try:
        if source == "-":
            if stdin is None:
                stdin = sys.stdin
            text = stdin.read()
        else:
            text = Path(source).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read work-item intent '{source}': {exc}") from exc
    return WorkItemIntent.from_json(text)


def _parse_uuid(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise ValueError(f"invalid investigation id: {value}") from exc


def _require_investigation(runtime: CliRuntime, investigation_id: UUID) -> Investigation:
    investigation = runtime.investigations.get(investigation_id)
    if investigation is None:
        raise LookupError(f"investigation {investigation_id} was not found")
    return investigation


def _action_result(result) -> dict[str, object]:
    return {
        "action_id": str(result.action_id),
        "outcome": result.outcome.value,
        "performed": result.performed,
        "reused": result.reused,
        "repository_id": result.repository_id,
        "repository_state": result.repository_state,
        "observation_id": str(result.observation_id) if result.observation_id else None,
        "observed_items": result.observed_items,
        "reused_items": result.reused_items,
        "failure_count": result.failure_count,
        "partial": result.partial,
        "diagnostics": list(result.diagnostics),
        "failure_evidence_ids": [str(value) for value in result.failure_evidence_ids],
    }


def _finding(item) -> dict[str, object]:
    return {
        "id": str(item.id),
        "statement": item.statement,
        "explanation": item.explanation,
        "status": item.status.value,
        "evidence_ids": [str(value) for value in item.evidence_ids],
        "observation_ids": [str(value) for value in item.observation_ids],
    }

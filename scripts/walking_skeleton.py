#!/usr/bin/env python3
"""Reproducible CLI demonstration of the Context Engine MVP walking skeleton."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from context_engine.cli.runtime import build_runtime
from context_engine.config import resolve_settings
from context_engine.domain import Evidence, Finding, Provenance


def _run(
    repository: Path,
    database: Path,
    *arguments: str,
) -> dict[str, object]:
    result = subprocess.run(
        [
            "context-engine",
            "--repository",
            str(repository),
            "--database",
            str(database),
            *arguments,
        ],
        check=False,
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout)["data"]


def _record_finding(repository: Path, database: Path, investigation_id: str) -> None:
    runtime = build_runtime(
        resolve_settings(repository=str(repository), database=str(database))
    )
    inspection = runtime.repository_observer.inspect()
    readme = next(
        entry for entry in inspection.entries if entry.relative_path == "README.md"
    )
    evidence = Evidence(
        content=f"Repository observation reports {readme.relative_path} as a {readme.kind}.",
        provenance=Provenance(
            source_type="repository_observer",
            source_id="walking-skeleton-demo-readme",
            repository_id=inspection.repository_id,
            repository_state=inspection.repository_state,
            location=readme.relative_path,
        ),
    )
    runtime.provenance.save_evidence(evidence)
    runtime.knowledge.save_finding(
        Finding(
            statement="The repository contains the observed README.md entry.",
            explanation="The finding is derived directly from repository observation.",
            evidence_ids=(evidence.id,),
        ),
        investigation_id=__import__("uuid").UUID(investigation_id),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument(
        "--intent",
        type=Path,
        default=Path("tests/fixtures/walking-skeleton/work-item-intent.json"),
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="context-engine-walking-skeleton-") as directory:
        database = Path(directory) / "context-engine.db"

        print("1. Initialize")
        print(json.dumps(_run(args.repository, database, "init", "--json"), indent=2))

        print("2. Observe repository and Git state")
        print(json.dumps(_run(args.repository, database, "observe", "--json"), indent=2))

        print("3. Create and run investigation")
        investigation = _run(
            args.repository,
            database,
            "investigate",
            "--intent",
            str(args.intent),
            "--json",
        )
        print(json.dumps(investigation, indent=2))
        investigation_id = investigation["investigation_id"]

        print("4. Regenerate/query affordances")
        print(
            json.dumps(
                _run(
                    args.repository,
                    database,
                    "affordances",
                    investigation_id,
                    "--json",
                ),
                indent=2,
            )
        )

        print("5. Record one evidence-backed finding")
        _record_finding(args.repository, database, investigation_id)

        print("6. Retrieve finding through the CLI")
        print(
            json.dumps(
                _run(
                    args.repository,
                    database,
                    "findings",
                    investigation_id,
                    "--json",
                ),
                indent=2,
            )
        )

        print("7. Retrieve bounded context in a new process")
        print(
            json.dumps(
                _run(
                    args.repository,
                    database,
                    "context",
                    investigation_id,
                    "--json",
                ),
                indent=2,
            )
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def test_baseline_script_produces_machine_readable_artifact(tmp_path: Path) -> None:
    output = tmp_path / "baseline.json"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/context_efficiency_baseline.py",
            "--output",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "Context-efficiency baseline" in result.stdout

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert [item["scenario"] for item in payload["scenarios"]] == [
        "initial-observation",
        "repeated-work-reuse",
        "focused-finding-retrieval",
        "bounded-context-snapshot",
    ]

    repeated = payload["scenarios"][1]["metrics"]
    assert repeated["requested_action_executions"] == 2
    assert repeated["performed_action_executions"] == 1
    assert repeated["reused_action_results"] == 1

    snapshot = payload["scenarios"][3]["metrics"]
    assert snapshot["bounded_snapshot"]["bytes"] > 0
    assert snapshot["bounded_snapshot"]["approximate_tokens"] > 0
    assert snapshot["available_representation"]["bytes"] >= snapshot["bounded_snapshot"]["bytes"]
    assert snapshot["requested_context_budget_tokens"] == 220
    assert snapshot["consumed_context_budget_tokens"] <= 220
    assert snapshot["excluded_by_budget_counts"]
    assert snapshot["excluded_by_budget"]


def test_baseline_script_supports_current_repository_informational_measurement(
    tmp_path: Path,
) -> None:
    output = tmp_path / "baseline.json"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/context_efficiency_baseline.py",
            "--repository",
            ".",
            "--output",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert len(payload["informational"]) == 1
    assert payload["informational"][0]["scenario"] == "current-repository-informational"
    assert payload["informational"][0]["metrics"]["comparability"] == "informational-only"

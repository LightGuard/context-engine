from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from context_engine.cli.main import main


def _git_repository(tmp_path: Path) -> Path:
    repository = tmp_path / "repo"
    repository.mkdir()
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    (repository / "README.md").write_text("context engine test repository\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "README.md"], check=True)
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
            "initial",
        ],
        check=True,
    )
    return repository


def _intent(tmp_path: Path) -> Path:
    path = tmp_path / "intent.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider": "local",
                "work_item_id": "test-1",
                "title": "Inspect repository",
                "description": "Exercise the local MVP workflow.",
                "acceptance_criteria": [
                    {"id": "criterion-1", "text": "Repository inspection is recorded."}
                ],
                "metadata": {},
            }
        ),
        encoding="utf-8",
    )
    return path


def _invoke(repository: Path, database: Path, *args: str) -> int:
    return main(
        [
            "--repository",
            str(repository),
            "--database",
            str(database),
            *args,
        ]
    )


def test_help_lists_mvp_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    output = capsys.readouterr().out
    for command in ("init", "observe", "investigate", "context", "affordances", "findings"):
        assert command in output


def test_init_is_idempotent_and_supports_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"

    assert _invoke(repository, database, "init", "--json") == 0
    first = json.loads(capsys.readouterr().out)

    assert _invoke(repository, database, "init", "--json") == 0
    second = json.loads(capsys.readouterr().out)

    assert first["ok"] is True
    assert second["ok"] is True
    assert first["data"]["schema_version"] == second["data"]["schema_version"]


def test_observe_reports_current_repository_and_git_state(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"

    assert _invoke(repository, database, "observe", "--json") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["ok"] is True
    assert payload["data"]["database"] == str(database.resolve())
    assert payload["data"]["repository"]["observed_items"] > 0
    assert payload["data"]["repository"]["observation_id"]
    assert payload["data"]["git"]["commit_sha"]
    assert payload["data"]["git"]["observation_id"]
    assert "working_tree" not in payload["data"]["git"]


def test_observe_subprocess_persists_reported_observations_and_reuses_git_state(
    tmp_path: Path,
) -> None:
    repository = _git_repository(tmp_path)
    database = (repository / ".agent" / "context.db").resolve()
    command = [
        sys.executable,
        "-c",
        "from context_engine.cli.main import main; raise SystemExit(main())",
        "--repository",
        str(repository),
        "observe",
        "--json",
    ]

    first_process = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    assert first_process.returncode == 0, first_process.stderr
    first = json.loads(first_process.stdout)["data"]
    assert first["database"] == str(database)
    assert first["git"]["reused"] is False

    second_process = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    assert second_process.returncode == 0, second_process.stderr
    second = json.loads(second_process.stdout)["data"]
    assert second["database"] == str(database)
    assert second["git"]["reused"] is True
    assert second["git"]["observation_id"] == first["git"]["observation_id"]

    with sqlite3.connect(database) as connection:
        for result, observer_type in (
            (first["repository"], "repository"),
            (first["git"], "git"),
        ):
            observation = connection.execute(
                """
                SELECT o.observer_type, p.source_type, p.repository_id, p.repository_state
                FROM observations o
                JOIN observation_provenance p ON p.observation_id = o.id
                WHERE o.id = ?
                """,
                (result["observation_id"],),
            ).fetchone()
            assert observation is not None
            assert observation[0] == observer_type
            assert observation[1] in {"repository_observer", "git_observer"}
            assert observation[2]
            assert observation[3]

        assert connection.execute(
            "SELECT COUNT(*) FROM observations WHERE observer_type = 'git'"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM observations WHERE observer_type = 'repository'"
        ).fetchone()[0] == 2


def test_observe_persistence_failure_returns_operational_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"
    assert _invoke(repository, database, "init") == 0
    capsys.readouterr()

    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TRIGGER reject_observations
            BEFORE INSERT ON observations
            BEGIN
                SELECT RAISE(ABORT, 'simulated observation write failure');
            END
            """
        )

    assert _invoke(repository, database, "observe", "--json") == 4
    error = json.loads(capsys.readouterr().err)
    assert error["ok"] is False
    assert error["error"]["code"] == "operational-error"
    assert "simulated observation write failure" in error["error"]["message"]


def test_investigate_runs_local_mvp_workflow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"
    intent = _intent(tmp_path)

    assert _invoke(repository, database, "investigate", "--intent", str(intent), "--json") == 0
    payload = json.loads(capsys.readouterr().out)
    data = payload["data"]

    assert payload["ok"] is True
    assert data["investigation_id"]
    assert data["action"]["action_id"]
    assert data["action"]["outcome"] in {"completed", "reused", "partial", "failed"}
    assert data["snapshot"]["objective"]["title"] == "Inspect repository"


def test_context_and_affordances_are_read_only_queries(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"
    intent = _intent(tmp_path)

    assert _invoke(repository, database, "investigate", "--intent", str(intent), "--json") == 0
    investigation_id = json.loads(capsys.readouterr().out)["data"]["investigation_id"]

    assert _invoke(repository, database, "context", investigation_id, "--json") == 0
    context_payload = json.loads(capsys.readouterr().out)
    assert context_payload["ok"] is True

    assert _invoke(repository, database, "affordances", investigation_id, "--json") == 0
    affordance_payload = json.loads(capsys.readouterr().out)
    assert affordance_payload["ok"] is True
    assert affordance_payload["data"]["affordances"]


def test_findings_empty_result_is_bounded_and_structured(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"
    intent = _intent(tmp_path)

    assert _invoke(repository, database, "investigate", "--intent", str(intent), "--json") == 0
    investigation_id = json.loads(capsys.readouterr().out)["data"]["investigation_id"]

    assert _invoke(repository, database, "findings", investigation_id, "--json") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["ok"] is True
    assert payload["data"]["findings"] == []
    assert payload["data"]["truncated"] is False


def test_missing_investigation_returns_structured_not_found(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"

    assert _invoke(
        repository,
        database,
        "context",
        "00000000-0000-0000-0000-000000000000",
        "--json",
    ) == 3
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"]["code"] == "not-found"


def test_missing_investigation_returns_human_error_without_json_option(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"

    assert _invoke(
        repository,
        database,
        "context",
        "00000000-0000-0000-0000-000000000000",
    ) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "context-engine error: investigation" in captured.err
    assert "was not found" in captured.err


def test_invalid_intent_returns_invalid_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repository = _git_repository(tmp_path)
    database = tmp_path / "context.db"
    intent = tmp_path / "invalid.json"
    intent.write_text("{not-json", encoding="utf-8")

    assert _invoke(repository, database, "investigate", "--intent", str(intent), "--json") == 2
    error = capsys.readouterr().err
    assert json.loads(error)["error"]["code"] == "invalid-input"

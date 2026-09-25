import pytest

from context_engine.cli.main import main


def test_help_is_available(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    output = capsys.readouterr().out
    assert "usage:" in output
    assert "context-engine" in output


def test_normal_invocation_initializes_default_database(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert main([]) == 0
    assert (tmp_path / ".agent" / "context.db").exists()


def test_cli_database_override_initializes_selected_database(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    database = tmp_path / "custom" / "context.db"

    assert main(["--database", str(database)]) == 0
    assert database.exists()

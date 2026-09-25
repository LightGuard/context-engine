from pathlib import Path

import pytest

from context_engine.config import (
    ConfigurationError,
    ensure_database_parent,
    resolve_settings,
)


def test_defaults_use_current_directory_and_agent_database(tmp_path: Path) -> None:
    settings = resolve_settings(cwd=tmp_path, environ={})

    assert settings.repository == tmp_path.resolve()
    assert settings.database == (tmp_path / ".agent/context.db").resolve()


def test_toml_then_environment_precedence(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    config = tmp_path / ".context-engine.toml"
    config.write_text(
        'repository = "repository"\ndatabase = "from-file.db"\n',
        encoding="utf-8",
    )

    settings = resolve_settings(
        cwd=tmp_path,
        environ={"CONTEXT_ENGINE_DATABASE": "from-env.db"},
    )

    assert settings.repository == repository.resolve()
    assert settings.database == (repository / "from-file.db").resolve()


def test_cli_values_override_file_and_environment(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    cli_repository = tmp_path / "cli-repository"
    cli_repository.mkdir()
    config = tmp_path / ".context-engine.toml"
    config.write_text(
        'repository = "repository"\ndatabase = "from-file.db"\n',
        encoding="utf-8",
    )

    settings = resolve_settings(
        cwd=tmp_path,
        repository=cli_repository,
        database="cli.db",
        environ={
            "CONTEXT_ENGINE_REPOSITORY": "env-repository",
            "CONTEXT_ENGINE_DATABASE": "env.db",
        },
    )

    assert settings.repository == cli_repository.resolve()
    assert settings.database == (cli_repository / "cli.db").resolve()


def test_relative_database_path_is_relative_to_resolved_repository(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    settings = resolve_settings(
        cwd=tmp_path,
        repository="repository",
        database="state/context.db",
        environ={},
    )

    assert settings.database == (repository / "state/context.db").resolve()


def test_invalid_repository_does_not_fall_back(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="does not exist"):
        resolve_settings(
            cwd=tmp_path,
            repository="missing",
            environ={},
        )


def test_repository_file_is_rejected(tmp_path: Path) -> None:
    repository = tmp_path / "not-a-directory"
    repository.write_text("not a directory", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="not a directory"):
        resolve_settings(
            cwd=tmp_path,
            repository=repository,
            environ={},
        )


def test_explicit_missing_config_file_fails(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="does not exist"):
        resolve_settings(
            cwd=tmp_path,
            config_file=tmp_path / "missing.toml",
            environ={},
        )


def test_invalid_config_file_fails(tmp_path: Path) -> None:
    config = tmp_path / "bad.toml"
    config.write_text("repository = [", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="invalid TOML"):
        resolve_settings(cwd=tmp_path, config_file=config, environ={})


def test_database_parent_is_created(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    settings = resolve_settings(
        cwd=tmp_path,
        repository=repository,
        database=".agent/nested/context.db",
        environ={},
    )

    assert not settings.database.parent.exists()
    ensure_database_parent(settings)
    assert settings.database.parent.is_dir()

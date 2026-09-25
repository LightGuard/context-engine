from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


DEFAULT_CONFIG_FILE = ".context-engine.toml"
REPOSITORY_ENV = "CONTEXT_ENGINE_REPOSITORY"
DATABASE_ENV = "CONTEXT_ENGINE_DATABASE"


class ConfigurationError(ValueError):
    """Raised when runtime configuration is invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    repository: Path
    database: Path


def _resolve_path(value: str | Path, *, base: Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def _read_config_file(path: Path) -> dict[str, str]:
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except OSError as exc:
        raise ConfigurationError(
            f"cannot read configuration file '{path}': {exc}"
        ) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(
            f"invalid TOML in configuration file '{path}': {exc}"
        ) from exc

    unknown = set(data) - {"repository", "database"}
    if unknown:
        names = ", ".join(sorted(unknown))
        raise ConfigurationError(
            f"unsupported configuration key(s) in '{path}': {names}"
        )

    values: dict[str, str] = {}
    for key in ("repository", "database"):
        if key in data:
            value = data[key]
            if not isinstance(value, str) or not value.strip():
                raise ConfigurationError(
                    f"configuration key '{key}' in '{path}' must be a non-empty string"
                )
            values[key] = value
    return values


def resolve_settings(
    *,
    repository: str | Path | None = None,
    database: str | Path | None = None,
    config_file: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> Settings:
    """Resolve settings using defaults -> TOML/env -> CLI overrides."""

    working_directory = (cwd or Path.cwd()).resolve()
    environment = os.environ if environ is None else environ

    selected_config = (
        _resolve_path(config_file, base=working_directory)
        if config_file is not None
        else working_directory / DEFAULT_CONFIG_FILE
    )

    file_values: dict[str, str] = {}
    if selected_config.exists():
        file_values = _read_config_file(selected_config)
    elif config_file is not None:
        raise ConfigurationError(
            f"configuration file '{selected_config}' does not exist"
        )

    repository_value = file_values.get("repository")
    database_value = file_values.get("database")

    if environment.get(REPOSITORY_ENV) is not None:
        repository_value = environment[REPOSITORY_ENV]
    if environment.get(DATABASE_ENV) is not None:
        database_value = environment[DATABASE_ENV]

    if repository is not None:
        repository_value = str(repository)
    if database is not None:
        database_value = str(database)

    repository_path = _resolve_path(
        repository_value or working_directory,
        base=working_directory,
    )

    if not repository_path.exists():
        raise ConfigurationError(
            f"repository path '{repository_path}' does not exist"
        )
    if not repository_path.is_dir():
        raise ConfigurationError(
            f"repository path '{repository_path}' is not a directory"
        )

    database_path = _resolve_path(
        database_value or ".agent/context.db",
        base=repository_path,
    )

    return Settings(repository=repository_path, database=database_path)


def ensure_database_parent(settings: Settings) -> None:
    """Create the configured database parent directory when it is safe to do so."""

    try:
        settings.database.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ConfigurationError(
            f"cannot create database parent directory "
            f"'{settings.database.parent}': {exc}"
        ) from exc

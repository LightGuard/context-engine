from __future__ import annotations

from datetime import datetime

import pytest

from context_engine.persistence.sqlite.database import SQLiteDatabase
from context_engine.persistence.sqlite.migrations import MigrationError, utc_timestamp


def test_initialize_creates_database_and_applies_schema(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")

    database.initialize()

    assert database.path.exists()
    assert database.schema_version() == database.latest_schema_version == 8
    with database.read() as connection:
        for table in (
            "engine_metadata",
            "entities",
            "relationships",
            "observations",
            "observation_provenance",
            "observation_investigations",
            "evidence",
            "evidence_provenance",
            "findings",
            "finding_support",
            "affordances",
        ):
            assert connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone() == (table,)


def test_initialize_is_idempotent(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO engine_metadata(key, value, created_at) VALUES (?, ?, ?)",
            ("example", "value", utc_timestamp()),
        )

    database.initialize()

    with database.read() as connection:
        assert connection.execute(
            "SELECT value FROM engine_metadata WHERE key = 'example'"
        ).fetchone() == ("value",)


def test_foreign_keys_are_enabled_on_every_connection(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()

    with database.read() as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)

    with database.transaction() as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_wal_is_enabled(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()

    with database.read() as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_transaction_commits(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()

    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO engine_metadata(key, value, created_at) VALUES (?, ?, ?)",
            ("committed", "yes", utc_timestamp()),
        )

    with database.read() as connection:
        assert connection.execute(
            "SELECT value FROM engine_metadata WHERE key = 'committed'"
        ).fetchone() == ("yes",)


def test_transaction_rolls_back_on_failure(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()

    with pytest.raises(RuntimeError):
        with database.transaction() as connection:
            connection.execute(
                "INSERT INTO engine_metadata(key, value, created_at) VALUES (?, ?, ?)",
                ("rolled-back", "no", utc_timestamp()),
            )
            raise RuntimeError("force rollback")

    with database.read() as connection:
        assert connection.execute(
            "SELECT value FROM engine_metadata WHERE key = 'rolled-back'"
        ).fetchone() is None


def test_failed_migration_does_not_advance_version(tmp_path, monkeypatch) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()

    with database.transaction() as connection:
        connection.execute("DROP TABLE engine_metadata")
        connection.execute("PRAGMA user_version = 0")

    import context_engine.persistence.sqlite.migrations as migrations

    broken = migrations.Migration(
        version=1,
        statements=("CREATE TABLE broken (id INTEGER)", "INVALID SQL"),
    )
    monkeypatch.setattr(migrations, "MIGRATIONS", (broken,))
    monkeypatch.setattr(migrations, "LATEST_SCHEMA_VERSION", 1)

    with pytest.raises(MigrationError):
        with database.read() as connection:
            migrations.apply_migrations(connection)

    assert database.schema_version() == 0
    with database.read() as connection:
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'broken'"
        ).fetchone() is None


def test_unsupported_schema_version_fails_actionably(tmp_path) -> None:
    database = SQLiteDatabase(tmp_path / "context.db")
    database.initialize()
    with database.transaction() as connection:
        connection.execute("PRAGMA user_version = 999")

    with pytest.raises(MigrationError, match="Unsupported SQLite schema version 999"):
        with database.read() as connection:
            from context_engine.persistence.sqlite.migrations import apply_migrations

            apply_migrations(connection)


def test_utc_timestamp_is_utc_and_round_trippable() -> None:
    value = utc_timestamp()
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert parsed.utcoffset().total_seconds() == 0

"""SQLite connection and transaction management."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator

from context_engine.persistence.sqlite.migrations import LATEST_SCHEMA_VERSION, apply_migrations


class SQLitePersistenceError(RuntimeError):
    """Raised when the SQLite persistence layer cannot safely initialize."""


class SQLiteDatabase:
    """Own SQLite connections and transaction boundaries for the operational store."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            try:
                apply_migrations(connection)
            except sqlite3.Error as exc:
                raise SQLitePersistenceError(
                    f"SQLite initialization failed for {self.path}: {exc}"
                ) from exc

    @contextmanager
    def transaction(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        """Run one persistence transaction and commit or roll it back atomically."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._open_connection()
        try:
            connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Provide a connection for persistence reads with deterministic cleanup."""
        connection = self._open_connection()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._open_connection()
        try:
            yield connection
        finally:
            connection.close()

    def _open_connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.execute("PRAGMA foreign_keys = ON")
        journal_mode = connection.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if str(journal_mode).lower() != "wal":
            connection.close()
            raise SQLitePersistenceError(
                f"SQLite WAL mode could not be enabled for {self.path}; "
                f"reported mode: {journal_mode!r}"
            )
        return connection

    def schema_version(self) -> int:
        with self.read() as connection:
            return int(connection.execute("PRAGMA user_version").fetchone()[0])

    @property
    def latest_schema_version(self) -> int:
        return LATEST_SCHEMA_VERSION

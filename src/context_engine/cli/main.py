from __future__ import annotations

import argparse
from collections.abc import Sequence

from context_engine.config import (
    ConfigurationError,
    ensure_database_parent,
    resolve_settings,
)

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context-engine",
        description="Context Engine",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s 0.1.0",
    )
    parser.add_argument(
        "--config",
        type=str,
        help="Path to the optional TOML configuration file.",
    )
    parser.add_argument(
        "--repository",
        type=str,
        help="Repository path; overrides configuration and environment.",
    )
    parser.add_argument(
        "--database",
        type=str,
        help="SQLite database path; overrides configuration and environment.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = resolve_settings(
            repository=args.repository,
            database=args.database,
            config_file=args.config,
        )
        ensure_database_parent(settings)
    except ConfigurationError as exc:
        raise SystemExit(f"context-engine configuration error: {exc}") from exc

    # Issue #2 establishes configuration only. Later issues consume these settings.
    return 0

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Sequence

from context_engine.cli.commands import affordances, context, findings, init, investigate, observe
from context_engine.cli.output import emit, emit_error
from context_engine.cli.runtime import build_runtime
from context_engine.config import ConfigurationError, ensure_database_parent, resolve_settings
from context_engine.persistence.sqlite import SQLitePersistenceError

__all__ = ["build_parser", "main"]

EXIT_INVALID_INPUT = 2
EXIT_UNAVAILABLE = 3
EXIT_OPERATIONAL = 4


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="context-engine",
        description="Context Engine",
    )
    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0")
    _add_global_options(parser)

    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="initialize the local Context Engine store")
    _add_json_option(init_parser)

    observe_parser = subparsers.add_parser("observe", help="observe current repository and Git state")
    _add_json_option(observe_parser)

    investigate_parser = subparsers.add_parser(
        "investigate",
        help="create and run a local investigation from work-item intent",
    )
    investigate_parser.add_argument(
        "--intent",
        required=True,
        help="path to canonical work-item intent JSON, or '-' to read stdin",
    )
    _add_json_option(investigate_parser)

    context_parser = subparsers.add_parser(
        "context",
        help="retrieve bounded context for an investigation",
    )
    context_parser.add_argument("investigation_id")
    context_parser.add_argument("--budget", type=_positive_int, default=1200)
    _add_json_option(context_parser)

    affordance_parser = subparsers.add_parser(
        "affordances",
        help="retrieve ranked and bounded affordances",
    )
    affordance_parser.add_argument("investigation_id")
    affordance_parser.add_argument("--limit", type=_positive_int)
    _add_json_option(affordance_parser)

    findings_parser = subparsers.add_parser(
        "findings",
        help="retrieve investigation findings",
    )
    findings_parser.add_argument("investigation_id")
    findings_parser.add_argument(
        "--status",
        choices=("unresolved", "confirmed", "rejected"),
    )
    findings_parser.add_argument("--limit", type=_positive_int, default=50)
    _add_json_option(findings_parser)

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

        if args.command == "init":
            result = init(build_runtime(settings))
        elif args.command == "observe":
            result = observe(build_runtime(settings))
        elif args.command == "investigate":
            result = investigate(build_runtime(settings), args.intent)
        elif args.command == "context":
            result = context(build_runtime(settings), args.investigation_id, budget=args.budget)
        elif args.command == "affordances":
            result = affordances(
                build_runtime(settings),
                args.investigation_id,
                limit=args.limit,
            )
        elif args.command == "findings":
            result = findings(
                build_runtime(settings),
                args.investigation_id,
                status=args.status,
                limit=args.limit,
            )
        else:
            raise ValueError(f"unsupported command: {args.command}")

        emit(args.command, result, as_json=getattr(args, "json", False))
        return 0

    except ConfigurationError as exc:
        emit_error("configuration-error", str(exc), as_json=getattr(args, "json", False))
        return EXIT_INVALID_INPUT
    except (SQLitePersistenceError, sqlite3.Error) as exc:
        emit_error("operational-error", str(exc), as_json=getattr(args, "json", False))
        return EXIT_OPERATIONAL
    except (ValueError, OSError) as exc:
        emit_error("invalid-input", str(exc), as_json=getattr(args, "json", False))
        return EXIT_INVALID_INPUT
    except LookupError as exc:
        emit_error("not-found", str(exc), as_json=getattr(args, "json", False))
        return EXIT_UNAVAILABLE
    except RuntimeError as exc:
        emit_error("operational-error", str(exc), as_json=getattr(args, "json", False))
        return EXIT_OPERATIONAL


def _add_global_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=str, help="path to the optional TOML configuration file")
    parser.add_argument(
        "--repository",
        type=str,
        help="repository path; overrides configuration and environment",
    )
    parser.add_argument(
        "--database",
        type=str,
        help="SQLite database path; overrides configuration and environment",
    )
    _add_json_option(parser)


def _add_json_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit deterministic machine-readable JSON",
    )


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed

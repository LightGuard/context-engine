"""Stable CLI output and error formatting."""

from __future__ import annotations

import json
import sys
from typing import TextIO


def emit(command: str, data: object, *, as_json: bool, stream: TextIO | None = None) -> None:
    if stream is None:
        stream = sys.stdout

    if as_json:
        payload = {"ok": True, "command": command, "data": data}
        print(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True), file=stream)
        return

    if isinstance(data, dict):
        for key, value in data.items():
            print(f"{key}: {_human_value(value)}", file=stream)
    else:
        print(_human_value(data), file=stream)


def emit_error(
    code: str,
    message: str,
    *,
    as_json: bool,
    stream: TextIO | None = None,
) -> None:
    if stream is None:
        stream = sys.stderr

    if as_json:
        payload = {"ok": False, "error": {"code": code, "message": message}}
        print(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True), file=stream)
    else:
        print(f"context-engine error: {message}", file=stream)


def _human_value(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(_human_value(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return str(value)

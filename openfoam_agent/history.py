"""Run history: one JSON line per action on a case (state tracking).

The history file is <runs root>/history.jsonl. It records what was changed,
what was run and what the checks said, so a report can always be traced back
to its settings, and the agent can see what it already tried.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import config


def _path() -> Path:
    return config.runs_root() / "history.jsonl"


def record(case: str, action: str, **data) -> dict:
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "case": case, "action": action, **data}
    with _path().open("a") as f:
        f.write(json.dumps(entry, default=str) + "\n")
    return entry


def read(case: str | None = None, last: int | None = None) -> list[dict]:
    path = _path()
    if not path.exists():
        return []
    entries = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if case is not None:
        entries = [e for e in entries if e.get("case") == case]
    return entries[-last:] if last else entries

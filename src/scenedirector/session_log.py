"""Append-only JSONL session log + the ground-truth stats computed from it.

Events are logged from inside TouchDesigner (pinches, directives applied or
rejected). compute_stats() derives the numbers the recap verifier treats as
ground truth - the recap may only cite figures that reproduce from this log.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from scenedirector.config import SESSION_LOG_DIR


def default_log_path() -> Path:
    return SESSION_LOG_DIR / f"session_{datetime.now():%Y%m%d}.jsonl"


def log_event(event: str, path: Path | None = None, **data) -> Path:
    """Append one event line. `event` is e.g. 'pinch' or 'command'."""
    path = Path(path) if path else default_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), "event": event, **data}
    with open(path, "a") as f:
        f.write(json.dumps(record) + "\n")
    return path


def read_events(path: Path) -> list[dict]:
    lines = Path(path).read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def compute_stats(path: Path) -> dict:
    """Ground truth for the recap verifier, computed directly from the log."""
    events = read_events(path)
    commands = [e for e in events if e["event"] == "command"]
    first = datetime.fromisoformat(events[0]["ts"]) if events else None
    last = datetime.fromisoformat(events[-1]["ts"]) if events else None
    return {
        "n_events": len(events),
        "n_pinches": sum(1 for e in events if e["event"] == "pinch"),
        "n_commands": len(commands),
        "n_applied": sum(1 for e in commands if e.get("applied")),
        "n_rejected": sum(1 for e in commands if not e.get("applied")),
        "duration_s": round((last - first).total_seconds(), 1) if events else 0.0,
    }

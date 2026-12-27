"""Append-only JSONL session log + the ground-truth stats computed from it.

Events are logged from inside TouchDesigner (pinches, directives applied or
rejected). compute_stats() derives the numbers the recap verifier treats as
ground truth - the recap may only cite figures that reproduce from this log.

There is one file a day, and every event carries the id of its session. Stats
cover the latest session only: two short visits are not one long one.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from scenedirector.config import SESSION_LOG_DIR

_session: tuple[str, Path] | None = None  # id and file of the current session


def start_session() -> tuple[str, Path]:
    """Give everything logged from now on a new session id. Nothing is written
    yet, so opening the project for a moment does not count as a session."""
    global _session
    day_file = SESSION_LOG_DIR / f"session_{datetime.now():%Y%m%d}.jsonl"
    _session = uuid.uuid4().hex[:8], day_file
    return _session


def log_event(event: str, path: Path | None = None, **data) -> Path:
    """Append one event line. `event` is e.g. 'pinch' or 'command'."""
    session, day_file = _session or start_session()
    path = Path(path) if path else day_file
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "session": session, "event": event, **data,
    }
    with open(path, "a") as f:
        f.write(json.dumps(record) + "\n")
    return path


def read_events(path: Path) -> list[dict]:
    lines = Path(path).read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def compute_stats(path: Path) -> dict:
    """Ground truth for the recap verifier, computed directly from the log.

    Covers the session of the last event. Logs from before sessions had ids
    count as one session.
    """
    events = read_events(path)
    if events:
        latest = events[-1].get("session")
        events = [e for e in events if e.get("session") == latest]
    commands = [e for e in events if e["event"] == "command"]
    first = datetime.fromisoformat(events[0]["ts"]) if events else None
    last = datetime.fromisoformat(events[-1]["ts"]) if events else None
    n_applied = sum(1 for e in commands if e.get("applied"))
    n_refused = sum(1 for e in commands if e.get("refused"))
    n_api_errors = sum(1 for e in commands if e.get("api_error"))
    return {
        "n_events": len(events),
        "n_pinches": sum(1 for e in events if e["event"] == "pinch"),
        "n_commands": len(commands),
        "n_applied": n_applied,
        "n_refused": n_refused,  # off topic, so the model declined
        "n_blocked": len(commands) - n_applied - n_refused - n_api_errors,
        "n_api_errors": n_api_errors,  # no answer came back
        "duration_s": round((last - first).total_seconds(), 1) if events else 0.0,
    }

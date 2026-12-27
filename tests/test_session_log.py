"""The numbers a recap is checked against have to be right themselves."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from scenedirector import session_log
from scenedirector.config import REPO_ROOT
from scenedirector.session_log import compute_stats, log_event, start_session


class Clock(datetime):
    current = datetime(2026, 7, 10, 9, 0, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.current

    @classmethod
    def advance(cls, **kwargs):
        cls.current += timedelta(**kwargs)


@pytest.fixture
def clock(monkeypatch, tmp_path):
    monkeypatch.setattr(Clock, "current", Clock.current)  # put back afterwards
    monkeypatch.setattr(session_log, "datetime", Clock)
    monkeypatch.setattr(session_log, "SESSION_LOG_DIR", tmp_path)
    monkeypatch.setattr(session_log, "_session", None)
    return Clock


def test_two_sessions_do_not_merge(clock):
    """Two five-minute visits on one day used to make a nine-hour session."""
    log_event("pinch")
    clock.advance(minutes=5)
    log_event("pinch")

    clock.advance(hours=9)
    start_session()
    log_event("gesture", name="fist", mode="burst")
    clock.advance(minutes=5)
    path = log_event("pinch")

    stats = compute_stats(path)
    assert stats["duration_s"] == 300
    assert stats["n_events"] == 2
    assert stats["n_pinches"] == 1


def test_session_past_midnight_stays_in_one_file(clock):
    clock.advance(hours=14, minutes=59)
    before = log_event("pinch")
    clock.advance(minutes=2)
    after = log_event("pinch")
    assert before == after
    assert compute_stats(after)["duration_s"] == 120


def test_opening_the_project_is_not_a_session_yet(clock, tmp_path):
    """Otherwise a quick look at the project would hide the session before."""
    start_session()
    assert list(tmp_path.iterdir()) == []


def test_api_error_is_not_a_rejection(clock):
    log_event("command", text="blue", applied=True)
    log_event("command", text="order a pizza", applied=False, refused=True)
    log_event("command", text="glitter", applied=False, error="unknown parameter")
    path = log_event("command", text="red", applied=False, api_error=True)
    stats = compute_stats(path)
    assert stats["n_commands"] == 4
    for name in ("n_applied", "n_refused", "n_blocked", "n_api_errors"):
        assert stats[name] == 1, name


def test_log_from_before_sessions_had_ids_still_reads():
    path = REPO_ROOT / "reports" / "session_logs" / "session_20260710.jsonl"
    assert "session" not in json.loads(path.read_text().splitlines()[0])
    stats = compute_stats(path)
    assert (stats["n_events"], stats["n_pinches"], stats["duration_s"]) == (3, 0, 163.3)

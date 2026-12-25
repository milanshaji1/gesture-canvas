"""Session-log stats and recap verification - including the seeded wrong
count that proves the recap gate blocks unverified figures."""
import json

import pytest
from conftest import FakeResponse, api_failure

from scenedirector import cli
from scenedirector.recap import generate_recap, render_recap, verify_recap
from scenedirector.session_log import compute_stats, log_event


def build_log(tmp_path):
    path = tmp_path / "session.jsonl"
    for _ in range(3):
        log_event("pinch", path=path)
    log_event("command", path=path, text="make it blue", applied=True)
    log_event("command", path=path, text="order a pizza", applied=False, refused=True)
    return path


def test_stats_computed_from_log(tmp_path):
    stats = compute_stats(build_log(tmp_path))
    assert stats["n_pinches"] == 3
    assert stats["n_commands"] == 2
    assert stats["n_applied"] == 1
    assert stats["n_refused"] == 1
    assert stats["n_events"] == 5


def test_true_citation_verifies(tmp_path):
    stats = compute_stats(build_log(tmp_path))
    text = "You pinched {{3|n_pinches}} times and gave {{2|n_commands}} commands."
    citations = verify_recap(text, stats)
    assert all(c.ok for c in citations), [c.error for c in citations]


def test_seeded_wrong_count_is_blocked(tmp_path):
    """The test this gate exists for: a fabricated figure must fail."""
    stats = compute_stats(build_log(tmp_path))
    citations = verify_recap("You pinched {{99|n_pinches}} times.", stats)
    (c,) = citations
    assert not c.ok
    assert "99" in c.error


def test_unknown_stat_key_is_blocked(tmp_path):
    stats = compute_stats(build_log(tmp_path))
    (c,) = verify_recap("Your vibe score was {{10|vibe_score}}.", stats)
    assert not c.ok
    assert "vibe_score" in c.error


def test_render_strips_keys_keeps_values():
    assert render_recap("You pinched {{3|n_pinches}} times.") == "You pinched 3 times."


# --- the gate covers every figure, not only the cited ones -------------------

STATS = {"n_pinches": 3, "n_commands": 2, "n_events": 1000, "duration_s": 163.3}
GOOD = "You pinched {{3|n_pinches}} times"  # one citation that does verify


def passes(text: str) -> bool:
    checks = verify_recap(text, STATS)
    return bool(checks) and all(c.ok for c in checks)


def test_clean_recap_passes():
    assert passes(
        GOOD + " and gave {{2|n_commands}} commands in a {{163.3|duration_s}}-second "
        "session (about {{163|duration_s}} seconds, {{1,000|n_events}} events)."
    )


def test_uncited_number_is_blocked():
    text = GOOD + ", fired 4,200 particles and held 60 fps for 45 minutes."
    failed = [c.claimed for c in verify_recap(text, STATS) if not c.ok]
    assert failed == ["4,200", "60", "45"]


@pytest.mark.parametrize("bad", ["\u0663", "\uff13", "\u00bd", "\u4e09", "3rd", "x3"])
def test_number_in_any_script_is_blocked(bad):
    assert not passes(f"{GOOD}, then {bad} more.")


@pytest.mark.parametrize("bad", ["{99|n_pinches}", "{{99}}", "{{99|n_pinches}", "{{many}}"])
def test_malformed_citation_is_blocked(bad):
    assert not passes(f"{GOOD}, or {bad} by another count.")


@pytest.mark.parametrize("bad", [
    "twenty times", "Twenty-one times", "twice", "a dozen times", "one command",
    "zero refusals", "half of them", "hundreds of sparks", "double the speed",
])
def test_number_word_is_blocked(bad):
    assert not passes(f"{GOOD}, with {bad}.")


def test_words_that_only_contain_a_number_word_pass():
    assert passes(GOOD + ". Someone often used a tone of attention, a second in.")


@pytest.mark.parametrize("claimed,ok", [
    ("1000", True), ("1,000", True), ("1005", False), ("996", False), ("999.6", False),
])
def test_count_must_match_exactly(claimed, ok):
    assert passes(f"The log holds {{{{{claimed}|n_events}}}} events.") is ok


@pytest.mark.parametrize("claimed,ok", [
    ("163.3", True), ("163", True), ("164", False), ("160", False), ("163.4", False),
])
def test_measurement_may_be_rounded_but_not_changed(claimed, ok):
    assert passes(f"You played for {{{{{claimed}|duration_s}}}} seconds.") is ok


@pytest.mark.parametrize("claimed", ["3%", "$3", "3 times", "about 3", "1,00,0", "three"])
def test_claim_must_be_a_plain_number(claimed):
    assert not passes(f"You pinched {{{{{claimed}|n_pinches}}}} times.")


@pytest.mark.parametrize("text", [
    "Up {{3|n_pinches}}% today.",
    "It cost ${{3|n_pinches}}.",
    "You pinched {{3|n_pinches}}k times.",
    "You pinched -{{3|n_pinches}} times.",
    "You pinched {{3|n_pinches}}{{2|n_commands}} times.",
    "You pinched {{3|n_pinches}} percent of the time.",
    "You pinched for {{3|n_pinches}} minutes.",
    "You played for {{163.3|duration_s}} minutes.",
    "You played for {{163.3|duration_s}}.",
])
def test_a_true_value_cannot_be_dressed_up_as_another_claim(text):
    assert not passes(text)


class ScriptedTracker:
    """Stands in for the API: hands out prepared replies, keeps the requests."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def create(self, system, messages):
        self.requests.append([dict(m) for m in messages])
        return {"content": [{"type": "text", "text": self.replies.pop(0)}]}

    def summary(self):
        return {"n_calls": len(self.requests)}


def test_repair_round_is_told_about_uncited_figures(tmp_path):
    tracker = ScriptedTracker(GOOD + " and fired 4,200 sparks, twice.", GOOD + ".")
    result = generate_recap(build_log(tmp_path), tracker=tracker)
    assert result.ok
    assert result.text == "You pinched 3 times."
    repair_request = tracker.requests[1][-1]["content"]
    assert "4,200" in repair_request and "twice" in repair_request
    assert "n_pinches" not in repair_request  # that one was fine


def test_recap_with_an_uncited_figure_is_never_shown(tmp_path):
    bad = GOOD + " and fired 4,200 sparks."
    result = generate_recap(build_log(tmp_path), tracker=ScriptedTracker(bad, bad))
    assert not result.ok
    assert result.text == ""
    assert "4,200" in result.error  # the reader is told what was blocked


@pytest.mark.parametrize("reply,expected", [
    (api_failure(529, "Overloaded"), "Overloaded"),
    (FakeResponse(GOOD, stop_reason="max_tokens"), "token cap"),
    (FakeResponse("", stop_reason="refusal"), "declined"),
])
def test_recap_reports_api_trouble_instead_of_crashing(
    fake_api, tmp_path, capsys, reply, expected
):
    fake_api(reply)
    assert cli.main(["--recap", str(build_log(tmp_path))]) == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["ok"] is False and printed["recap"] == ""
    assert expected in printed["error"]

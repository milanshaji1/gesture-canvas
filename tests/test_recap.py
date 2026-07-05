"""Session-log stats and recap verification - including the seeded wrong
count that proves the recap gate blocks unverified figures."""
from scenedirector.recap import render_recap, verify_recap
from scenedirector.session_log import compute_stats, log_event


def build_log(tmp_path):
    path = tmp_path / "session.jsonl"
    for _ in range(3):
        log_event("pinch", path=path)
    log_event("command", path=path, text="make it blue", applied=True)
    log_event("command", path=path, text="order a pizza", applied=False)
    return path


def test_stats_computed_from_log(tmp_path):
    stats = compute_stats(build_log(tmp_path))
    assert stats["n_pinches"] == 3
    assert stats["n_commands"] == 2
    assert stats["n_applied"] == 1
    assert stats["n_rejected"] == 1
    assert stats["n_events"] == 5


def test_true_citation_verifies(tmp_path):
    stats = compute_stats(build_log(tmp_path))
    text = "You pinched {{3|n_pinches}} times and gave {{2|n_commands}} commands."
    citations = verify_recap(text, stats)
    assert all(c.ok for c in citations), [c.error for c in citations]


def test_seeded_wrong_count_is_blocked(tmp_path):
    """The load-bearing test: a fabricated figure must fail verification."""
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

"""Director contract tests (mocked API): the caller only ever receives a
validated parameter dict or a typed error - never unchecked model text."""
import json

import pytest

from scenedirector import director


class FakeResponse:
    def __init__(self, text: str):
        self._text = text

    def raise_for_status(self):
        pass

    def json(self):
        return {
            "content": [{"type": "text", "text": self._text}],
            "usage": {"input_tokens": 100, "output_tokens": 40},
        }


@pytest.fixture
def fake_api(monkeypatch):
    """Queue up model replies; capture the payload of every call."""
    calls = []

    def install(*replies):
        queue = list(replies)

        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append(json)
            return FakeResponse(queue.pop(0))

        monkeypatch.setattr(director.requests, "post", fake_post)
        monkeypatch.setattr(director, "load_api_key", lambda: "test-key")
        return calls

    return install


def test_valid_json_first_try(fake_api):
    calls = fake_api('{"speed": 2.0}')
    result = director.direct("make it fast")
    assert result.ok
    assert result.params == {"speed": 2.0}
    assert len(calls) == 1
    assert result.usage["cost_usd"] > 0


def test_repair_round_recovers(fake_api):
    calls = fake_api('{"speed": 9000}', '{"speed": 5.0}')
    result = director.direct("ludicrous speed")
    assert result.ok
    assert result.params == {"speed": 5.0}
    assert len(calls) == 2
    # The repair message must tell the model exactly what failed.
    repair_text = calls[1]["messages"][-1]["content"]
    assert "failed validation" in repair_text
    assert "speed" in repair_text


def test_two_strikes_blocks(fake_api):
    fake_api('{"opacity": 0.5}', 'still not json')
    result = director.direct("do something weird")
    assert not result.ok
    assert result.params == {}
    assert result.error


def test_refusal_passes_through_without_repair(fake_api):
    calls = fake_api('{"refusal": "not about the scene"}')
    result = director.direct("what is the weather tomorrow?")
    assert result.refused
    assert not result.ok
    assert result.params == {}
    assert len(calls) == 1  # a clean refusal must not burn a repair round


def test_current_state_reaches_the_model(fake_api):
    calls = fake_api('{"speed": 4.0}')
    director.direct("double it", current={"speed": 2.0})
    user_msg = calls[0]["messages"][0]["content"]
    assert '"speed": 2.0' in user_msg


def test_missing_api_key_exits_with_guidance(monkeypatch):
    monkeypatch.setattr(director, "load_api_key", lambda: None)
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        director.direct("make it blue")


def test_usage_tracker_cost_accounting():
    tracker = director.UsageTracker(model="claude-haiku-4-5")
    tracker.input_tokens, tracker.output_tokens = 1_000_000, 1_000_000
    assert tracker.cost_usd == pytest.approx(1.00 + 5.00)

"""Director contract tests (mocked API): the caller only ever receives a
validated parameter dict or a typed error - never unchecked model text."""
import pytest
import requests
from conftest import FakeResponse, api_failure

from scenedirector import director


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


def test_usage_tracker_cost_accounting():
    tracker = director.UsageTracker(model="claude-haiku-4-5")
    tracker.input_tokens, tracker.output_tokens = 1_000_000, 1_000_000
    assert tracker.cost_usd == pytest.approx(1.00 + 5.00)


# --- when the API does not give a usable reply -------------------------------


def test_missing_api_key_is_an_ordinary_error(monkeypatch):
    """SystemExit would end the process, and inside TouchDesigner the app."""
    monkeypatch.setattr(director, "load_api_key", lambda: None)
    result = director.direct("make it blue")
    assert not result.ok and result.api_error
    assert "ANTHROPIC_API_KEY is not set" in result.error


def test_billing_error_shows_what_the_api_said(fake_api):
    calls = fake_api(api_failure(400, "Your credit balance is too low"))
    result = director.direct("make it blue")
    assert not result.ok and result.api_error
    assert "Your credit balance is too low" in result.error
    assert len(calls) == 1  # a bad request will not get better


def test_reply_cut_off_at_the_token_cap_is_not_blamed_on_the_json(fake_api):
    calls = fake_api(FakeResponse("", stop_reason="max_tokens"))
    result = director.direct("make it blue")
    assert not result.ok and not result.api_error
    assert "token cap" in result.error
    assert len(calls) == 1  # the same cap would cut off a repair too


def test_refusal_by_the_api_is_a_refusal(fake_api):
    calls = fake_api(FakeResponse(body={
        "content": [], "stop_reason": "refusal",
        "stop_details": {"category": "cyber", "explanation": "not allowed"},
        "usage": {"input_tokens": 100, "output_tokens": 0},
    }))
    result = director.direct("make it blue")
    assert result.refused and not result.ok
    assert "not allowed" in result.error
    assert len(calls) == 1


def test_empty_reply_is_not_sent_back_as_an_empty_message(fake_api):
    calls = fake_api("", '{"speed": 2.0}')
    assert director.direct("make it fast").params == {"speed": 2.0}
    assert all(m["content"] for m in calls[1]["messages"])


def test_retries_on_529(fake_api, clock):
    busy = api_failure(529, "Overloaded")
    calls = fake_api(busy, busy, '{"speed": 2.0}')
    result = director.direct("make it fast")
    assert result.ok
    assert len(calls) == 3
    assert result.usage["n_retries"] == 2
    assert result.usage["n_calls"] == 1  # one answered call, however many tries
    assert len(clock.pauses) == 2


@pytest.mark.parametrize("failure", [
    api_failure(529, "Overloaded"),
    api_failure(429, "Slow down"),
    api_failure(500, "Internal server error"),
    requests.ConnectionError("no route"),
])
def test_gives_up_after_two_retries(fake_api, failure):
    calls = fake_api(failure)
    result = director.direct("make it fast")
    assert not result.ok and result.api_error
    assert len(calls) == 3


def test_retry_after_is_honoured(fake_api, clock):
    fake_api(api_failure(429, "Slow down", headers={"retry-after": "4"}), '{"speed": 2.0}')
    assert director.direct("make it fast").ok
    assert clock.pauses == [4.0]


def test_does_not_wait_longer_than_a_person_would(fake_api, clock):
    calls = fake_api(api_failure(429, "Slow down", headers={"retry-after": "60"}))
    result = director.direct("make it fast")
    assert "Slow down" in result.error
    assert len(calls) == 1 and clock.pauses == []


def test_timeout_counts_in_latency(fake_api):
    fake_api(requests.ReadTimeout("read timed out"))
    result = director.direct("make it fast")
    assert result.api_error and "no reply" in result.error
    assert result.usage["latency_s"] == 10  # the patience of a person at the canvas


@pytest.mark.parametrize("patience_s", [5, 60, 61.515, 200])
def test_a_hung_network_never_outlasts_the_patience(fake_api, patience_s):
    calls = fake_api(requests.ReadTimeout("read timed out"))
    tracker = director.UsageTracker(patience_s=patience_s)
    assert director.direct("make it fast", tracker=tracker).api_error
    assert tracker.latency_s <= patience_s
    assert len(calls) == {5: 1, 60: 2, 61.515: 2, 200: 3}[patience_s]


def test_unreachable_api_is_reported_as_a_network_problem(fake_api):
    fake_api(requests.ConnectTimeout("connect timed out"))
    assert "check the network" in director.direct("make it fast").error


def test_a_mangled_key_is_not_printed(fake_api):
    fake_api(requests.exceptions.InvalidHeader("bad header value: 'sk-ant-secret\n'"))
    result = director.direct("make it fast")
    assert "ANTHROPIC_API_KEY" in result.error
    assert "sk-ant-secret" not in result.error


@pytest.mark.parametrize("reply", [
    FakeResponse(body="<html>Sign in to the hotel wifi</html>"),
    FakeResponse(body={"unexpected": "shape"}),
    FakeResponse(status=502, body="<html>Bad gateway</html>"),
    requests.exceptions.ChunkedEncodingError("cut off"),
])
def test_odd_replies_become_errors_not_crashes(fake_api, reply):
    fake_api(reply)
    result = director.direct("make it fast")
    assert not result.ok and result.api_error and result.error

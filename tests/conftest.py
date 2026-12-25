"""A stand-in for the Claude API, shared by every test that would call it."""
import pytest

from scenedirector import director


class FakeResponse:
    def __init__(self, text="", status=200, stop_reason="end_turn", headers=None, body=None):
        self.status_code = status
        self.reason = "fake reason"
        self.headers = headers or {}
        self._body = body if body is not None else {
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": stop_reason,
            "usage": {"input_tokens": 100, "output_tokens": 40},
        }

    def json(self):
        if isinstance(self._body, str):  # e.g. a proxy's HTML page
            raise ValueError("not JSON")
        return self._body


def api_failure(status: int, message: str, **kwargs) -> FakeResponse:
    body = {"type": "error", "error": {"type": "some_error", "message": message}}
    return FakeResponse(status=status, body=body, **kwargs)


class Clock:
    """Replaces the time module, so tests of waiting do not wait."""

    def __init__(self):
        self.now, self.pauses = 0.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.pauses.append(seconds)
        self.now += seconds + 0.01  # a real sleep always runs a little over


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(director, "time", clock)
    return clock


@pytest.fixture
def fake_api(monkeypatch, clock):
    """Queue up replies; capture the payload of every request.

    A reply is the model's text, a FakeResponse, or an exception to raise.
    The last one repeats once the queue runs out. On the fake clock a request
    takes one second, or as long as it is allowed to if it times out.
    """
    calls = []

    def install(*replies):
        queue = list(replies)

        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append(json)
            reply = queue.pop(0) if len(queue) > 1 else queue[0]
            _, read_timeout_s = timeout
            assert read_timeout_s > 0  # requests refuses anything else
            clock.now += read_timeout_s if isinstance(reply, director.requests.Timeout) else 1
            if isinstance(reply, Exception):
                raise reply
            return FakeResponse(reply) if isinstance(reply, str) else reply

        monkeypatch.setattr(director.requests, "post", fake_post)
        monkeypatch.setattr(director, "load_api_key", lambda: "test-key")
        return calls

    return install

"""Stand-ins for the Claude API and for a computer with TouchDesigner on it."""
import runpy
import shutil
import sys
import threading

import pytest
from fake_td import make_td

from scenedirector import director, session_log
from scenedirector.config import REPO_ROOT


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


TRACKING = {  # what the tracking puts out with one open hand in the middle
    "hand_on": {"dx": 1}, "hand2_on": {"dx": 0}, "circle_size": {"dx": 0.06},
    "pinch_pos": {"px": 0.5, "py": 0.5}, "pinch_pos2": {"p2x": 0, "p2y": 0},
    "span_norm": {"dx": 0},
}


class Studio:
    """Someone else's computer: a clone in a folder with a space in its name,
    the tracking plugin unzipped into it, and TouchDesigner."""

    def __init__(self, folder):
        self.clone = folder / "my clone"
        for name in ("reports", "src", "td", "td_bridge"):
            shutil.copytree(REPO_ROOT / name, self.clone / name, ignore=shutil.ignore_patterns(
                "plugins", "*.toe", "build_log.txt", "__pycache__"))
        self.plugin = self.clone / "td" / "plugins" / "release" / "toxes"
        particles = folder / "Samples" / "Palette" / "Tools"
        for tox in (self.plugin / "MediaPipe.tox", self.plugin / "hand_tracking.tox",
                    particles / "particlesGpu.tox"):
            tox.parent.mkdir(parents=True, exist_ok=True)
            tox.touch()
        self.td = make_td(self.clone / "td", folder / "Samples")
        self.scene = self.td.op("/project1")
        self.op = self.scene.op

    def build(self) -> bool:
        ok = runpy.run_path(str(self.clone / "td" / "build_network.py"))["build_all"]()
        for name, channels in TRACKING.items():
            if self.op(name):
                self.op(name).channels = channels
        return ok

    def check(self) -> dict:
        return runpy.run_path(str(self.clone / "td" / "verify_network.py"))["VERIFY_RESULT"]

    def frames(self, landmarks, count=12):
        """Draw some frames with this hand in front of the webcam, calling the
        scripts that TouchDesigner would: some every frame, and some when the
        channel they watch goes from 0 to 1."""
        self.op("hand_tracking/h1/out1").channels = landmarks
        each_frame = [op for op in self.scene.children if op.par.framestart.val]
        watching = [op for op in self.scene.children if op.par.offtoon.val]

        def values():
            return [self.op(dat.par.chop.val)[dat.par.channel.val] for dat in watching]

        for frame in range(count):
            before = values()
            for dat in each_frame:
                dat.module.onFrameStart(frame)
            for dat, was, now in zip(watching, before, values()):
                if now and not was:
                    dat.module.onOffToOn(now, 0, now, was)

    def answer(self):
        """Give Claude time to answer, then draw the next frame."""
        for thread in threading.enumerate():
            if thread.name == "claude":
                thread.join(timeout=5)
        self.frames({}, count=1)

    @property
    def log(self) -> str:
        return (self.clone / "td" / "build_log.txt").read_text(encoding="utf-8")


@pytest.fixture
def studio(tmp_path, monkeypatch):
    studio = Studio(tmp_path)
    monkeypatch.setitem(sys.modules, "td", studio.td)
    monkeypatch.setattr(sys, "path", sys.path[:])  # the scripts add to it
    monkeypatch.setattr(session_log, "SESSION_LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(session_log, "_session", None)
    return studio

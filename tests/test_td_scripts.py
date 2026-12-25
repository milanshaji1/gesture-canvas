"""The TouchDesigner scripts, run on the stand-in from fake_td.py.

This proves the scripts run anywhere and set what they should. How the scene
looks still takes TouchDesigner, a webcam and a person.
"""
import runpy
import shutil
import subprocess
import sys

import pytest
from fake_td import MENUS, make_td
from test_gestures import hand

from scenedirector import session_log
from scenedirector.config import REPO_ROOT

TRACKING = {  # what the tracking puts out with one open hand in the middle
    "hand_on": {"dx": 1}, "hand2_on": {"dx": 0}, "gesture_state": {"pinch": 0},
    "pinch_pos": {"px": 0.5, "py": 0.5}, "pinch_pos2": {"p2x": 0, "p2y": 0},
    "circle_size": {"dx": 0.06}, "aperture01": {"dx": 1}, "span_norm": {"dx": 0},
}


class Studio:
    """Someone else's computer: a clone in a folder with a space in its name,
    the tracking plugin unzipped into it, and TouchDesigner."""

    def __init__(self, folder):
        self.clone = folder / "my clone"
        for name in ("src", "td", "td_bridge"):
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
        """Draw some frames with this hand in front of the webcam."""
        self.op("hand_tracking/h1/out1").channels = landmarks
        for dat in [op for op in self.scene.children if op.par.framestart.val]:
            for frame in range(count):
                dat.module.onFrameStart(frame)

    def pinch(self):
        """The pinch channel goes from 0 to 1."""
        for dat in [op for op in self.scene.children if op.par.offtoon.val]:
            if (dat.par.chop.val, dat.par.channel.val) == ("gesture_state", "pinch"):
                dat.module.onOffToOn(None, 0, 1, 0)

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


def test_builds_from_any_clone(studio):
    assert studio.build()
    assert "FAIL" not in studio.log
    assert studio.td.project.saved == [str(studio.clone / "td" / "gesture_canvas.toe")]
    assert studio.check()["failures"] == []


@pytest.mark.parametrize("dat", ["claude_director", "gesture_exec"])
def test_dat_scripts_know_which_clone_they_came_from(studio, dat):
    """In a project that was never saved, project.folder is somewhere else."""
    studio.td.project.folder = "/Applications"
    studio.build()
    assert studio.op(dat).module.REPO == str(studio.clone)


def test_a_failed_build_is_not_saved(studio):
    shutil.rmtree(studio.plugin)
    assert not studio.build()
    assert studio.td.project.saved == []
    assert "load_mediapipe" in studio.log.splitlines()[-1]
    assert "MediaPipe.tox is missing" in studio.log


def test_a_missing_menu_choice_is_a_failed_step(studio, monkeypatch):
    """TouchDesigner ignores a menu choice it does not know, without a word."""
    monkeypatch.setitem(MENUS, "match", ["name"])
    assert not studio.build()
    assert "build_tracking" in studio.log.splitlines()[-1]


def test_a_build_that_could_not_be_saved_is_a_failed_build(studio):
    studio.td.project.save = lambda path: False
    assert not studio.build()


@pytest.mark.parametrize("brightness, failures", [(0.4, []), (0.0, ["render output shows a picture"])])
def test_checker_wants_a_picture(studio, brightness, failures):
    studio.build()
    studio.op("out_final").brightness = brightness
    assert studio.check()["failures"] == failures


FIST, RELAXED = hand(set()), hand({"ring_finger", "pinky"})
NO_HAND = [{}, dict.fromkeys(FIST, 0.0)]  # the plugin does one or the other


@pytest.mark.parametrize("no_hand", NO_HAND, ids=["no channels", "all zero"])
def test_the_scene_notices_the_hand_leaving(studio, no_hand):
    studio.build()
    studio.frames(FIST)
    assert (studio.op("scene_mode").text, studio.op("gesture_name").text) == ("burst", "fist")
    studio.frames(no_hand)
    assert studio.op("gesture_name").text == "none"


@pytest.mark.parametrize("between", [RELAXED, *NO_HAND], ids=["relaxed", "no channels", "all zero"])
def test_a_gesture_works_again_after_a_typed_mode(studio, between):
    studio.build()
    studio.frames(FIST)
    studio.op("scene_mode").text = "trails"  # what a typed command does
    studio.frames(between)
    studio.frames(FIST)
    assert studio.op("scene_mode").text == "burst"


def test_a_gesture_still_held_does_not_undo_a_typed_mode(studio):
    studio.build()
    studio.frames(FIST)
    studio.op("scene_mode").text = "trails"
    studio.frames(FIST, count=60)
    assert studio.op("scene_mode").text == "trails"


def test_the_network_logs_pinches_by_session(studio):
    studio.build()
    opened = studio.op("gesture_exec")
    assert opened.par.start.val  # so TouchDesigner calls onStart
    for pinches in (3, 2):
        opened.module.onStart()
        for _ in range(pinches):
            studio.pinch()
    log = next(session_log.SESSION_LOG_DIR.iterdir())
    assert session_log.compute_stats(log)["n_pinches"] == 2


def test_no_home_paths():
    """A path into someone's home folder works on one computer only."""
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, text=True)
    if listing.returncode != 0:
        pytest.skip("not a git checkout")
    home = "/" + "Users/"  # in two parts, so that this file passes
    files = [REPO_ROOT / name for name in listing.stdout.split("\0") if name]
    assert [str(f) for f in files if home in f.read_text(encoding="utf-8", errors="ignore")] == []

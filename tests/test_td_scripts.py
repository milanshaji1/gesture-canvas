"""The TouchDesigner scripts, run on the stand-in from fake_td.py.

This proves the scripts run anywhere and set what they should. How the scene
looks still takes TouchDesigner, a webcam and a person.
"""
import re
import shutil

import pytest
from fake_td import MENUS
from test_gestures import OPEN, PINCHED, hand, seen

from scenedirector import session_log


def test_builds_from_any_clone(studio):
    assert studio.build()
    assert "FAIL" not in studio.log
    assert studio.td.project.saved == [str(studio.clone / "td" / "gesture_canvas.toe")]
    assert studio.check()["failures"] == []


def test_a_rebuild_clears_out_what_older_builds_made(studio):
    replaced = {"aperture01", "pinch_on", "pinch_name"}
    for name in replaced:
        studio.scene.create("mathCHOP", name)
    studio.build()
    assert not replaced & {op.name for op in studio.scene.children}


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


@pytest.mark.parametrize("x", [0.05, 0.95])
@pytest.mark.parametrize("y", [0.05, 0.95])
def test_particles_use_scene_camera(studio, x, y):
    """With the hand in any corner, the sparks start where the circle is. Both
    are compared as offsets from the middle, in widths and heights of the frame."""
    studio.build()
    studio.op("pinch_pos").channels = {"px": x, "py": y}
    circle, sparks = studio.op("dot").par, studio.op("particles/particlesGpu").par
    camera = studio.op(sparks.Camera.val)
    assert camera is not None and camera.type == "cameraCOMP"
    assert (camera.par.projection.val, camera.par.orthoorigin.val) == ("ortho", "center")
    width = float(camera.par.orthowidth)
    height = width * 720 / 1280
    assert float(sparks.Tx) / width == pytest.approx(float(circle.centerx))
    assert float(sparks.Ty) / height == pytest.approx(float(circle.centery))
    assert not sparks.Displaybounds.val  # a wireframe box round everything


@pytest.mark.parametrize("size", [1, 0.25], ids=["near the camera", "four times as far"])
def test_pinch_raises_birth(studio, size):
    studio.build()
    sparks = studio.op("particles/particlesGpu").par
    resting = float(sparks.Birth)
    studio.frames(seen(OPEN, size))
    assert float(sparks.Birth) == resting
    studio.frames(seen(PINCHED, size))
    assert float(sparks.Birth) >= 10 * resting > 0
    # each spark leaves the middle of the ball it starts in, this fast
    assert all(float(getattr(sparks, f"Radius{axis}")) * float(getattr(sparks, f"Initial{axis}"))
               * float(sparks.Initialmagnitude) > 0 for axis in "xyz")


@pytest.mark.parametrize("no_hand", [{}, {"dx": 0}], ids=["no channels", "all zero"])
def test_no_sparks_without_a_hand(studio, no_hand):
    studio.build()
    studio.op("hand_on").channels = no_hand
    assert float(studio.op("particles/particlesGpu").par.Birth) == 0


def test_every_scene_param_drives_particles(studio):
    """Whatever a typed command changes has to show in the sparks."""
    studio.build()
    sparks = studio.op("particles/particlesGpu").par
    apply_params = studio.op("claude_director").module.apply_params
    before = float(sparks.Birth)
    apply_params({"color": [0.0, 0.3, 1.0]})
    assert [float(getattr(sparks, f"Color1{c}")) for c in "rgb"] == [0.0, 0.3, 1.0]
    assert sparks.Colortype.val == "constant"  # the only one that is just Color1
    assert sparks.Texture.val == "circle"  # the leaves are red, and would tint it
    apply_params({"speed": 3.0})
    assert float(sparks.Speed) == 3.0
    apply_params({"density": 1.0})
    assert float(sparks.Birth) == 2 * before
    apply_params({"mode": "burst"})
    assert float(sparks.Birth) == 6 * before


def test_the_pool_has_room_for_the_most_sparks(studio):
    """In a full pool, density and burst mode would make no difference."""
    studio.build()
    studio.frames(seen(PINCHED))
    studio.op("claude_director").module.apply_params({"density": 1.0, "mode": "burst"})
    sparks = studio.op("particles/particlesGpu").par
    alive = float(sparks.Birth) * 60 * float(sparks.Life)
    assert alive <= float(sparks.Maxparticles)


def test_every_operator_is_used(studio):
    """By a wire, or by name in the parameters or the script of another one."""
    studio.build()
    families = {op.name: [op, *op.children] for op in studio.scene.children}

    def uses(reader, name):
        text = reader.text + "".join(par.expr or repr(par.val) for par in reader.pars())
        return (any(wire.source in families[name] for wire in reader.inputConnectors)
                or re.search(rf"['\"/]{name}['\"/]", text))

    unused = {name for name in families if not any(
        uses(reader, name) for other in families if other != name for reader in families[other])}
    assert unused == {
        "gesture_exec", "pinch_log",  # TouchDesigner runs these
        "out_final",  # and shows this
        "pinch_pos2",  # the second hand, which only the zoom follows so far
    }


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
            studio.frames(seen(PINCHED))
            studio.frames(seen(OPEN))
    log = next(session_log.SESSION_LOG_DIR.iterdir())
    assert session_log.compute_stats(log)["n_pinches"] == 2

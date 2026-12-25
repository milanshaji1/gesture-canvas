"""Pinch scoring, on made-up hands whose score can be worked out by hand."""
import runpy

import pytest
import score_pinch
from score_pinch import Clip, choose_threshold, count_pinches, report


def clip(session, label, distances, camera_cm=50, pinches=0):
    return Clip(session, label, camera_cm, pinches, distances)


SESSION_A = [clip("a", "pinched", [0.02, 0.06]), clip("a", "open", [0.36, 0.45])]


def test_threshold_falls_in_the_gap():
    assert choose_threshold([0.02, 0.06], [0.36, 0.45]) == pytest.approx(0.21)


def test_threshold_has_the_fewest_frames_on_the_wrong_side():
    """One stray frame on each side; the gap between the rest is widest at 0.2."""
    pinched, opened = [0.05, 0.06, 0.07, 0.1, 0.5], [0.04, 0.3, 0.31, 0.32]
    assert choose_threshold(pinched, opened) == pytest.approx(0.2)


@pytest.mark.parametrize("on, count", [
    ([0, 1, 1, 0, 1, 0], 2),
    ([1, 1, 1], 1),  # already pinching when the clip starts
    ([0, 0], 0),
])
def test_a_pinch_is_counted_when_it_begins(on, count):
    assert count_pinches(on) == count


def test_report_scores_the_session_the_threshold_was_not_set_on():
    pinch, no_hand = [0.4, 0.05, 0.05, 0.4], None
    assert report([
        *SESSION_A,
        clip("b", "pinched", [0.05, 0.05, 0.05, 0.3]),
        clip("b", "open", [0.4, 0.4, 0.4, no_hand]),
        clip("b", "taps", [*pinch, *pinch, *pinch], pinches=3),
        clip("b", "pinched", [0.05, 0.05], camera_cm=150),
        clip("b", "open", [0.15, 0.4], camera_cm=150),  # looks smaller from here
        clip("b", "taps", [*pinch, no_hand, 0.4, 0.4], camera_cm=150, pinches=2),
    ]) == """\
threshold 0.210, set on session a and scored on session b

camera    held pinch: frames on    open hand: frames on    pinches made    counted
50 cm                    3 of 4                  0 of 3               3          3
150 cm                   2 of 2                  1 of 2               2          1
all                      5 of 6                  1 of 5               5          4

no hand in view, so left out: 0 held pinch and 1 open hand frames"""


@pytest.mark.parametrize("clips", [
    [], SESSION_A,
    [SESSION_A[0], clip("b", "pinched", [0.05])],  # no open hand to set it on
])
def test_too_little_to_score_is_an_error(clips):
    with pytest.raises(SystemExit, match="two sessions"):
        report(clips)


def test_the_trigger_scored_is_the_one_in_the_scene(studio):
    """That one takes fingertips closer than its floor for a hand that is gone."""
    scene = runpy.run_path(str(studio.clone / "td" / "build_network.py"))
    assert score_pinch.FLOOR == scene["PINCH_FLOOR"]
    tight = score_pinch.FLOOR / 2
    lines = report([
        *SESSION_A, clip("b", "pinched", [0.05, tight]),
        clip("b", "taps", [0.4, 0.05, tight, 0.05], pinches=1),
    ]).splitlines()
    assert lines[-3].split() == "all 1 of 2 0 of 0 1 2".split()


def test_a_recording_can_be_scored(studio):
    """From made-up hands at the webcam, through the CSV file, to the table."""
    def hand(distance):
        points = {"wrist": 0.9, "middle_finger_mcp": 0.7, "index_finger_tip": 0.5,
                  "thumb_tip": 0.5 + distance}
        return {f"h1:{point}:{axis}": y if axis == "y" else 0.5
                for point, y in points.items() for axis in "xy"}

    studio.build()
    record = runpy.run_path(str(studio.clone / "td" / "record_pinch.py"))["record"]
    hands = {"pinched": [hand(0.05)], "open": [hand(0.4), {}],
             "taps": [hand(0.05)] * 30 + [hand(0.4)] * 30}
    for session in "ab":
        for label, sequence in hands.items():
            record(session, label, camera_cm=50)
            frame = 0
            while studio.td.scheduled:
                studio.op("hand_tracking/h1/out1").channels = sequence[frame % len(sequence)]
                studio.td.scheduled.pop(0)()
                frame += 1
    assert report(score_pinch.load(studio.clone / "reports" / "pinch_recording.csv")) == """\
threshold 0.225, set on session a and scored on session b

camera    held pinch: frames on    open hand: frames on    pinches made    counted
50 cm                300 of 300                0 of 150              10         10
all                  300 of 300                0 of 150              10         10

no hand in view, so left out: 0 held pinch and 150 open hand frames"""

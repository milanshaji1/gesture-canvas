"""Pinch scoring, on made-up hands whose score can be worked out by hand."""
import runpy

import pytest
import score_pinch
from score_pinch import Clip, choose_threshold, count_pinches, report
from test_gestures import OPEN, PINCHED, seen


def clip(session, label, ratios, camera_cm=50, pinches=0):
    return Clip(session, label, camera_cm, pinches, ratios)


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
        clip("b", "open", [0.15, 0.4], camera_cm=150),
        clip("b", "taps", [*pinch, no_hand, 0.4, 0.4], camera_cm=150, pinches=2),
    ]) == """\
threshold 0.210 palms, set on session a and scored on session b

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


def test_a_recording_can_be_scored(studio):
    """From made-up hands at the webcam, through the CSV file, to the table. The
    same hands look a third of the size from three times as far away."""
    studio.build()
    record = runpy.run_path(str(studio.clone / "td" / "record_pinch.py"))["record"]
    for session, camera_cm in (("a", 50), ("a", 150), ("b", 50), ("b", 150)):
        pinched, opened = (seen(hand, size=50 / camera_cm) for hand in (PINCHED, OPEN))
        for label, sequence in {"pinched": [pinched], "open": [opened, {}],
                                "taps": [pinched] * 30 + [opened] * 30}.items():
            record(session, label, camera_cm)
            frame = 0
            while studio.td.scheduled:
                studio.op("hand_tracking/h1/out1").channels = sequence[frame % len(sequence)]
                studio.td.scheduled.pop(0)()
                frame += 1
    assert report(score_pinch.load(studio.clone / "reports" / "pinch_recording.csv")) == """\
threshold 0.747 palms, set on session a and scored on session b

camera    held pinch: frames on    open hand: frames on    pinches made    counted
50 cm                300 of 300                0 of 150              10         10
150 cm               300 of 300                0 of 150              10         10
all                  600 of 600                0 of 300              20         20

no hand in view, so left out: 0 held pinch and 300 open hand frames"""

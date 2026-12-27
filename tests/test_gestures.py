"""Gesture classifier tests on synthetic hands with known geometry.

Hands are built programmatically: wrist at a point, each finger either
extended (tip far from wrist) or curled (tip folded back near the wrist).
The same classify() that runs live in TouchDesigner is under test here.
"""
import cmath
import math

import pytest

from scenedirector.gestures import (
    FINGERS,
    GestureStabilizer,
    classify,
    finger_extended,
    hand_present,
    is_pinch,
    pinch_ratio,
)

WRIST = (0.5, 0.8)  # image space: y grows downward, fingers point up


def synthetic_hand(extended: set[str], prefix: str = 'h1') -> dict:
    """Build a landmark dict; fingers in `extended` reach up, others curl."""
    lm = {f'{prefix}:wrist:x': WRIST[0], f'{prefix}:wrist:y': WRIST[1]}
    xs = {'index_finger': 0.42, 'middle_finger': 0.47,
          'ring_finger': 0.53, 'pinky': 0.58}
    for finger, x in xs.items():
        pip_y = WRIST[1] - 0.15                     # PIP joint above wrist
        tip_y = WRIST[1] - 0.32 if finger in extended else WRIST[1] - 0.10
        lm[f'{prefix}:{finger.replace("_finger", "_finger_")}pip:x'] = x
        lm[f'{prefix}:{finger.replace("_finger", "_finger_")}pip:y'] = pip_y
        lm[f'{prefix}:{finger.replace("_finger", "_finger_")}tip:x'] = x
        lm[f'{prefix}:{finger.replace("_finger", "_finger_")}tip:y'] = tip_y
    return lm


def _fix_names(lm: dict) -> dict:
    """synthetic_hand builds 'index_finger_pip' style names for fingers and
    'pinkypip' for pinky - normalise to the real channel names."""
    out = {}
    for k, v in lm.items():
        out[k.replace('pinkypip', 'pinky_pip').replace('pinkytip', 'pinky_tip')] = v
    return out


def hand(extended: set[str]) -> dict:
    return _fix_names(synthetic_hand(extended))


def test_open_palm():
    assert classify(hand({'index_finger', 'middle_finger',
                          'ring_finger', 'pinky'})) == 'open_palm'


def test_fist():
    assert classify(hand(set())) == 'fist'


def test_point():
    assert classify(hand({'index_finger'})) == 'point'


def test_peace():
    assert classify(hand({'index_finger', 'middle_finger'})) == 'peace'


def test_odd_combo_is_unknown():
    # ring+pinky only: no named gesture should fire
    assert classify(hand({'ring_finger', 'pinky'})) == 'unknown'


def test_no_hand_when_zeroed():
    lm = {k: 0.0 for k in hand(set())}
    assert classify(lm) == 'no_hand'
    assert not hand_present(lm)


def test_no_hand_when_channels_missing():
    assert classify({}) == 'no_hand'


def test_finger_extension_geometry():
    lm = hand({'index_finger'})
    assert finger_extended(lm, 'index_finger')
    assert not finger_extended(lm, 'middle_finger')


def test_second_hand_prefix():
    lm = _fix_names(synthetic_hand({'index_finger'}, prefix='h2'))
    assert classify(lm, prefix='h2') == 'point'


OPEN = {'wrist': (0.5, 0.9), 'middle_finger_mcp': (0.5, 0.6),
        'thumb_tip': (0.3, 0.6), 'index_finger_tip': (0.45, 0.3)}
PINCHED = {**OPEN, 'thumb_tip': (0.42, 0.55), 'index_finger_tip': (0.44, 0.52)}


def seen(points: dict, size: float = 1, degrees: float = 0) -> dict:
    """The landmarks of a hand that is further away (at size 0.5, twice as far)
    or turned. Both happen in the real picture, which is 16 wide and 9 high."""
    lm = {}
    for name, (x, y) in points.items():
        spot = complex((x - 0.5) * 16 / 9, y - 0.5) * cmath.rect(size, math.radians(degrees))
        lm[f'h1:{name}:x'], lm[f'h1:{name}:y'] = 0.5 + spot.real * 9 / 16, 0.5 + spot.imag
    return lm


@pytest.mark.parametrize('degrees', [0, 90])
@pytest.mark.parametrize('size', [1, 0.5, 0.25])
def test_pinch_is_scale_invariant(size, degrees):
    """How far away the hand is, and which way up, makes no difference."""
    assert not is_pinch(pinch_ratio(seen(OPEN, size, degrees)))
    assert is_pinch(pinch_ratio(seen(PINCHED, size, degrees)))
    assert pinch_ratio(seen(OPEN, size, degrees)) == pytest.approx(pinch_ratio(seen(OPEN)))


def test_fingertips_that_touch_are_a_pinch():
    assert is_pinch(pinch_ratio(seen({**PINCHED, 'thumb_tip': PINCHED['index_finger_tip']})))


@pytest.mark.parametrize('landmarks', [
    {}, dict.fromkeys(seen(PINCHED), 0.0), hand({'index_finger'}),
], ids=['no channels', 'all zero', 'no thumb'])
def test_no_pinch_without_the_landmarks(landmarks):
    assert not is_pinch(pinch_ratio(landmarks))


class TestStabilizer:
    def test_fires_only_after_hold(self):
        s = GestureStabilizer(hold_frames=3)
        assert s.update('fist') is None
        assert s.update('fist') is None
        assert s.update('fist') == 'fist'          # fires exactly once
        assert s.update('fist') is None            # no refire while held

    def test_flicker_never_fires(self):
        s = GestureStabilizer(hold_frames=3)
        for raw in ['fist', 'open_palm', 'fist', 'unknown', 'fist', 'peace']:
            assert s.update(raw) is None

    def test_transitions_between_gestures(self):
        s = GestureStabilizer(hold_frames=2)
        s.update('fist'); s.update('fist')
        assert s.stable == 'fist'
        assert s.update('open_palm') is None
        assert s.update('open_palm') == 'open_palm'
        assert s.stable == 'open_palm'

    def test_gesture_refires_after_hand_leaves(self):
        """Fist, a typed command changes the mode, the hand comes back: the
        second fist is a new gesture, not the old one still held."""
        s = GestureStabilizer(hold_frames=3)
        fist, away = ['fist'] * 3, ['no_hand'] * 3
        assert [s.update(raw) for raw in fist + away + fist].count('fist') == 2

    def test_a_dropped_frame_is_not_the_hand_leaving(self):
        s = GestureStabilizer(hold_frames=3)
        frames = ['fist'] * 3 + ['no_hand'] * 2 + ['fist'] * 3
        assert [s.update(raw) for raw in frames].count('fist') == 1

    def test_unknown_resets_streak(self):
        s = GestureStabilizer(hold_frames=3)
        s.update('peace'); s.update('peace')
        s.update('unknown')                         # reset
        s.update('peace'); s.update('peace')
        assert s.update('peace') == 'peace'         # needed a fresh streak


@pytest.mark.parametrize('extended,expected', [
    ({'index_finger', 'middle_finger', 'ring_finger', 'pinky'}, 'open_palm'),
    (set(), 'fist'),
    ({'index_finger'}, 'point'),
    ({'index_finger', 'middle_finger'}, 'peace'),
    ({'middle_finger'}, 'unknown'),
    ({'index_finger', 'pinky'}, 'unknown'),
])
def test_classification_table(extended, expected):
    assert classify(hand(extended)) == expected

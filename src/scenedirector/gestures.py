"""Landmark-geometry gesture classifier.

Classifies a single hand's MediaPipe landmarks into a named gesture using
plain geometry - no model, no network, fully unit-testable. The TouchDesigner
side feeds it the 21-landmark channel dict each frame; the classifier is
deliberately independent of TD so the exact logic that runs live is the
logic under test.

Landmarks arrive normalised to image space (0..1, y down), named
'<prefix>:<landmark>:<axis>' e.g. 'h1:index_finger_tip:x'.

Gestures:
    open_palm   all four fingers extended
    fist        no fingers extended
    point       index only
    peace       index + middle only
    unknown     anything else (hand present but no clean match)
    no_hand     landmarks absent/zeroed

A pinch is measured apart from these, by pinch_ratio, and any of them can come
with one.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

FINGERS = {
    'index_finger': ('index_finger_tip', 'index_finger_pip'),
    'middle_finger': ('middle_finger_tip', 'middle_finger_pip'),
    'ring_finger': ('ring_finger_tip', 'ring_finger_pip'),
    'pinky': ('pinky_tip', 'pinky_pip'),
}

# A finger counts as extended when its tip is this much further from the
# wrist than its PIP joint. Curled fingers fold the tip back toward (often
# past) the wrist, so the margin mostly guards against tracking jitter.
EXTENDED_MARGIN = 1.15

# Thumb and fingertip are pinched when they are closer than this many palms.
# It is a starting value, not a measured one. scripts/score_pinch.py sets it
# from a recording.
PINCH_BELOW = 0.4


def _dist(landmarks: dict, prefix: str, a: str, b: str, aspect: float = 1.0) -> float:
    return math.hypot(
        (landmarks[f'{prefix}:{a}:x'] - landmarks[f'{prefix}:{b}:x']) * aspect,
        landmarks[f'{prefix}:{a}:y'] - landmarks[f'{prefix}:{b}:y'],
    )


def hand_present(landmarks: dict, prefix: str = 'h1') -> bool:
    """The plugin zeroes every channel when tracking drops."""
    try:
        return (abs(landmarks[f'{prefix}:wrist:x'])
                + abs(landmarks[f'{prefix}:wrist:y'])) > 1e-4
    except KeyError:
        return False


def pinch_ratio(landmarks: dict, prefix: str = 'h1') -> float | None:
    """The gap between thumb tip and index fingertip, in palms (wrist to middle
    knuckle). Further from the camera both look smaller, and the ratio stays the
    same. None if there is no hand to measure."""
    if not hand_present(landmarks, prefix):
        return None
    try:
        # x runs over the 16 of a 16:9 picture and y over the 9
        gap, palm = (_dist(landmarks, prefix, a, b, aspect=16 / 9) for a, b in (
            ('thumb_tip', 'index_finger_tip'), ('wrist', 'middle_finger_mcp')))
        return gap / palm
    except (KeyError, ZeroDivisionError):
        return None


def is_pinch(ratio: float | None, below: float = PINCH_BELOW) -> bool:
    return ratio is not None and ratio < below


def finger_extended(landmarks: dict, finger: str, prefix: str = 'h1') -> bool:
    tip, pip = FINGERS[finger]
    return (_dist(landmarks, prefix, tip, 'wrist')
            > _dist(landmarks, prefix, pip, 'wrist') * EXTENDED_MARGIN)


def classify(landmarks: dict, prefix: str = 'h1') -> str:
    """Classify one hand's landmarks into a gesture name."""
    if not hand_present(landmarks, prefix):
        return 'no_hand'
    try:
        ext = {f: finger_extended(landmarks, f, prefix) for f in FINGERS}
    except KeyError:
        return 'no_hand'
    n = sum(ext.values())
    if n == 4:
        return 'open_palm'
    if n == 0:
        return 'fist'
    if n == 1 and ext['index_finger']:
        return 'point'
    if n == 2 and ext['index_finger'] and ext['middle_finger']:
        return 'peace'
    return 'unknown'


@dataclass
class GestureStabilizer:
    """Debounce raw per-frame classifications into stable gesture events.

    A gesture only 'fires' after being seen for `hold_frames` consecutive
    frames, and refires only when the stable gesture changes - so tracking
    flicker never spams mode changes. Transitional states (unknown/no_hand)
    never fire; they reset the streak. Once the hand has been gone for
    `hold_frames` frames the stable gesture is forgotten, so making the same
    one again counts as new.
    """

    hold_frames: int = 12  # ~0.2s at 60fps
    _candidate: str = field(default='', repr=False)
    _streak: int = field(default=0, repr=False)
    stable: str = ''

    def update(self, raw: str) -> str | None:
        """Feed one frame's classification; returns the gesture name when a
        new stable gesture fires, else None."""
        if raw == 'unknown':
            self._candidate, self._streak = '', 0
            return None
        if raw != self._candidate:
            self._candidate, self._streak = raw, 1
            return None
        self._streak += 1
        if self._streak == self.hold_frames and raw == 'no_hand':
            self.stable = ''
        elif self._streak == self.hold_frames and raw != self.stable:
            self.stable = raw
            return raw
        return None

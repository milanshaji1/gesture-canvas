"""Score the pinch trigger on recorded hands.

    python scripts/score_pinch.py

The threshold is set on the first session in the recording and scored on the
rest, so it is never scored on the frames it was chosen from. Frames with no
hand in view are left out and counted: the trigger cannot fire on them, so
they say nothing about how good it is.

td/record_pinch.py makes the recording. The steps are in section 8 of
docs/TOUCHDESIGNER_BUILD_GUIDE.md.
"""
from __future__ import annotations

import csv
import math
import sys
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

RECORDING = Path(__file__).resolve().parents[1] / "reports" / "pinch_recording.csv"

# PINCH_FLOOR in td/build_network.py. The scene takes fingertips closer than
# this for a hand that is gone, so a very tight pinch does not count there.
FLOOR = 0.005


@dataclass
class Clip:
    session: str
    label: str  # "pinched" or "open" for the whole clip, or "taps"
    camera_cm: int
    pinches: int  # separate pinches made
    distances: list[float | None] = field(default_factory=list)  # None: no hand


def load(path: Path) -> list[Clip]:
    clips: dict[tuple, Clip] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = row["session"], row["clip"], row["label"], row["camera_cm"]
            if key not in clips:
                clips[key] = Clip(
                    row["session"], row["label"], int(row["camera_cm"]), int(row["pinches"]))
            clips[key].distances.append(pinch_distance(row))
    return list(clips.values())


def pinch_distance(row: dict) -> float | None:
    """Thumb tip to index fingertip, as the trigger in the scene measures it."""
    if float(row["wrist:x"]) == float(row["wrist:y"]) == 0:
        return None
    return math.hypot(float(row["thumb_tip:x"]) - float(row["index_finger_tip:x"]),
                      float(row["thumb_tip:y"]) - float(row["index_finger_tip:y"]))


def choose_threshold(pinched: list[float], opened: list[float]) -> float:
    """The cut with the fewest frames on the wrong side of it. If several are
    equally good, the middle of the widest gap."""
    pinched, opened = sorted(pinched), sorted(opened)
    values = sorted({*pinched, *opened})

    def badness(gap):
        low, high = gap
        wrong = len(pinched) - bisect_right(pinched, low) + bisect_right(opened, low)
        return wrong, low - high

    return sum(min(zip(values, values[1:]), key=badness)) / 2


def count_pinches(on: list[bool]) -> int:
    """Times the trigger went on, as the scene and the session log count them."""
    return sum(now and not before for before, now in zip([False, *on], on))


def report(clips: list[Clip]) -> str:
    def frames(clips, label):
        return [d for c in clips if c.label == label for d in c.distances if d is not None]

    def without_hand(label):
        return sum(d is None for c in scored if c.label == label for d in c.distances)

    first = clips[0].session if clips else ""
    pinched, opened = (frames([c for c in clips if c.session == first], label)
                       for label in ("pinched", "open"))
    scored = [c for c in clips if c.session != first]
    if not (pinched and opened and scored):
        raise SystemExit("this takes two sessions: one to set the threshold on, with a "
                         "pinched and an open clip, and one to score")
    threshold = choose_threshold(pinched, opened)

    def is_on(distance):
        return distance is not None and FLOOR <= distance <= threshold

    def line(name, clips):
        def frames_on(label):
            distances = frames(clips, label)
            return f"{sum(map(is_on, distances))} of {len(distances)}"

        taps = [c for c in clips if c.label == "taps"]
        counted = sum(count_pinches([is_on(d) for d in c.distances]) for c in taps)
        return (f"{name:<7}{frames_on('pinched'):>24}{frames_on('open'):>24}"
                f"{sum(c.pinches for c in taps):>16}{counted:>11}")

    return "\n".join([
        f"threshold {threshold:.3f}, set on session {first} and scored on session "
        f"{', '.join(dict.fromkeys(c.session for c in scored))}",
        "",
        "camera    held pinch: frames on    open hand: frames on    pinches made    counted",
        *(line(f"{cm} cm", [c for c in scored if c.camera_cm == cm])
          for cm in sorted({c.camera_cm for c in scored})),
        line("all", scored),
        "",
        f"no hand in view, so left out: {without_hand('pinched')} held pinch "
        f"and {without_hand('open')} open hand frames",
    ])


if __name__ == "__main__":
    if not RECORDING.exists():
        sys.exit("reports/pinch_recording.csv does not exist yet. Section 8 of "
                 "docs/TOUCHDESIGNER_BUILD_GUIDE.md says how to make it.")
    print(report(load(RECORDING)))

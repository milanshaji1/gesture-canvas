# Records hands to reports/pinch_recording.csv, for scripts/score_pinch.py to
# measure the pinch trigger with. Coordinates only, no pictures.
#
# Run inside TD with the built scene open and the hand skeleton showing:
#
#   import runpy
#   record = runpy.run_path('<your clone>/td/record_pinch.py')['record']
#   record('a', 'pinched', camera_cm=50)
#
# docs/TOUCHDESIGNER_BUILD_GUIDE.md section 8 lists the clips to record.

import csv
import time
from pathlib import Path

from td import *  # noqa: F401,F403

RECORDING = Path(__file__).resolve().parents[1] / 'reports' / 'pinch_recording.csv'
HANDS = '/project1/hand_tracking/h1/out1'
COLUMNS = [f'{point}:{axis}' for axis in 'xy'
           for point in ('thumb_tip', 'index_finger_tip', 'wrist', 'middle_finger_mcp')]

CLIPS = {  # label: separate pinches, frames, what to do
    'pinched': (1, 300, 'hold thumb and finger together the whole time'),
    'open': (0, 300, 'keep the hand open the whole time'),
    'taps': (10, 600, 'pinch and let go 10 times'),
}


def record(session, label, camera_cm):
    """Record one clip, after 180 frames (3 seconds at 60 a second) to get
    ready."""
    pinches, frames, what_to_do = CLIPS[label]
    hands = op(HANDS)
    if hands is None:
        raise RuntimeError(f'{HANDS} is missing: build the scene first')
    clip = time.strftime('%Y-%m-%d %H:%M:%S')
    rows = []

    def next_frame():
        hand = {c.name: float(c) for c in hands.chans()}  # none, or all 0, with no hand
        rows.append([session, clip, label, pinches, camera_cm,
                     *(round(hand.get(f'h1:{name}', 0.0), 5) for name in COLUMNS)])
        if len(rows) < frames:
            run(next_frame, delayFrames=1)
            return
        is_new = not RECORDING.exists()
        with open(RECORDING, 'a', newline='', encoding='utf-8') as f:
            out = csv.writer(f)
            if is_new:
                out.writerow(['session', 'clip', 'label', 'pinches', 'camera_cm', *COLUMNS])
            out.writerows(rows)
        print(f'saved clip {clip}: {label}, {camera_cm} cm, {frames} frames')

    print(f'in 3 seconds: {what_to_do}')
    run(next_frame, delayFrames=180)

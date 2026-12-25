# Loaded into the `gesture_exec` Execute DAT by td/build_network.py.
# Runs once per frame: classifies hand 1's landmarks with the unit-tested
# scenedirector.gestures classifier, debounces via GestureStabilizer, and on
# a stable gesture change switches the scene mode:
#
#   open_palm -> calm     fist -> burst     peace -> trails
#
# NOTE: TouchDesigner caches imports - after editing scenedirector/gestures.py
# either restart TD or `importlib.reload(scenedirector.gestures)` in the
# Textport.

import sys
from pathlib import Path

REPO = str(Path(project.folder).parent)
if REPO + '/src' not in sys.path:
    sys.path.insert(0, REPO + '/src')

from scenedirector.gestures import GestureStabilizer, classify  # noqa: E402

HANDS = '/project1/hand_tracking/h1/out1'
MODE_FOR = {'open_palm': 'calm', 'fist': 'burst', 'peace': 'trails'}

_stab = GestureStabilizer(hold_frames=12)  # ~0.2s at 60fps
_shown = None


def onFrameStart(frame):
    global _shown
    src = op(HANDS)
    if src is None or src.numChans < 60:
        return
    landmarks = {c.name: float(c) for c in src.chans()}
    fired = _stab.update(classify(landmarks))

    label = _stab.stable or 'none'
    if label != _shown:                      # write the HUD DAT only on change
        op('/project1/gesture_name').text = label
        _shown = label

    if fired and fired in MODE_FOR:
        op('/project1/scene_mode').text = MODE_FOR[fired]
        try:
            from scenedirector import session_log
            session_log.log_event('gesture', name=fired, mode=MODE_FOR[fired])
        except Exception:
            pass                             # logging must never break the frame
    return

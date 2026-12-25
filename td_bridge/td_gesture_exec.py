# Loaded into the `gesture_exec` Execute DAT by td/build_network.py.
# Runs once per frame: classifies hand 1's landmarks with the unit-tested
# scenedirector.gestures classifier, debounces via GestureStabilizer, and on
# a stable gesture change switches the scene mode:
#
#   open_palm -> calm     fist -> burst     peace -> trails
#
# It also keeps `pinch` in gesture_state at 1 while thumb and index finger are
# together. Opening the project starts a new session in the log.
#
# NOTE: TouchDesigner caches imports - after editing scenedirector/gestures.py
# either restart TD or `importlib.reload(scenedirector.gestures)` in the
# Textport.

import sys
from pathlib import Path

REPO = str(Path(project.folder).parent)
if REPO + '/src' not in sys.path:
    sys.path.insert(0, REPO + '/src')

from scenedirector import session_log  # noqa: E402
from scenedirector.gestures import (  # noqa: E402
    GestureStabilizer, classify, is_pinch, pinch_ratio)

HANDS = '/project1/hand_tracking/h1/out1'
PINCH = '/project1/gesture_state'
MODE = '/project1/scene_mode'
MODE_FOR = {'open_palm': 'calm', 'fist': 'burst', 'peace': 'trails'}

_stab = GestureStabilizer(hold_frames=12)  # ~0.2s at 60fps
_shown = None


def onStart():
    session_log.start_session()


def onFrameStart(frame):
    global _shown
    mode = op(MODE).text.strip()
    if MODE_FOR.get(_stab.stable, mode) != mode:
        _stab.stable = ''                    # a typed command changed the mode,
                                             # so the same gesture is new again
    src = op(HANDS)
    landmarks = {c.name: float(c) for c in src.chans()} if src is not None else {}
    op(PINCH).par.value0 = int(is_pinch(pinch_ratio(landmarks)))
    fired = _stab.update(classify(landmarks))

    label = _stab.stable or 'none'
    if label != _shown:                      # write the HUD DAT only on change
        op('/project1/gesture_name').text = label
        _shown = label

    if fired and fired in MODE_FOR:
        op(MODE).text = MODE_FOR[fired]
        try:
            session_log.log_event('gesture', name=fired, mode=MODE_FOR[fired])
        except OSError:
            pass                             # logging must never break the frame
    return

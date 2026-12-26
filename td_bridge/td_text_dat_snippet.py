# The `claude_director` Text DAT. td/build_network.py loads it and writes the
# path of your clone into the REPO line. To paste it in by hand instead, save
# the project inside td/ first (docs/TOUCHDESIGNER_BUILD_GUIDE.md section 6).
#
# All Claude calling, validation, and logging lives in the scenedirector
# package, which is imported from this repo - keep this file thin.
#
# The network needs two "scene state" operators the rest of your patch reads:
#   /project1/scene_params : Constant CHOP, channels r g b speed density
#   /project1/scene_mode   : Text DAT holding the mode string
#
# and a third that applies Claude's answer when it comes:
#   /project1/director_poll : Execute DAT, calls poll() at the start of a frame
#
# Test from the Textport (Alt+T):
#   op('claude_director').module.run_directive("make it blue and slow")

import queue
import sys
import threading
from pathlib import Path

REPO = str(Path(project.folder).parent)
if REPO + "/src" not in sys.path:
    sys.path.insert(0, REPO + "/src")

from scenedirector import director, session_log  # noqa: E402

PARAMS_OP = "/project1/scene_params"
MODE_OP = "/project1/scene_mode"

_answers = queue.Queue()
_waiting_for = None  # the phrase Claude is working on


def get_current() -> dict:
    p = op(PARAMS_OP).par
    return {
        "color": [p.value0.eval(), p.value1.eval(), p.value2.eval()],
        "speed": p.value3.eval(),
        "density": p.value4.eval(),
        "mode": op(MODE_OP).text.strip() or "calm",
    }


def apply_params(params: dict) -> None:
    p = op(PARAMS_OP).par
    if "color" in params:
        p.value0, p.value1, p.value2 = params["color"]
    if "speed" in params:
        p.value3 = params["speed"]
    if "density" in params:
        p.value4 = params["density"]
    if "mode" in params:
        op(MODE_OP).text = params["mode"]


def run_directive(text: str) -> None:
    """Ask Claude in the background, so that the scene keeps moving."""
    global _waiting_for
    if _waiting_for is not None:
        print(f"still waiting for the answer to: {_waiting_for}")
        return
    _waiting_for = text
    # Only the main thread may use operators, so read the scene before leaving it.
    threading.Thread(
        target=_ask, args=(text, get_current()), name="claude", daemon=True
    ).start()


def _ask(text: str, current: dict) -> None:
    try:
        _answers.put(director.direct(text, current=current))
    except Exception as error:
        _answers.put(error)


def poll() -> None:
    """Apply Claude's answer if it is here. Runs once per frame."""
    global _waiting_for
    try:
        result = _answers.get_nowait()
    except queue.Empty:
        return
    text, _waiting_for = _waiting_for, None
    if isinstance(result, Exception):
        raise result
    if result.ok:
        apply_params(result.params)
        cost = result.usage["cost_usd"]
        print(f"applied: {result.params}  ({result.usage['latency_s']}s, "
              f"{'cost unknown' if cost is None else f'${cost}'})")
    elif result.refused:
        print(f"refused: {result.error}")
    elif result.api_error:
        print(f"no answer (nothing applied): {result.error}")
    else:
        print(f"REJECTED (nothing applied): {result.error}")
    session_log.log_event(
        "command", text=text, applied=result.ok, refused=result.refused,
        api_error=result.api_error, error=result.error,
    )


def log_pinch() -> None:
    # Called by the pinch_log CHOP Execute DAT each time a pinch begins.
    session_log.log_event("pinch")

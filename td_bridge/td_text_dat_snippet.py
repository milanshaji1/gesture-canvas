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
# Test from the Textport (Alt+T):
#   op('claude_director').module.run_directive("make it blue and slow")

import sys
from pathlib import Path

REPO = str(Path(project.folder).parent)
if REPO + "/src" not in sys.path:
    sys.path.insert(0, REPO + "/src")

from scenedirector import director, session_log  # noqa: E402

PARAMS_OP = "/project1/scene_params"
MODE_OP = "/project1/scene_mode"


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
    result = director.direct(text, current=get_current())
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
    # Call from a CHOP Execute DAT's onOffToOn when the pinch channel fires.
    session_log.log_event("pinch")

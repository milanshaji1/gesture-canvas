# Programmatic construction of the gesture_canvas TouchDesigner network.
#
# The saved .toe is a build artifact; THIS FILE is the source of truth.
# Run inside TouchDesigner (Textport, or any script execution path):
#
#   exec(open('/Users/milanshaji/Resume Projects/gesture-canvas/td/build_network.py').read())
#   build_all()          # constructs everything, then run verify_network.py
#
# Every step appends to td/build_log.txt so progress and errors can be read
# from outside TD. The build is idempotent: existing ops are replaced, the
# (heavy) MediaPipe plugin is reused if already loaded.
#
# Network overview (all inside /project1):
#
#   TRACKING   MediaPipe + hand_tracking  third-party plugin (webcam -> landmarks)
#              sel_index, sel_thumb       fingertip x,y (path-based selects)
#              pinch_delta -> pinch_dist  thumb-index distance
#              pinch_on -> pinch_name     calibrated pinch trigger -> gesture_state
#              pinch_mid -> pinch_pos     pinch midpoint 'px','py' (circle anchor)
#              dist_clamp -> circle_size  hand aperture -> circle radius
#              hand_on                    1 while a hand is tracked, else 0
#   STATE      scene_params, scene_mode   the language director writes here
#              claude_director            Text DAT holding td_bridge snippet
#              calib                      position calibration (offset + scale)
#   RENDER     dot -> fb/decay/swirl/comp circle + feedback trails
#              cam_bg -> comp_final       composited over the dimmed live webcam
#              out_final                  final output

import traceback
from pathlib import Path

# Operator-type globals (circleTOP, constantCHOP, ...) exist in the Textport
# but NOT in stripped exec contexts (remote scripting) - import explicitly so
# this file runs identically in both.
from td import *  # noqa: F401,F403

REPO = Path('/Users/milanshaji/Resume Projects/gesture-canvas')
LOG_PATH = REPO / 'td' / 'build_log.txt'
PLUGIN_DIR = REPO / 'td' / 'plugins' / 'release' / 'toxes'
TOE_PATH = REPO / 'td' / 'gesture_canvas.toe'

# --- tracking constants -----------------------------------------------------
HANDS_CHOP = '/project1/hand_tracking/h1/out1'
INDEX_TIP = 'h1:index_finger_tip'
THUMB_TIP = 'h1:thumb_tip'

# Pinch calibration, measured 2026-07-05 from 1,847 recorded frames:
# pinch cluster 0.017-0.06, open-hand cluster 0.36-0.45. Validated 531/531
# pinch frames trigger, 0/805 open, 0/4598 no-hand. The floor rejects the
# no-hand case (landmarks read exactly 0.0 -> distance 0).
PINCH_FLOOR, PINCH_THRESH = 0.005, 0.11

# Circle size mapping: clamp hand aperture to [pinched, open], remap to radius.
DIST_SPAN = (0.02, 0.40)
SIZE_SPAN = (0.015, 0.06)

# Superseded ops from earlier iterations, removed on every build.
LEGACY = ('hand_default', 'hand_pos', 'gesture_default', 'sel_hand',
          'remap_hand', 'meas', 'pinch_trail', 'cal_exec')

P = op('/project1')


def log(msg):
    print(msg)
    with open(LOG_PATH, 'a') as f:
        f.write(str(msg) + '\n')


def logged(fn):
    def wrapper(*args, **kwargs):
        log(f'--- {fn.__name__} ---')
        try:
            result = fn(*args, **kwargs)
            log(f'OK  {fn.__name__}')
            return result
        except Exception:
            log(f'FAIL {fn.__name__}\n{traceback.format_exc()}')
    return wrapper


def mk(optype, name, x=0, y=0):
    """Create (or replace) an operator at a tidy network position."""
    existing = P.op(name)
    if existing:
        existing.destroy()
    node = P.create(optype, name)
    node.nodeX, node.nodeY = x, y
    return node


@logged
def build_state():
    """Scene state: the interface the language director writes into."""
    params = mk(constantCHOP, 'scene_params', x=-600, y=400)
    for i, (name, value) in enumerate(
        [('r', 1.0), ('g', 1.0), ('b', 1.0), ('speed', 1.0), ('density', 0.5)]
    ):
        setattr(params.par, f'name{i}', name)
        setattr(params.par, f'value{i}', value)

    mode = mk(textDAT, 'scene_mode', x=-600, y=300)
    mode.text = 'calm'

    director = mk(textDAT, 'claude_director', x=-600, y=200)
    director.text = (REPO / 'td_bridge' / 'td_text_dat_snippet.py').read_text()

    # dot_center = offset + scale * (pinch_pos - center); tune while watching
    # the composited output, then bake the values here
    calib = mk(constantCHOP, 'calib', x=-600, y=100)
    for i, (name, value) in enumerate(
        [('xscale', 1.0), ('xoffset', 0.0), ('yscale', 1.0), ('yoffset', 0.0)]
    ):
        setattr(calib.par, f'name{i}', name)
        setattr(calib.par, f'value{i}', value)


@logged
def load_mediapipe(force=False):
    """Load the hand-tracking plugin. Reused if present (it boots a browser
    process and takes ~20s, so rebuilds skip it unless force=True)."""
    if P.op('MediaPipe') and P.op('hand_tracking') and not force:
        log('MediaPipe already loaded - skipping (force=True to reload)')
        return
    for name in ('MediaPipe', 'hand_tracking'):
        if P.op(name):
            P.op(name).destroy()
    mp = P.loadTox(str(PLUGIN_DIR / 'MediaPipe.tox'))
    mp.name, mp.nodeX, mp.nodeY = 'MediaPipe', -1150, 100
    hands = P.loadTox(str(PLUGIN_DIR / 'hand_tracking.tox'))
    hands.name, hands.nodeX, hands.nodeY = 'hand_tracking', -1150, -100

    # enable only the hand/gesture model; the others cost GPU for nothing here
    toggles = {
        'Detectgestures': 1, 'Detectfacelandmarks': 0, 'Detectposes': 0,
        'Detectobjects': 0, 'Detectfaces': 0, 'Detectimages': 0,
        'Detectimageembeddings': 0, 'Detectsegments': 0, 'Showoverlays': 1,
    }
    for parname, val in toggles.items():
        if hasattr(mp.par, parname):
            setattr(mp.par, parname, val)

    # hand_tracking's single input is an inDAT; it must be fed by MediaPipe's
    # `hands` outDAT specifically - connector types must match (index 0 is a
    # CHOP), so find the right connector by its internal op
    hands_conn = next(
        c for c in mp.outputConnectors
        if getattr(c, 'outOP', None) is not None and c.outOP.name == 'hands'
    )
    hands_conn.connect(hands.inputConnectors[0])
    log('wired MediaPipe hands DAT -> hand_tracking in1')


@logged
def set_webcam(prefer='FaceTime'):
    par = P.op('MediaPipe').par.Webcam
    names, labels = list(par.menuNames), list(par.menuLabels)
    pick = next((n for n, l in zip(names, labels) if prefer.lower() in l.lower()),
                names[0] if names else None)
    if pick is None:
        log('no webcam devices found')
        return
    par.val = pick
    log(f'webcam set to {pick!r}')


@logged
def build_tracking():
    """Landmarks -> pinch trigger, pinch midpoint, circle size, hand presence.
    Pure CHOPs throughout: nothing to silently fail at cook time.

    NOTE: TD wires only connect siblings - reaching into hand_tracking/h1/
    must use the Select CHOP's path-based `chop` parameter, not an input
    wire (a cross-COMP connect fails silently). Menu tokens are build-
    verified: an invalid token (e.g. 'subtract' for 'sub') is IGNORED
    silently, leaving the default."""
    sel_i = mk(selectCHOP, 'sel_index', x=-950, y=40)
    sel_i.par.chop = HANDS_CHOP
    sel_i.par.channames = f'{INDEX_TIP}:x {INDEX_TIP}:y'
    sel_i.par.renameto = 'dx dy'
    sel_t = mk(selectCHOP, 'sel_thumb', x=-950, y=-40)
    sel_t.par.chop = HANDS_CHOP
    sel_t.par.channames = f'{THUMB_TIP}:x {THUMB_TIP}:y'
    sel_t.par.renameto = 'dx dy'

    # thumb-index distance -> calibrated pinch trigger ('pinch' in gesture_state)
    sub = mk(mathCHOP, 'pinch_delta', x=-820, y=-40)
    sub.inputConnectors[0].connect(sel_i)
    sub.inputConnectors[1].connect(sel_t)
    sub.par.chopop = 'sub'
    dist = mk(mathCHOP, 'pinch_dist', x=-700, y=-40)
    dist.inputConnectors[0].connect(sub)
    dist.par.chanop = 'len'
    logic = mk(logicCHOP, 'pinch_on', x=-580, y=-40)
    logic.inputConnectors[0].connect(dist)
    logic.par.preop = 'off'
    logic.par.convert = 'bound'  # 1 while inside [floor, thresh]
    logic.par.boundmin, logic.par.boundmax = PINCH_FLOOR, PINCH_THRESH
    ren = mk(renameCHOP, 'pinch_name', x=-460, y=-40)
    ren.inputConnectors[0].connect(logic)
    ren.par.renamefrom, ren.par.renameto = '*', 'pinch'
    gest = mk(nullCHOP, 'gesture_state', x=-340, y=-40)
    gest.inputConnectors[0].connect(ren)

    # pinch midpoint (index+thumb)/2 -> 'px','py': where the circle sits
    mid = mk(mathCHOP, 'pinch_mid', x=-820, y=40)
    mid.inputConnectors[0].connect(sel_i)
    mid.inputConnectors[1].connect(sel_t)
    mid.par.chopop = 'avg'
    midn = mk(renameCHOP, 'pinch_pos', x=-700, y=40)
    midn.inputConnectors[0].connect(mid)
    midn.par.renamefrom, midn.par.renameto = 'dx dy', 'px py'

    # hand aperture -> circle radius
    dc = mk(limitCHOP, 'dist_clamp', x=-580, y=-120)
    dc.inputConnectors[0].connect(dist)
    dc.par.type = 'clamp'
    dc.par.min, dc.par.max = DIST_SPAN
    cs = mk(mathCHOP, 'circle_size', x=-460, y=-120)
    cs.inputConnectors[0].connect(dc)
    cs.par.fromrange1, cs.par.fromrange2 = DIST_SPAN
    cs.par.torange1, cs.par.torange2 = SIZE_SPAN

    # presence gate: landmark channels read exactly 0 when no hand is tracked
    hon = mk(logicCHOP, 'hand_on', x=-580, y=-200)
    hon.inputConnectors[0].connect(sel_i)
    hon.par.convert = 'pos'
    hon.par.chanop = 'or'


@logged
def build_render():
    """Circle + feedback trails. Circle TOP facts (pixel-measured on this
    build): center units are OFFSETS FROM CENTER (+-0.5), not 0..1, and
    equal radius values already render a true circle (254x254px at
    1280x720) - adding an aspect factor is what creates an oval."""
    dot = mk(circleTOP, 'dot', x=-200, y=-150)
    dot.par.resolutionw, dot.par.resolutionh = 1280, 720
    dot.par.centerx.expr = (
        "op('calib')['xoffset'] + op('calib')['xscale']"
        "*((op('pinch_pos')['px'] or 0.5) - 0.5)"
    )
    dot.par.centery.expr = (
        "op('calib')['yoffset'] + op('calib')['yscale']"
        "*(0.5 - (op('pinch_pos')['py'] or 0.5))"
    )
    # size = hand aperture, biased by director density (0.5 -> factor 1.0),
    # gated to zero when no hand is tracked
    size = ("op('circle_size')[0] * op('hand_on')[0]"
            " * (0.5 + op('scene_params')['density'])")
    dot.par.radiusx.expr = size
    dot.par.radiusy.expr = size
    dot.par.fillcolorr.expr = "op('scene_params')['r']"
    dot.par.fillcolorg.expr = "op('scene_params')['g']"
    dot.par.fillcolorb.expr = "op('scene_params')['b']"

    fb = mk(feedbackTOP, 'fb', x=-60, y=-250)
    level = mk(levelTOP, 'decay', x=60, y=-250)
    swirl = mk(transformTOP, 'swirl', x=180, y=-250)
    comp = mk(compositeTOP, 'comp', x=300, y=-150)
    out = mk(nullTOP, 'out_final', x=560, y=-150)

    # trail length per director mode; swirl rate from director speed (a
    # constant per-frame rotation inside the feedback loop accumulates)
    level.par.brightness1.expr = (
        "{'calm': 0.93, 'burst': 0.85, 'trails': 0.975}"
        ".get(op('scene_mode').text.strip(), 0.93)"
    )
    swirl.par.rotate.expr = "0.25 * op('scene_params')['speed']"

    fb.inputConnectors[0].connect(dot)      # initialiser
    fb.par.top = 'comp'                     # feedback target
    level.inputConnectors[0].connect(fb)
    swirl.inputConnectors[0].connect(level)
    comp.inputConnectors[0].connect(dot)
    comp.inputConnectors[1].connect(swirl)
    comp.par.operand = 'add'
    out.inputConnectors[0].connect(comp)
    out.viewer = True


@logged
def build_composite():
    """Dimmed live webcam underneath, effect added on top - you see yourself
    while controlling the scene."""
    cam = mk(levelTOP, 'cam_bg', x=180, y=-380)
    cam.inputConnectors[0].connect(op('/project1/MediaPipe/video'))
    cam.par.brightness1 = 0.65
    cf = mk(compositeTOP, 'comp_final', x=430, y=-250)
    cf.inputConnectors[0].connect(cam)
    cf.inputConnectors[1].connect(P.op('comp'))
    cf.par.operand = 'add'
    P.op('out_final').inputConnectors[0].connect(cf)


@logged
def clean_legacy():
    removed = [n for n in LEGACY if P.op(n)]
    for n in removed:
        P.op(n).destroy()
    log(f'removed legacy ops: {removed or "none"}')


@logged
def save_project():
    project.save(str(TOE_PATH))
    log(f'saved {TOE_PATH}')


def build_all(save=True):
    """Full build: state -> plugin -> tracking -> render -> composite."""
    clean_legacy()
    build_state()
    load_mediapipe()
    set_webcam()
    build_tracking()
    build_render()
    build_composite()
    if save:
        save_project()
    log('build_all complete - run verify_network.py next')


log('build_network.py loaded. Run: build_all()')

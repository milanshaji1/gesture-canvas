# Programmatic construction of the gesture_canvas network.
#
# Run inside TouchDesigner's Textport (Dialogs -> Textport and DATs):
#   exec(open('/Users/milanshaji/Resume Projects/gesture-canvas/td/build_network.py').read())
#   build_scene()        # phase 1: render chain + scene-state ops + director DAT
#   load_mediapipe()     # phase 2a: load plugin toxes, probe their outputs
#   wire_hands()         # phase 2b: landmarks -> position/pinch/size/presence
#   build_composite()    # phase 2c: webcam background + effect overlay
#   save_project()
#
# Every step appends to td/build_log.txt so progress/errors can be read from
# outside TD. The network is idempotent to rebuild: existing ops with the
# same names are deleted first. The saved .toe is a build artifact - this
# file is the source of truth for the network.
#
# Scene semantics:
#   circle follows the pinch midpoint (index+thumb)/2 over the live webcam;
#   its size tracks the hand opening (pinched ~small, open ~4x larger) and
#   it disappears when no hand is tracked.
#   scene_params/scene_mode (color, speed, density, mode) stay wired for the
#   language-director layer: color -> circle colour, density -> size bias,
#   mode -> trail length presets, speed -> trail swirl rate.
#
# This file only runs inside TouchDesigner - `op`, `project`, etc. are TD
# builtins and are undefined in plain Python.

import traceback
from pathlib import Path

REPO = Path('/Users/milanshaji/Resume Projects/gesture-canvas')
LOG_PATH = REPO / 'td' / 'build_log.txt'
PLUGIN_DIR = REPO / 'td' / 'plugins' / 'release' / 'toxes'
TOE_PATH = REPO / 'td' / 'gesture_canvas.toe'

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
    """Create (or recreate) an operator at a tidy network position."""
    existing = P.op(name)
    if existing:
        existing.destroy()
    node = P.create(optype, name)
    node.nodeX, node.nodeY = x, y
    return node


@logged
def build_scene():
    # --- scene state: the interface the Claude bridge writes into ---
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

    # --- hand interface: MediaPipe replaces these inputs in phase 2 ---
    hand_default = mk(constantCHOP, 'hand_default', x=-600, y=100)
    hand_default.par.name0, hand_default.par.value0 = 'tx', 0.0
    hand_default.par.name1, hand_default.par.value1 = 'ty', 0.0
    hand_pos = mk(nullCHOP, 'hand_pos', x=-450, y=100)
    hand_pos.inputConnectors[0].connect(hand_default)

    gesture_default = mk(constantCHOP, 'gesture_default', x=-600, y=0)
    gesture_default.par.name0, gesture_default.par.value0 = 'pinch', 0.0
    gesture_state = mk(nullCHOP, 'gesture_state', x=-450, y=0)
    gesture_state.inputConnectors[0].connect(gesture_default)

    # live position calibration: dot_center = offset + scale * pinch_pos.
    # Tunable while watching the composited output; values get baked here
    # once dialled in.
    calib = mk(constantCHOP, 'calib', x=-600, y=180)
    for i, (name, value) in enumerate(
        [('xscale', 1.0), ('xoffset', 0.0), ('yscale', 1.0), ('yoffset', 0.0)]
    ):
        setattr(calib.par, f'name{i}', name)
        setattr(calib.par, f'value{i}', value)

    # --- render chain: dot + rotating feedback = swirling trails ---
    dot = mk(circleTOP, 'dot', x=-300, y=-150)
    dot.par.resolutionw, dot.par.resolutionh = 1280, 720
    # `or 0.5` guards: with no hand in frame the plugin outputs zero channels,
    # so these lookups return None - the scene must keep cooking regardless.
    # The dot follows the PINCH MIDPOINT (index+thumb)/2, wired by wire_hands.
    # Circle TOP center units are OFFSET FROM CENTER (+-0.5), not 0..1;
    # y negated because landmark image-y grows downward
    dot.par.centerx.expr = (
        "op('calib')['xoffset'] + op('calib')['xscale']"
        "*((op('pinch_pos')['px'] or 0.5) - 0.5)"
    )
    dot.par.centery.expr = (
        "op('calib')['yoffset'] + op('calib')['yscale']"
        "*(0.5 - (op('pinch_pos')['py'] or 0.5))"
    )
    # size follows the hand opening (circle_size, wired by wire_hands),
    # biased by the director-controlled density (0.5 default -> factor 1.0),
    # and collapses to nothing when no hand is detected (hand_on gate).
    # Equal radii render a true circle - measured 254x254px at 1280x720;
    # do NOT add an aspect factor (that's what makes it an oval).
    size = ("op('circle_size')[0] * op('hand_on')[0]"
            " * (0.5 + op('scene_params')['density'])")
    dot.par.radiusx.expr = size
    dot.par.radiusy.expr = size
    dot.par.fillcolorr.expr = "op('scene_params')['r']"
    dot.par.fillcolorg.expr = "op('scene_params')['g']"
    dot.par.fillcolorb.expr = "op('scene_params')['b']"

    fb = mk(feedbackTOP, 'fb', x=-150, y=-250)
    level = mk(levelTOP, 'decay', x=0, y=-250)
    swirl = mk(transformTOP, 'swirl', x=150, y=-250)
    comp = mk(compositeTOP, 'comp', x=300, y=-150)
    out = mk(nullTOP, 'out_final', x=450, y=-150)

    # trail decay per mode; swirl rate from speed (inside the feedback loop,
    # a constant per-frame rotation accumulates into a spiral)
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

    log(f'scene built: {len(P.children)} ops in /project1')


@logged
def build_composite():
    """Webcam (dimmed) underneath, effect added on top - so you see yourself
    while controlling the scene. Run after load_mediapipe()."""
    cam = mk(levelTOP, 'cam_bg', x=150, y=-380)
    cam.inputConnectors[0].connect(op('/project1/MediaPipe/video'))
    cam.par.brightness1 = 0.65

    cf = mk(compositeTOP, 'comp_final', x=480, y=-250)
    cf.inputConnectors[0].connect(cam)                   # bottom: webcam
    cf.inputConnectors[1].connect(P.op('comp'))          # top: effect
    cf.par.operand = 'add'
    P.op('out_final').inputConnectors[0].connect(cf)
    log('composite: webcam background + effect overlay -> out_final')


@logged
def load_mediapipe():
    """Load the plugin toxes and probe what they expose - channel names vary
    between plugin versions, so wiring happens in wire_hands() using what
    this logs."""
    for name in ('MediaPipe', 'hand_tracking'):
        existing = P.op(name)
        if existing:
            existing.destroy()
    mp = P.loadTox(str(PLUGIN_DIR / 'MediaPipe.tox'))
    mp.name, mp.nodeX, mp.nodeY = 'MediaPipe', -1000, 100
    hands = P.loadTox(str(PLUGIN_DIR / 'hand_tracking.tox'))
    hands.name, hands.nodeX, hands.nodeY = 'hand_tracking', -1000, -100
    for node in (mp, hands):
        log(f'{node.name}: inputs={len(node.inputConnectors)} '
            f'outputs={len(node.outputConnectors)}')
        log(f'  custom pars: '
            f'{[p.name for page in node.customPages for p in page.pars]}')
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
    # `hands` outDAT specifically - connector types must match, and index 0
    # is the realTime CHOP, so find the right connector by its internal op.
    hands_conn = next(
        c for c in mp.outputConnectors
        if getattr(c, 'outOP', None) is not None and c.outOP.name == 'hands'
    )
    hands_conn.connect(hands.inputConnectors[0])
    log('wired MediaPipe hands DAT -> hand_tracking in1, gesture model enabled')
    probe_channels()


@logged
def probe_channels():
    hands = P.op('hand_tracking')
    for i, conn in enumerate(hands.outputConnectors):
        out_op = conn.connections[0].owner if conn.connections else None
        log(f'output {i}: {out_op}')
    for child in hands.findChildren(type=CHOP, maxDepth=2)[:8]:
        log(f'  CHOP {child.path}: {[c.name for c in child.chans()][:12]}')


# The plugin moves model data internally (websocket -> DAT -> CHOP), so the
# COMP-to-COMP wire is only an image pass-through - we read the landmark CHOP
# inside the hand_tracking COMP directly and skip the wire entirely.
HANDS_CHOP = '/project1/hand_tracking/h1/out1'
INDEX_TIP = 'h1:index_finger_tip'
THUMB_TIP = 'h1:thumb_tip'


# Calibrated 2026-07-05 (1,847 real frames via a per-frame
# Execute DAT recorder): pinch cluster 0.017-0.06, open cluster 0.36-0.45.
# pinch_floor rejects the no-hand case (landmarks read exactly 0.0 -> dist 0,
# which would otherwise fall inside the pinch band and false-trigger).
@logged
def wire_hands(pinch_thresh=0.11, pinch_floor=0.005):
    """Wire hand landmarks into hand_pos/gesture_state (pure CHOPs, no
    python expressions - nothing to silently fail at cook time)."""
    # NOTE: TD wires only connect siblings in the same network - reaching
    # into hand_tracking/h1/ must use the Select CHOP's path-based `chop`
    # parameter, not an input wire (a cross-COMP connect fails silently).

    # index-fingertip position -> hand_pos (tx, ty)
    sel = mk(selectCHOP, 'sel_hand', x=-850, y=100)
    sel.par.chop = HANDS_CHOP
    sel.par.channames = f'{INDEX_TIP}:x {INDEX_TIP}:y'
    sel.par.renameto = 'tx ty'
    remap = mk(mathCHOP, 'remap_hand', x=-700, y=100)
    remap.inputConnectors[0].connect(sel)
    remap.par.fromrange1, remap.par.fromrange2 = 0, 1
    # one flip serves both axes: mirrors webcam x, converts image-down y to TD-up
    remap.par.torange1, remap.par.torange2 = 0.5, -0.5
    P.op('hand_pos').inputConnectors[0].connect(remap)

    # pinch = |index_tip - thumb_tip| via subtract + length, then threshold
    sel_i = mk(selectCHOP, 'sel_index', x=-850, y=0)
    sel_i.par.chop = HANDS_CHOP
    sel_i.par.channames = f'{INDEX_TIP}:x {INDEX_TIP}:y'
    sel_i.par.renameto = 'dx dy'
    sel_t = mk(selectCHOP, 'sel_thumb', x=-850, y=-60)
    sel_t.par.chop = HANDS_CHOP
    sel_t.par.channames = f'{THUMB_TIP}:x {THUMB_TIP}:y'
    sel_t.par.renameto = 'dx dy'
    sub = mk(mathCHOP, 'pinch_delta', x=-750, y=-30)
    sub.inputConnectors[0].connect(sel_i)
    sub.inputConnectors[1].connect(sel_t)
    # menu tokens verified against this TD build: an invalid token (e.g.
    # 'subtract' instead of 'sub') is IGNORED SILENTLY, leaving the default
    sub.par.chopop = 'sub'
    dist = mk(mathCHOP, 'pinch_dist', x=-650, y=-30)
    dist.inputConnectors[0].connect(sub)
    dist.par.chanop = 'len'

    logic = mk(logicCHOP, 'pinch_on', x=-550, y=-30)
    logic.inputConnectors[0].connect(dist)
    logic.par.preop = 'off'
    logic.par.boundmin, logic.par.boundmax = pinch_floor, pinch_thresh
    logic.par.convert = 'bound'  # 1 while inside [floor, thresh] (pinched)
    ren = mk(renameCHOP, 'pinch_name', x=-500, y=-30)
    ren.inputConnectors[0].connect(logic)
    ren.par.renamefrom, ren.par.renameto = '*', 'pinch'
    P.op('gesture_state').inputConnectors[0].connect(ren)

    # pinch MIDPOINT (index+thumb)/2 - where the circle sits
    mid = mk(mathCHOP, 'pinch_mid', x=-720, y=80)
    mid.inputConnectors[0].connect(sel_i)
    mid.inputConnectors[1].connect(sel_t)
    mid.par.chopop = 'avg'
    midn = mk(renameCHOP, 'pinch_pos', x=-600, y=80)
    midn.inputConnectors[0].connect(mid)
    midn.par.renamefrom, midn.par.renameto = 'dx dy', 'px py'

    # circle size follows the hand opening: clamp the raw thumb-index
    # distance to the calibrated pinched..open span, remap to radius
    dc = mk(limitCHOP, 'dist_clamp', x=-520, y=-80)
    dc.inputConnectors[0].connect(dist)
    dc.par.type = 'clamp'
    dc.par.min, dc.par.max = 0.02, 0.40
    cs = mk(mathCHOP, 'circle_size', x=-400, y=-80)
    cs.inputConnectors[0].connect(dc)
    cs.par.fromrange1, cs.par.fromrange2 = 0.02, 0.40
    cs.par.torange1, cs.par.torange2 = 0.015, 0.06  # pinched .. open radius

    # hand presence gate: index-tip channels are exactly 0 when no hand -
    # 'pos' conversion + or-combine gives 1 only while a hand is tracked
    hon = mk(logicCHOP, 'hand_on', x=-520, y=-140)
    hon.inputConnectors[0].connect(sel_i)
    hon.par.convert = 'pos'
    hon.par.chanop = 'or'

    log(f'hands wired from {HANDS_CHOP}, pinch in ({pinch_floor}, {pinch_thresh})')


@logged
def set_webcam(prefer='FaceTime'):
    mp = P.op('MediaPipe')
    par = mp.par.Webcam
    names, labels = list(par.menuNames), list(par.menuLabels)
    log(f'webcam menu: {list(zip(names, labels))}')
    pick = next((n for n, l in zip(names, labels) if prefer.lower() in l.lower()),
                names[0] if names else None)
    if pick is None:
        log('no webcam devices found')
        return
    par.val = pick
    log(f'webcam set to {pick!r}')


@logged
def save_project():
    project.save(str(TOE_PATH))
    log(f'saved {TOE_PATH}')


log('build_network.py loaded. Run: build_scene(), load_mediapipe(), '
    'wire_hands(), save_project()')

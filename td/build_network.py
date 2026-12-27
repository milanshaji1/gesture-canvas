# Programmatic construction of the gesture_canvas TouchDesigner network.
#
# The saved .toe is a build artifact; THIS FILE is the source of truth.
# Run inside TouchDesigner (Textport, or any script execution path):
#
#   import runpy
#   runpy.run_path('<your clone>/td/build_network.py')['build_all']()
#
# then run verify_network.py the same way. (exec(open(...).read()) will not do:
# the script finds the repo from its own location, which only run_path sets.)
#
# Every step appends to td/build_log.txt so progress and errors can be read
# from outside TD. The build is idempotent: existing ops are replaced, the
# (heavy) MediaPipe plugin is reused if already loaded. If a step fails,
# nothing is saved, so a broken build never replaces a working .toe.
#
# Network overview (all inside /project1):
#
#   TRACKING   MediaPipe + hand_tracking  third-party plugin (webcam -> landmarks)
#              sel_index, sel_thumb       hand 1 fingertips (path-based selects)
#              pinch_delta -> pinch_dist  thumb-index distance in the picture
#              pinch_mid -> pinch_pos     pinch midpoint 'px','py' (emitter anchor)
#              dist_clamp -> circle_size  hand aperture -> circle radius
#              hand_on                    1 while hand 1 is tracked, else 0
#              sel_*2 / pinch_pos2 /      hand 2 mirror of the above
#                hand2_on
#              span_* -> span_norm        two-hand distance 0..1 (zooms the fx)
#              gesture_exec/gesture_name  unit-tested landmark gesture classifier
#                                         (open_palm/fist/peace switch the mode)
#              gesture_state              1 while hand 1 pinches, else 0. Written
#                                         by gesture_exec, sets how many sparks
#              pinch_log                  writes each pinch to the session log
#   STATE      scene_params, scene_mode   gestures AND the language director
#              claude_director            write into the same interface. Claude
#              director_poll              answers in the background, and
#                                         director_poll applies it when it comes
#              calib                      position calibration (offset + scale +
#                                         particle world mapping)
#   RENDER     dot -> fb/decay/swirl/comp circle cursor + feedback trails
#              particles (particlesGpu)   GPU sparks from the pinch midpoint
#              particle_cam               looks straight at them, so that they
#                                         are drawn where the circle is
#              fx -> zoom                 trails+particles, two-hand span zoom
#              cam_bg -> comp_final       composited over the dimmed live webcam
#              out_final                  final output

import traceback
from pathlib import Path

# Operator-type globals (circleTOP, constantCHOP, ...) exist in the Textport
# but NOT in stripped exec contexts (remote scripting) - import explicitly so
# this file runs identically in both.
from td import *  # noqa: F401,F403

REPO = Path(__file__).resolve().parents[1]
LOG_PATH = REPO / 'td' / 'build_log.txt'
PLUGIN_DIR = REPO / 'td' / 'plugins' / 'release' / 'toxes'
TOE_PATH = REPO / 'td' / 'gesture_canvas.toe'

# --- tracking constants -----------------------------------------------------
HANDS_CHOP = '/project1/hand_tracking/h1/out1'
INDEX_TIP = 'h1:index_finger_tip'
THUMB_TIP = 'h1:thumb_tip'

# Circle size mapping: clamp hand aperture to [pinched, open], remap to radius.
DIST_SPAN = (0.02, 0.40)
SIZE_SPAN = (0.015, 0.06)

# Stock GPU particle system shipped with TouchDesigner (palette component).
PARTICLES_TOX = app.samplesFolder + '/Palette/Tools/particlesGpu.tox'

# Two-hand span (distance between the two pinch midpoints, image space)
# remapped to 0..1 and used to zoom the effect layer.
SPAN_CLAMP = (0.15, 0.85)

# Superseded ops from earlier iterations, removed on every build.
LEGACY = ('hand_default', 'hand_pos', 'gesture_default', 'sel_hand',
          'remap_hand', 'meas', 'pinch_trail', 'cal_exec', 'aperture01',
          'pinch_on', 'pinch_name')

P = op('/project1')

failed_steps = []


def log(msg):
    print(msg)
    with open(LOG_PATH, 'a', encoding='utf-8') as f:
        f.write(str(msg) + '\n')


def logged(fn):
    def wrapper(*args, **kwargs):
        log(f'--- {fn.__name__} ---')
        try:
            result = fn(*args, **kwargs)
            log(f'OK  {fn.__name__}')
            return result
        except Exception:
            failed_steps.append(fn.__name__)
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


def set_menu(par, *candidates):
    """Set a menu parameter to the first candidate token it actually has.
    TD ignores invalid menu tokens SILENTLY, so guessing is not an option."""
    names = list(par.menuNames)
    for cand in candidates:
        if cand in names:
            par.val = cand
            return cand
    raise ValueError(f'none of {candidates} in {par.owner}.{par.name} {names}')


def bridge_script(name):
    """A script from td_bridge/ with the path of this clone written in. Its own
    guess, project.folder, is wrong until the project is saved inside td/."""
    text = (REPO / 'td_bridge' / name).read_text(encoding='utf-8')
    guess = 'REPO = str(Path(project.folder).parent)\n'
    if text.count(guess) != 1:
        raise ValueError(f'{name} should have this line once: {guess}')
    return text.replace(guess, f'REPO = {str(REPO)!r}\n')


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
    director.text = bridge_script('td_text_dat_snippet.py')
    poll = mk(executeDAT, 'director_poll', x=-460, y=200)
    poll.text = ("def onFrameStart(frame):\n"
                 "    op('/project1/claude_director').module.poll()\n")
    poll.par.active = True
    poll.par.framestart = True

    # dot_center = offset + scale * (pinch_pos - center). Tune while watching
    # the composited output, then bake the values here. wscale x wscaley is
    # what the particle camera sees, in its own units. Keep the two at 16:9.
    calib = mk(constantCHOP, 'calib', x=-600, y=100)
    for i, (name, value) in enumerate(
        [('xscale', 1.0), ('xoffset', 0.0), ('yscale', 1.0), ('yoffset', 0.0),
         ('wscale', 3.2), ('wscaley', 1.8)]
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
    for tox in (PLUGIN_DIR / 'MediaPipe.tox', PLUGIN_DIR / 'hand_tracking.tox'):
        if not tox.is_file():
            raise FileNotFoundError(
                f'{tox} is missing. Download release.zip from github.com/torinmb/'
                'mediapipe-touchdesigner/releases and unzip it into td/plugins/')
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
    """Landmarks -> pinch midpoint, circle size, hand presence, in pure CHOPs:
    nothing to silently fail at cook time. Pinches and gestures take the
    unit-tested Python in scenedirector.gestures.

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

    # thumb-index distance, for the size of the circle
    sub = mk(mathCHOP, 'pinch_delta', x=-820, y=-40)
    sub.inputConnectors[0].connect(sel_i)
    sub.inputConnectors[1].connect(sel_t)
    sub.par.chopop = 'sub'
    dist = mk(mathCHOP, 'pinch_dist', x=-700, y=-40)
    dist.inputConnectors[0].connect(sub)
    dist.par.chanop = 'len'

    # the pinch trigger: gesture_exec (below) writes it, pinch_log logs it
    gest = mk(constantCHOP, 'gesture_state', x=-340, y=-40)
    gest.par.name0, gest.par.value0 = 'pinch', 0
    plog = mk(chopexecuteDAT, 'pinch_log', x=-220, y=-40)
    plog.par.chop, plog.par.channel = 'gesture_state', 'pinch'
    plog.par.offtoon, plog.par.valuechange = True, False
    plog.text = ("def onOffToOn(channel, sampleIndex, val, prev):\n"
                 "    op('/project1/claude_director').module.log_pinch()\n")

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

    # --- hand 2: second pinch midpoint + presence + two-hand span ---
    h2 = HANDS_CHOP.replace('/h1/', '/h2/')
    sel_i2 = mk(selectCHOP, 'sel_index2', x=-950, y=120)
    sel_i2.par.chop = h2
    sel_i2.par.channames = 'h2:index_finger_tip:x h2:index_finger_tip:y'
    sel_i2.par.renameto = 'dx dy'
    sel_t2 = mk(selectCHOP, 'sel_thumb2', x=-950, y=200)
    sel_t2.par.chop = h2
    sel_t2.par.channames = 'h2:thumb_tip:x h2:thumb_tip:y'
    sel_t2.par.renameto = 'dx dy'
    mid2 = mk(mathCHOP, 'pinch_mid2', x=-820, y=160)
    mid2.inputConnectors[0].connect(sel_i2)
    mid2.inputConnectors[1].connect(sel_t2)
    mid2.par.chopop = 'avg'
    midn2 = mk(renameCHOP, 'pinch_pos2', x=-700, y=160)
    midn2.inputConnectors[0].connect(mid2)
    midn2.par.renamefrom, midn2.par.renameto = 'dx dy', 'p2x p2y'
    hon2 = mk(logicCHOP, 'hand2_on', x=-580, y=200)
    hon2.inputConnectors[0].connect(sel_i2)
    hon2.par.convert = 'pos'
    hon2.par.chanop = 'or'

    # span between the two pinch midpoints -> 0..1 (zooms the effect layer);
    # match by index because the channel names deliberately differ
    sd = mk(mathCHOP, 'span_delta', x=-580, y=120)
    sd.inputConnectors[0].connect(P.op('pinch_mid'))
    sd.inputConnectors[1].connect(mid2)
    sd.par.chopop = 'sub'
    set_menu(sd.par.match, 'index')
    sl = mk(mathCHOP, 'span_dist', x=-460, y=120)
    sl.inputConnectors[0].connect(sd)
    sl.par.chanop = 'len'
    sc = mk(limitCHOP, 'span_clamp', x=-340, y=120)
    sc.inputConnectors[0].connect(sl)
    sc.par.type = 'clamp'
    sc.par.min, sc.par.max = SPAN_CLAMP
    sn = mk(mathCHOP, 'span_norm', x=-220, y=120)
    sn.inputConnectors[0].connect(sc)
    sn.par.fromrange1, sn.par.fromrange2 = SPAN_CLAMP
    sn.par.torange1, sn.par.torange2 = 0.0, 1.0

    # --- gesture engine: unit-tested landmark classifier, debounced ---
    # (scenedirector.gestures.classify + GestureStabilizer; open_palm/fist/
    # peace switch scene_mode; gesture_name is the HUD/verify surface). The
    # same script writes the pinch into gesture_state
    gname = mk(textDAT, 'gesture_name', x=-340, y=-280)
    gname.text = 'none'
    gexec = mk(executeDAT, 'gesture_exec', x=-460, y=-280)
    gexec.text = bridge_script('td_gesture_exec.py')
    gexec.par.active = True
    gexec.par.start = True
    gexec.par.framestart = True


@logged
def build_render():
    """Circle + feedback trails. Circle TOP facts (pixel-measured on this
    build): center units are OFFSETS FROM CENTER (+-0.5), not 0..1, and
    equal radius values already render a true circle (254x254px at
    1280x720) - adding an aspect factor is what creates an oval."""
    dot = mk(circleTOP, 'dot', x=-200, y=-150)
    dot.par.resolutionw, dot.par.resolutionh = 1280, 720
    # everything after this keeps the format. In 8 bits a trail never fades out:
    # 0.93 of 7 rounds back to 7
    set_menu(dot.par.format, 'rgba16float')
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
    # the brighter of the two. Adding them piles up, frame on frame, to white
    set_menu(comp.par.operand, 'maximum')
    out.inputConnectors[0].connect(comp)
    out.viewer = True


@logged
def build_particles():
    """GPU particle system (TD's stock palette component) emitting from the
    pinch midpoint. A pinch raises the emission rate, and so do the director's
    density and burst mode. Colour and speed are the director's too. Wrapped
    with the trails into an effect layer that the two-hand span zooms."""
    old = P.op('particles')
    if old:
        old.destroy()
    wrap = P.loadTox(PARTICLES_TOX)
    wrap.name, wrap.nodeX, wrap.nodeY = 'particles', -200, -420
    pg = wrap.op('particlesGpu')

    pg.par.Resolutionw, pg.par.Resolutionh = 1280, 720
    # room for the most sparks at once, 19,008: 264 born per frame (see Birth),
    # 60 frames a second, 1.2 seconds each. Speed makes no difference: at half
    # speed they live twice as long, and half as many are born
    pg.par.Maxparticles = 20000
    pg.par.Life, pg.par.Lifevariance = 1.2, 0.5

    # The component's own camera looks on from far away, at an angle, and shows
    # a wireframe box. This one looks straight at wscale x wscaley units, so a
    # spark that starts at the circle is drawn at the circle.
    cam = mk(cameraCOMP, 'particle_cam', x=-400, y=-420)
    cam.par.tz = 5
    set_menu(cam.par.projection, 'ortho')
    set_menu(cam.par.orthoorigin, 'center')
    cam.par.orthowidth.expr = "op('/project1/calib')['wscale']"
    pg.par.Camera = cam.path
    pg.par.Displaybounds = False
    # size 1 is 0.1 units, 40 of the 1280 pixels, so sparks are 4 to 16 across
    pg.par.Particlesizemin, pg.par.Particlesizemax = 0.1, 0.4

    # emit from a small ball that mirrors the circle's (calib-corrected)
    # position; wscale/wscaley map the +-0.5 screen space into particle world
    # units
    set_menu(pg.par.Shape, 'sphere')
    pg.par.Tx.expr = "op('/project1/dot').par.centerx * op('/project1/calib')['wscale']"
    pg.par.Ty.expr = "op('/project1/dot').par.centery * op('/project1/calib')['wscaley']"

    # each spark flies out from the middle of the ball, at up to 0.05 * 10
    # units a second (Initialx, y and z are 0 in the component: no push at all)
    for axis in 'xyz':
        setattr(pg.par, f'Radius{axis}', 0.05)
        setattr(pg.par, f'Initial{axis}', 1)
    pg.par.Initialmagnitude = 10

    # born per frame: none without a hand, 4 with one, 44 while it pinches. That
    # is at density 0.5, the default; burst mode has three times as many
    pg.par.Birth.expr = (
        "(op('/project1/hand_on')[0] or 0)"
        " * (4 + 40 * (op('/project1/gesture_state')['pinch'] or 0))"
        " * 2 * op('/project1/scene_params')['density']"
        " * (3 if op('/project1/scene_mode').text.strip() == 'burst' else 1)"
    )
    # the component's own clock: sparks are born, move, fall and fade by it
    pg.par.Speed.expr = "op('/project1/scene_params')['speed']"

    # as it comes, the component takes colours from an input that is not wired,
    # and draws autumn leaves, which would tint any colour
    set_menu(pg.par.Colortype, 'constant')
    set_menu(pg.par.Texture, 'circle')
    for chan in 'rgb':
        getattr(pg.par, f'Color1{chan}').expr = f"op('/project1/scene_params')['{chan}']"
    pg.par.Color1a = 1.0

    # effect layer = trails + particles, zoomed by the two-hand span.
    # The particle render lives one network deep and TD wires only connect
    # siblings (cross-network connects fail SILENTLY) - pull it out with a
    # path-based Select TOP, the TOP twin of the Select CHOP landmark trick.
    psel = mk(selectTOP, 'particles_out', x=180, y=-380)
    psel.par.top = pg.path + '/out1'
    fx = mk(compositeTOP, 'fx', x=300, y=-300)
    fx.inputConnectors[0].connect(P.op('comp'))
    fx.inputConnectors[1].connect(psel)
    fx.par.operand = 'add'
    zoom = mk(transformTOP, 'zoom', x=430, y=-300)
    zoom.inputConnectors[0].connect(fx)
    zscale = ("1 + 0.5 * (op('span_norm')[0] or 0)"
              " * op('hand_on')[0] * op('hand2_on')[0]")
    for parname in ('sx', 'sy', 'scalex', 'scaley'):
        if hasattr(zoom.par, parname):
            getattr(zoom.par, parname).expr = zscale


@logged
def build_composite():
    """Dimmed live webcam underneath, effect layer added on top - you see
    yourself while controlling the scene."""
    cam = mk(levelTOP, 'cam_bg', x=180, y=-460)
    cam.inputConnectors[0].connect(op('/project1/MediaPipe/video'))
    cam.par.brightness1 = 0.65
    cf = mk(compositeTOP, 'comp_final', x=560, y=-300)
    cf.inputConnectors[0].connect(cam)
    cf.inputConnectors[1].connect(P.op('zoom') or P.op('comp'))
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
    if not project.save(str(TOE_PATH)):
        raise RuntimeError(f'TouchDesigner did not save {TOE_PATH}')
    log(f'saved {TOE_PATH}')


def build_all(save=True):
    """Full build: state -> plugin -> tracking -> render -> particles ->
    composite. Saves only if every step worked. Returns whether it did."""
    failed_steps.clear()
    clean_legacy()
    build_state()
    load_mediapipe()
    set_webcam()
    build_tracking()
    build_render()
    build_particles()
    build_composite()
    if save and not failed_steps:
        save_project()
    if failed_steps:
        log(f'build_all FAILED, nothing saved. Failed: {", ".join(failed_steps)}')
        return False
    log('build_all complete - run verify_network.py next')
    return True


log('build_network.py loaded. Run: build_all()')

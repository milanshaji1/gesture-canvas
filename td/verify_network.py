# Network verification: the TouchDesigner-side test suite.
#
# Run inside TD after build_all(), once the webcam picture is showing (the
# tracking plugin takes about 20 seconds to start):
#
#   import runpy
#   runpy.run_path('<your clone>/td/verify_network.py')
#
# Asserts the graph is complete and healthy: every expected op exists, no op
# has cook errors, the derived channels exist, every driven parameter
# evaluates to a number, and the render output is not black. Appends a
# PASS/FAIL report to td/build_log.txt and leaves `VERIFY_RESULT` in scope.

from pathlib import Path

from td import *  # noqa: F401,F403

REPO = Path(__file__).resolve().parents[1]
_LOG = REPO / 'td' / 'build_log.txt'

EXPECTED_OPS = [
    'MediaPipe', 'hand_tracking',
    'sel_index', 'sel_thumb', 'pinch_delta', 'pinch_dist', 'pinch_on',
    'pinch_name', 'gesture_state', 'pinch_log', 'pinch_mid', 'pinch_pos',
    'dist_clamp', 'circle_size', 'aperture01', 'hand_on',
    'sel_index2', 'sel_thumb2', 'pinch_mid2', 'pinch_pos2', 'hand2_on',
    'span_delta', 'span_dist', 'span_clamp', 'span_norm',
    'gesture_exec', 'gesture_name',
    'scene_params', 'scene_mode', 'claude_director', 'calib',
    'dot', 'fb', 'decay', 'swirl', 'comp',
    'particles', 'particles/particlesGpu', 'particle_cam', 'particles_out',
    'fx', 'zoom',
    'cam_bg', 'comp_final', 'out_final',
]
EXPECTED_CHANNELS = {
    'gesture_state': ['pinch'],
    'pinch_pos': ['px', 'py'],
    'pinch_pos2': ['p2x', 'p2y'],
    'scene_params': ['r', 'g', 'b', 'speed', 'density'],
    'calib': ['xscale', 'xoffset', 'yscale', 'yoffset', 'wscale', 'wscaley'],
}
DRIVEN_PARAMS = [
    ('dot', 'centerx'), ('dot', 'centery'),
    ('dot', 'radiusx'), ('dot', 'radiusy'),
    ('dot', 'fillcolorr'), ('decay', 'brightness1'), ('swirl', 'rotate'),
    ('particle_cam', 'orthowidth'),
    ('particles/particlesGpu', 'Tx'), ('particles/particlesGpu', 'Birth'),
    ('particles/particlesGpu', 'Turbmag'), ('particles/particlesGpu', 'Color1r'),
]


def _lit_share(top):
    """Share of the picture that is not black, from every 20th pixel."""
    pixels = top.numpyArray()
    if pixels is None:
        return 0.0
    lit = [max(pixels[y][x][:3]) > 0.05          # red, green, blue; not alpha
           for y in range(0, len(pixels), 20) for x in range(0, len(pixels[0]), 20)]
    return sum(lit) / len(lit)


def _verify():
    checks = []

    def check(name, ok, detail=''):
        checks.append((name, bool(ok), detail))

    base = op('/project1')
    for name in EXPECTED_OPS:
        check(f'op {name}', base.op(name) is not None)

    errored = [c.name for c in base.children if c.errors()]
    check('no cook errors', not errored, f'errored: {errored}')

    for opname, chans in EXPECTED_CHANNELS.items():
        o = base.op(opname)
        have = {c.name for c in o.chans()} if o else set()
        missing = [c for c in chans if c not in have]
        check(f'channels {opname}', not missing, f'missing: {missing}')

    for opname, parname in DRIVEN_PARAMS:
        o = base.op(opname)
        try:
            float(getattr(o.par, parname))
            check(f'param {opname}.{parname} evaluates', True)
        except Exception as e:
            check(f'param {opname}.{parname} evaluates', False, str(e))

    # the gesture engine imports the unit-tested classifier from the package
    try:
        import sys
        src = str(REPO / 'src')
        if src not in sys.path:
            sys.path.insert(0, src)
        from scenedirector.gestures import GestureStabilizer, classify  # noqa: F401
        check('gesture classifier imports in TD', True)
    except Exception as e:
        check('gesture classifier imports in TD', False, str(e))

    zoom = base.op('zoom')
    zoom_driven = zoom is not None and any(
        getattr(zoom.par, n).expr
        for n in ('sx', 'sy', 'scalex', 'scaley') if hasattr(zoom.par, n)
    )
    check('two-hand span drives zoom', zoom_driven)

    video = base.op('MediaPipe/video')
    check('webcam feed 1280x720',
          video is not None and video.width == 1280 and video.height == 720,
          f'{video.width}x{video.height}' if video else 'missing')

    out = base.op('out_final')
    check('render output 1280x720',
          out is not None and out.width == 1280 and out.height == 720)
    lit = _lit_share(out) if out else 0.0
    check('render output shows a picture', lit >= 0.01,
          f'{lit:.1%} of it is not black - is the webcam picture showing yet?')

    n_pass = sum(1 for _, ok, _ in checks if ok)
    lines = [f'=== verify_network: {n_pass}/{len(checks)} checks pass ===']
    for name, ok, detail in checks:
        mark = 'PASS' if ok else 'FAIL'
        lines.append(f'[{mark}] {name}' + (f'  ({detail})' if detail and not ok else ''))
    report = '\n'.join(lines)
    print(report)
    with open(_LOG, 'a', encoding='utf-8') as f:
        f.write(report + '\n')
    return {'pass': n_pass, 'total': len(checks),
            'ok': n_pass == len(checks),
            'failures': [n for n, ok, _ in checks if not ok]}


VERIFY_RESULT = _verify()

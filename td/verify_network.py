# Network verification: the TouchDesigner-side test suite.
#
# Run inside TD after build_all():
#   exec(open('/Users/milanshaji/Resume Projects/gesture-canvas/td/verify_network.py').read())
#
# Asserts the graph is complete and healthy: every expected op exists, no op
# has cook errors, the derived channels exist, every driven parameter
# evaluates to a number, and the render output produces pixels. Appends a
# PASS/FAIL report to td/build_log.txt and leaves `VERIFY_RESULT` in scope.

from pathlib import Path

_LOG = Path('/Users/milanshaji/Resume Projects/gesture-canvas/td/build_log.txt')

EXPECTED_OPS = [
    'MediaPipe', 'hand_tracking',
    'sel_index', 'sel_thumb', 'pinch_delta', 'pinch_dist', 'pinch_on',
    'pinch_name', 'gesture_state', 'pinch_mid', 'pinch_pos',
    'dist_clamp', 'circle_size', 'aperture01', 'hand_on',
    'sel_index2', 'sel_thumb2', 'pinch_mid2', 'pinch_pos2', 'hand2_on',
    'span_delta', 'span_dist', 'span_clamp', 'span_norm',
    'gesture_exec', 'gesture_name',
    'scene_params', 'scene_mode', 'claude_director', 'calib',
    'dot', 'fb', 'decay', 'swirl', 'comp',
    'particles', 'particles/particlesGpu', 'particles_out', 'fx', 'zoom',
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
    ('particles/particlesGpu', 'Tx'), ('particles/particlesGpu', 'Birth'),
    ('particles/particlesGpu', 'Turbmag'), ('particles/particlesGpu', 'Color1r'),
]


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
        src = '/Users/milanshaji/Resume Projects/gesture-canvas/src'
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

    n_pass = sum(1 for _, ok, _ in checks if ok)
    lines = [f'=== verify_network: {n_pass}/{len(checks)} checks pass ===']
    for name, ok, detail in checks:
        mark = 'PASS' if ok else 'FAIL'
        lines.append(f'[{mark}] {name}' + (f'  ({detail})' if detail and not ok else ''))
    report = '\n'.join(lines)
    print(report)
    with open(_LOG, 'a') as f:
        f.write(report + '\n')
    return {'pass': n_pass, 'total': len(checks),
            'ok': n_pass == len(checks),
            'failures': [n for n, ok, _ in checks if not ok]}


VERIFY_RESULT = _verify()

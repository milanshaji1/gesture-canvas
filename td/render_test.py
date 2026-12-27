#!/usr/bin/env python3
"""Run the scene in TouchDesigner with made-up hands, and check what it draws.

    make render
    python3 td/render_test.py some/folder     # the same, and keeps the pictures

It needs TouchDesigner on a Mac, and no webcam, plugin or API key. The hand
positions are in this file, a plain dark picture stands in for the webcam, and
Claude's replies are written below. TouchDesigner opens for about half a minute.

It cannot tell whether a hand is tracked well, or how the scene feels to use. That
takes a person: see "Then look at it" in docs/TOUCHDESIGNER_BUILD_GUIDE.md.
"""
import json
import os
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

try:
    from td import *  # noqa: F401,F403
except ImportError:
    pass  # outside TouchDesigner this file only starts it, from main()

REPO = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get('TOUCHDESIGNER', '/Applications/TouchDesigner.app')) / 'Contents'
OUT = Path(os.environ.get('RENDER_TEST_OUT', '.'))

# --- the hands ----------------------------------------------------------------

# The landmarks the scene reads, for an open hand. They count in palms (wrist to
# middle knuckle) from the point between thumb and index fingertip, y down.
OPEN = {
    'wrist': (.1, 1.75), 'middle_finger_mcp': (.1, .75), 'thumb_tip': (-.45, 0),
    'index_finger_pip': (.35, .5), 'index_finger_tip': (.45, 0),
    'middle_finger_pip': (.1, .4), 'middle_finger_tip': (.1, -.2),
    'ring_finger_pip': (.3, .45), 'ring_finger_tip': (.3, -.1),
    'pinky_pip': (.5, .65), 'pinky_tip': (.5, .25),
}
PEACE = {**OPEN, 'thumb_tip': (-.3, .8), 'ring_finger_tip': (.3, .95), 'pinky_tip': (.5, 1)}
FIST = {**PEACE, 'index_finger_tip': (.35, .9), 'middle_finger_tip': (.1, .9)}
PINCH = {**OPEN, 'thumb_tip': (-.05, 0), 'index_finger_pip': (.35, .15),
         'index_finger_tip': (.05, 0)}


def show(*hands):
    """Put up to two hands in view, each as (x, y, pose) or (x, y, pose, size)."""
    for i, name in enumerate(('h1', 'h2')):
        x, y, pose, size = (*hands[i], .22)[:4] if i < len(hands) else (0, 0, OPEN, 0)
        table = op(f'/project1/hand_tracking/{name}/landmarks')
        table.clear()
        for joint, (right, down) in pose.items():     # with no hand, all are 0
            table.appendRow([f'{name}:{joint}:x', x + right * size * 9 / 16])
            table.appendRow([f'{name}:{joint}:y', y + down * size])


def stand_in_for_the_plugin():
    """The parts of MediaPipe.tox and hand_tracking.tox that the scene uses."""
    scene = op('/project1')
    plugin = scene.create(baseCOMP, 'MediaPipe')
    webcam = plugin.appendCustomPage('MediaPipe').appendMenu('Webcam')[0]
    webcam.menuNames, webcam.menuLabels = ['none'], ['no camera']
    dark = plugin.create(constantTOP, 'dark')
    dark.par.outputresolution = 'custom'
    dark.par.resolutionw, dark.par.resolutionh = 1280, 720
    dark.par.colorr, dark.par.colorg, dark.par.colorb = .05, .06, .08
    plugin.create(outTOP, 'video').inputConnectors[0].connect(dark)

    tracking = scene.create(baseCOMP, 'hand_tracking')
    for name in ('h1', 'h2'):
        hand = tracking.create(baseCOMP, name)
        channels = hand.create(dattoCHOP, 'channels')
        channels.par.dat = hand.create(tableDAT, 'landmarks')
        channels.par.output = 'chanperrow'
        channels.par.firstcolumn, channels.par.firstrow = 'names', 'values'
        hand.create(outCHOP, 'out1').inputConnectors[0].connect(channels)
    show()


# --- the checks ---------------------------------------------------------------

results = []


def check(name, ok, detail=''):
    results.append([bool(ok), name, str(detail)])


def picture_of(name):
    """What an operator draws: which part is lit, where, and how brightly."""
    import numpy
    pixels = op(f'/project1/{name}').numpyArray()[::-1, :, :3]   # it starts at the bottom
    height, width = pixels.shape[:2]
    brightness = pixels.max(axis=2)
    lit = brightness > .05
    rows, columns = numpy.nonzero(lit)
    seen = len(rows) > 0
    return SimpleNamespace(
        pixels=pixels, lit=len(rows), brightest=float(brightness.max()),
        x=float(numpy.median(columns)) / width if seen else None,
        y=float(numpy.median(rows)) / height if seen else None,
        lowest=float(numpy.percentile(rows, 98)) / height if seen else None,
        colour=[float(c) for c in pixels[lit].mean(axis=0)] if seen else None)


def pinching():
    return op('/project1/gesture_state')['pinch'].eval() == 1


def mode():
    return op('/project1/scene_mode').text.strip()


def typed(phrase, **reply):
    """Type a phrase, with Claude's reply given here. It takes a second to come.
    Returns how many frames were drawn before it was applied."""
    import requests
    from scenedirector import director

    def post(*args, **kwargs):
        time.sleep(1)
        return SimpleNamespace(status_code=200, json=lambda: {
            'content': [{'type': 'text', 'text': json.dumps(reply)}],
            'stop_reason': 'end_turn', 'usage': {'input_tokens': 0, 'output_tokens': 0}})

    requests.post, director.load_api_key = post, lambda: 'not needed'
    before = director_module().get_current()
    director_module().run_directive(phrase)
    frames = 0
    while director_module().get_current() == before and frames < 600:
        frames += 1
        yield 1
    return frames


def director_module():
    return op('/project1/claude_director').module


def walk_through():
    """The scene, a step at a time. Each yield lets that many frames go by."""
    yield 30
    check('nothing is drawn without a hand', picture_of('zoom').lit == 0)

    for x, y in ((.1, .12), (.9, .12), (.1, .88), (.9, .88)):
        show((x, y, PINCH))
        yield 15
        circle, sparks = picture_of('dot'), picture_of('particles_out')
        for what, at in ('the circle is', circle), ('the sparks are', sparks):
            check(f'{what} drawn at the hand',
                  at.lit and abs(at.x - x) < .03 and abs(at.y - y) < .05,
                  f'hand at {x}, {y}, drawn at {at.x}, {at.y}')
        show()
        yield 100

    show((.5, .4, PINCH))                 # nothing else is in the air by now, so the
    yield 30                              # lowest spark says how fast they fall
    fell = picture_of('particles_out').lowest
    yield 90
    many = picture_of('particles_out').lit
    op('/project1/out_final').save(str(OUT / 'pinch.png'))
    show((.5, .4, OPEN))
    yield 120
    few = picture_of('particles_out').lit
    op('/project1/out_final').save(str(OUT / 'open-hand.png'))
    check('a pinch throws many more sparks', many > 3 * few > 0, f'{few}, then {many} pixels lit')

    for size in (.22, .07):
        for pose, is_pinch in (OPEN, False), (PINCH, True):
            show((.5, .4, pose, size))
            yield 5
            check('a pinch is told from an open hand, near and far', pinching() == is_pinch,
                  f'palm {size} of the height, pinch {pinching()}')

    for pose, wanted in (FIST, 'burst'), (PEACE, 'trails'), (OPEN, 'calm'):
        show((.5, .4, pose))
        yield 20
        check('gestures switch the mode', mode() == wanted, f'{mode()}, not {wanted}')

    show((.5, .4, PINCH))
    gold = [1.0, .84, 0.0]
    frames = yield from typed('burst mode with golden yellow sparks', mode='burst', color=gold)
    check('the scene keeps moving while Claude answers', frames > 15, f'{frames} frames')
    yield 120
    sparks, trail = picture_of('particles_out'), picture_of('comp')
    op('/project1/out_final').save(str(OUT / 'burst.png'))
    check('burst mode has more sparks', sparks.lit > 1.2 * many, f'{many}, now {sparks.lit}')
    red, green, blue = sparks.colour
    check('the sparks have the typed colour', blue < .02 and abs(green / red - .84) < .05,
          [round(c, 2) for c in sparks.colour])
    circle = [float(c) for c in trail.pixels[int(.4 * 720), 640]]
    check('the circle has the typed colour',
          all(abs(a - b) < .02 for a, b in zip(circle, gold)), [round(c, 2) for c in circle])

    yield from typed('slower and calm again', mode='calm', speed=.4)
    show()
    yield 200
    show((.5, .4, PINCH))
    yield 30
    slow = picture_of('particles_out').lowest
    check('slower sparks fall more slowly', slow - .4 < .7 * (fell - .4), f'to {fell}, now {slow}')
    yield from typed('sparser', density=.2, speed=1)
    yield 200
    sparse = picture_of('particles_out').lit
    check('sparser means fewer sparks', 0 < sparse < .8 * many, f'{many}, now {sparse}')

    show((.3, .4, PINCH), (.7, .4, PINCH))
    yield 100
    before, after = (abs(picture_of(name).x - .5) for name in ('fx', 'zoom'))
    check('two hands apart zoom the picture', after > 1.1 * before, f'{before} to {after}')

    op('/project1/scene_mode').text = 'trails'      # the mode that fades the slowest
    show()
    yield 360
    check('a trail fades to nothing', picture_of('comp').brightest < .5 / 255,
          f"{picture_of('comp').brightest * 255:.1f} of 255 left")

    show((.5, .4, OPEN))
    yield 5
    network = runpy.run_path(str(REPO / 'td' / 'verify_network.py'))['VERIFY_RESULT']
    check('verify_network.py passes', network['ok'], network['failures'])
    errors = op('/project1').errors(recurse=True)
    check('no operator has an error', not errors, errors)


state = SimpleNamespace(steps=None, wait=30)


def on_frame():
    """Runs at the start of every frame, from the DAT that make_project() adds."""
    state.wait -= 1
    if state.steps:
        op('/project1/out_final').cook(force=True)   # whatever is on the screen
    if state.wait > 0:
        return
    try:
        if state.steps is None:
            sys.path.insert(0, str(REPO / 'src'))
            from scenedirector import session_log
            session_log.SESSION_LOG_DIR = OUT / 'log'     # not in with your own sessions
            stand_in_for_the_plugin()
            built = runpy.run_path(str(REPO / 'td' / 'build_network.py'))['build_all'](save=False)
            check('build_network.py builds the scene', built, 'see td/build_log.txt')
            state.steps = walk_through()
        state.wait = next(state.steps)
        return
    except StopIteration:
        pass
    except Exception:
        check('the walk-through runs to the end', False, traceback.format_exc())
    (OUT / 'results.json').write_text(json.dumps(results))
    project.quit(force=True)


# --- outside TouchDesigner ----------------------------------------------------

def make_project(folder):
    """TouchDesigner's own empty project, plus a DAT that runs this file."""
    def tool(name):    # it can report an error after it has worked
        subprocess.run([APP / 'MacOS' / name, 'test.toe'], cwd=folder, capture_output=True)

    shutil.copyfile(APP / 'Resources/tfs/Samples/Setup/Base/NewProject.toe', folder / 'test.toe')
    tool('toeexpand')
    (folder / 'test.toe').unlink()
    parts = folder / 'test.toe.dir'
    # draw every frame, however long it takes, so that a slow Mac gives the same result
    settings = parts / '.start'
    settings.write_text(settings.read_text().replace('realtime on', 'realtime off'))
    script = (f'import runpy\ntest = runpy.run_path({str(Path(__file__).resolve())!r}, '
              "run_name='in TouchDesigner')\n\ndef onFrameStart(frame):\n    test['on_frame']()\n").encode()
    (parts / 'project1').mkdir(exist_ok=True)
    (parts / 'project1/test.n').write_text(
        'DAT:execute\ntile 0 900 130 90\nflags =  parlanguage 0\nend\n')
    (parts / 'project1/test.parm').write_text('?\nframestart 0 on\nlanguage 0 python\n?\n')
    (parts / 'project1/test.text').write_bytes(
        b'2\n*' + struct.pack('>6I', 1, 1, 1, 1, 2, len(script)) + script)
    with open(folder / 'test.toe.toc', 'a') as listing:
        listing.writelines(f'project1/test.{part}\n' for part in ('n', 'parm', 'text'))
    tool('toecollapse')
    return folder / 'test.toe'


def main():
    if not (APP / 'MacOS/TouchDesigner').exists():
        sys.exit(f'TouchDesigner is not at {APP.parent}. Say where it is like this: '
                 'TOUCHDESIGNER=/path/to/TouchDesigner.app make render')
    with tempfile.TemporaryDirectory() as temp:
        out = Path(sys.argv[1] if len(sys.argv) > 1 else temp).resolve()
        out.mkdir(parents=True, exist_ok=True)
        (out / 'results.json').unlink(missing_ok=True)
        window = subprocess.Popen(
            [APP / 'MacOS/TouchDesigner', make_project(Path(temp))],
            env={**os.environ, 'RENDER_TEST_OUT': str(out)},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            window.wait(timeout=180)
        except subprocess.TimeoutExpired:
            window.terminate()
        if not (out / 'results.json').exists():
            sys.exit('TouchDesigner closed before the end, so there is no result.')
        found = json.loads((out / 'results.json').read_text())
    names = dict.fromkeys(name for _, name, _ in found)      # some are checked several times
    for name in names:
        wrong = [detail for ok, n, detail in found if n == name and not ok]
        print('FAIL' if wrong else 'pass', name, *(f'\n       {detail}' for detail in wrong))
    failed = sum(not ok for ok, _, _ in found)
    print(f'{len(found) - failed} of {len(found)} checks pass')
    sys.exit(bool(failed))


if __name__ == '__main__':
    main()

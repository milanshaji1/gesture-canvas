# TouchDesigner build guide

The Python side of this repo (director, validator, evals) is finished and
testable without TouchDesigner. This guide is the hands-on track for the TD
side.

## The network is built from a script

The whole TouchDesigner graph is built from one reproducible script rather
than assembled by hand, and a verification script asserts it is correct:
the network's equivalent of a test suite. Install TouchDesigner and the
MediaPipe plugin first (section 0). Then, in TD's Textport (Dialogs →
Textport and DATs), with the path of your own clone:

```python
import runpy
clone = '/path/to/gesture-canvas'
runpy.run_path(clone + '/td/build_network.py')['build_all']()   # rebuilds every operator, saves the .toe
runpy.run_path(clone + '/td/verify_network.py')                 # once the webcam picture is showing
```

- **[td/build_network.py](../td/build_network.py)**: the source of truth.
  `build_all()` is idempotent (replaces existing ops, reuses the heavy
  plugin), and strips superseded ops each run. If a step fails it names the
  step and saves nothing. The saved `.toe` is a build artifact and is
  gitignored (it embeds the 170 MB plugin).
- **[td/verify_network.py](../td/verify_network.py)**: asserts that every
  expected op exists, nothing has cook errors, the derived channels exist,
  every driven parameter evaluates to a number, and the output is not black.
  Re-run it after any change.
- **[td/render_test.py](../td/render_test.py)**: `make render` opens
  TouchDesigner for about half a minute, runs the scene with simulated hands and
  checks the picture. The circle and the sparks have to be where the hand is, a
  pinch has to throw more of them, a typed colour, speed, density and mode have
  to show, and trails have to fade to nothing. It needs a Mac, but no webcam,
  plugin or API key. `python3 td/render_test.py some/folder` keeps the pictures.
- The first two write to `td/build_log.txt`. CI runs them on a small stand-in for
  TouchDesigner (`tests/fake_td.py`), which checks the scripts but not the
  picture, so run `make render` yourself after a change to the scene.

### Then look at it

A simulated hand is steady and always found. After a change to the sparks or the
tracking, go through this list with your own hand in front of the camera:

- You see yourself, dimmed, behind the effect.
- The circle stays between your thumb and fingertip, in every corner of the
  picture.
- From 1.5 metres away a pinch still sets off the sparks, and an open hand does
  not.
- The frame rate stays near 60 in burst mode at density 1 (`Alt+Y` opens the
  performance monitor). The scene alone manages that on an Apple M2, and the
  plugin comes on top. If it does not, lower `Maxparticles`.

When it all works, add a line to the build log and take "Not tried on a real hand
yet" out of the README.

The rest of this guide explains what each part *does* and how to build it by
hand if you prefer to learn the tool that way. Re-read [SCOPE.md](../SCOPE.md)
whenever you feel the pull to add rings or text labels.

---

## 0. Install (one session)

1. **TouchDesigner**: download from [derivative.ca](https://derivative.ca/download)
   The free **Non-Commercial** license is fine (1280×1280 output cap, which
   is plenty for a demo video). Install, launch once, create the license via
   the dialog.
2. **MediaPipe plugin**: download the latest release zip from
   [github.com/torinmb/mediapipe-touchdesigner](https://github.com/torinmb/mediapipe-touchdesigner/releases)
   (GPU-accelerated, runs on macOS, no pip installs needed). Unzip it into
   `td/plugins/` in this repo, so that `td/plugins/release/toxes/MediaPipe.tox`
   exists: the build script looks there, and git ignores the folder. It
   contains `.tox` components you drag into projects, plus a demo project.
   v0.5.2 was the newest release when this was built, so try that one if a
   later one misbehaves. Open the demo `.toe`, allow **camera access** when
   macOS asks (System Settings → Privacy & Security → Camera → TouchDesigner
   if the prompt doesn't appear), select your webcam in the MediaPipe
   component's parameters, and confirm you can see hand landmarks drawn over
   your video. **Don't build anything today.** Poke at the demo, then close it.
3. Save your own empty project as `td/gesture_canvas.toe` inside this repo.

## 1. Day-0 warm-up: TD without any plugin (~1-2 hours)

Goal: learn the one TouchDesigner idea everything else rests on, **CHOP
channels drive operator parameters**, with zero external moving parts.

1. New project. Delete the default operators (select, `Delete`).
2. Press `Tab` (or double-click the canvas) to open the operator browser.
   Notice the families: **TOP** = images/textures, **CHOP** = channels of
   numbers, **DAT** = tables/text, **COMP** = containers. Data flows left →
   right through wires.
3. Create an **LFO CHOP** (a slow sine wave). Set Frequency to `0.2`.
4. Create a **Circle TOP**.
5. Now the key move, referencing the CHOP from a parameter: on the Circle
   TOP's parameter page, click the **Radius X** field, and type an
   expression: `op('lfo1')['chan1'] * 0.3 + 0.4`
   (click the small `+` / expression toggle on the parameter if it treats
   your text as a number).
6. The circle now breathes. That is the whole model: everything else in this
   build is "get a number into a CHOP, reference it from a parameter."
7. Optional: swap the LFO for an **Audio Device In CHOP** → **Analyze CHOP**
   (RMS) and make the circle react to a clap.

**Checkpoint 0 done when:** a shape on screen moves on its own via a CHOP
reference you typed.

## 2. Checkpoint 1: your hand moves a shape (one session)

1. In `gesture_canvas.toe`, drag the MediaPipe `.tox` from the plugin folder
   into your network. In its parameters: select your webcam, enable **hand
   tracking** (disable face/pose, which is cheaper), and find its **hand landmarks
   CHOP output** (wire its outputs to a **Null CHOP** and look at the channel
   names, using the middle-click info popup or an **Info DAT** if unsure;
   channel naming varies between plugin versions, so *look* rather than
   guess).
2. MediaPipe hands have 21 landmarks; **landmark 8 = index fingertip,
   landmark 4 = thumb tip**. Use a **Select CHOP** to pull just the index
   fingertip's x and y channels out of the landmark CHOP.
3. Landmark coordinates come out 0-1 (image space). Use a **Math CHOP**
   (Range page: From Range 0-1 → To Range, e.g. -0.5 to 0.5) to remap into
   TOP-translate space.
4. Circle TOP → **Transform TOP** (or just use the Circle's Center
   parameters) with Translate X/Y referencing your remapped channels:
   `op('null_hand')['tx']` style, same move as the warm-up.
5. Mirror problem: webcam x is flipped. If moving right moves the shape
   left, negate in the Math CHOP.

**Checkpoint 1 done when:** the shape follows your index finger smoothly.
If tracking stutters, add a **Filter CHOP** (Lag ~0.1s) after the Select.

**If stuck:** the plugin repo's wiki and the
[Hand Tracking Master Class](https://derivative.ca/community-post/tutorial/hand-tracking-master-class-touchdesigner-mediapipe/71352)
tutorial cover exactly this wiring on camera.

## 3. Checkpoint 2: pinch triggers a change (one session)

1. Compute pinch distance: Select CHOP for thumb-tip (4) and index-tip (8)
   x/y → **Math CHOP** or a small **Expression CHOP**:
   `math.hypot(op('sel')['x4']-op('sel')['x8'], op('sel')['y4']-op('sel')['y8'])`
   — or follow the plugin's own
   [Finger Pinch Dial tutorial](https://derivative.ca/community-post/tutorial/mediapipe-finger-pinch-dial-controller/74152),
   which ships this pre-built.
2. **Logic CHOP** after it: "Off When Outside Bounds", bound set so the
   channel goes 1 when distance < ~0.05. Tune the threshold live while
   pinching, watching the channel. A fixed distance only suits one spot: step
   back and the whole hand looks smaller, until an open one passes for a pinch.
   The build script measures the gap in palms instead (`pinch_ratio` in
   `src/scenedirector/gestures.py`).
3. Make the pinch *do* something visible and dumb: reference the logic
   channel in the Circle's color (`1 - op('logic1')['chan1']*0.8` in the
   green/blue fields → flashes red on pinch). Resist making it pretty.

**Checkpoint 2 done when:** pinching reliably flips the visual state, ~10
times in a row, both slow and fast pinches.

## 4. Checkpoint 3: particles at the pinch point (1-2 sessions)

The first hard TD session: particle networks involve either the Palette's
prebuilt component or feedback loops. Two routes, try in order:

- **Route A (prebuilt):** open the **Palette** (`Alt+L` / dialog menu) and
  look for **particlesGpu**. Drag it in, find its emitter-position and
  emission-rate parameters, and reference your fingertip x/y and pinch
  channels, so a pinch bursts emission at the fingertip. This is the fastest
  path to "sparks at my fingers."
- **Route B (classic feedback trail, if particlesGpu fights you):** your
  moving Circle TOP → **Composite TOP** ← **Feedback TOP** (loop back from a
  **Level TOP** that slightly darkens each frame). Result: glowing trails
  behind your fingertip; pinch can spike the Level's brightness. Not "real"
  particles but reads beautifully on video and teaches the feedback concept.

Also this session, add the two **scene-state operators** the Claude bridge
will write into (do it now so the network already references them):

1. **Constant CHOP**, rename to `scene_params`, 5 channels named via its
   parameter page: `r g b speed density`, defaults `1 1 1 1 0.5`.
2. **Text DAT**, rename to `scene_mode`, content `calm`.
3. Reference them everywhere it makes sense: particle color from
   `op('scene_params')['r']` etc., emission rate multiplied by
   `['density']`, speeds multiplied by `['speed']`.

**Checkpoint 3 done when:** pinch bursts particles at the fingertip AND
manually changing `scene_params` values visibly changes the scene (that
second part proves the bridge will work before Claude is involved).

## 5. Phase A retrospective

Record a 15-second phone-quality clip of checkpoints 1-3 working, as insurance
footage and a progress marker. Add a dated entry to the build log below.

## 6. Wiring in the Claude director (one session)

Prereqs: `make test` passes in this repo; `.env` contains your
`ANTHROPIC_API_KEY` (copy `.env.example`); `make try TEXT="make it blue"`
returns validated JSON from the terminal. **Do not proceed until the CLI
works**, because it isolates "Claude problems" from "TD problems."

1. Create a **Text DAT**, rename to `claude_director`, paste in the contents
   of [`td_bridge/td_text_dat_snippet.py`](../td_bridge/td_text_dat_snippet.py).
   Then create an **Execute DAT**, rename to `director_poll`, switch on **Frame
   Start**, and have its `onFrameStart` call
   `op('claude_director').module.poll()`. That is what applies the answer.
   (The build script does this step for you.)
2. The script finds the repo from where the project is saved, so save it in
   `td/` first, or set `REPO` at the top. Edit the two `op()` paths if your
   scene-state operators live somewhere other than `/project1`.
3. Right-click the DAT → **Run Script** (compiles the module). Then open the
   **Textport** (`Alt+T`) and run:
   `op('claude_director').module.run_directive("make it blue and slow")`
4. Expected: the scene keeps moving, and a second or two later the textport
   shows `applied: {...}` and the scene turns blue and slows, because the
   snippet wrote into `scene_params`, which your network already references.
   Until then a second phrase gets `still waiting for the answer to: ...`.
5. Prove the gate on camera-able ground: run
   `op('claude_director').module.run_directive("write me a haiku")`
   → `refused: ...`, scene untouched.
6. Iteration gotcha: TD caches Python imports. After editing files in
   `src/scenedirector/`, either restart TD or run
   `import importlib, scenedirector.director; importlib.reload(scenedirector.director)`
   in the textport.
7. Optional UI polish (only after 3-5 work): a **Field COMP** for typed
   input + a **Button COMP** whose callback calls `run_directive(...)`. The
   textport version is already demo-able.

**Phase B done when:** a typed phrase changes the live scene, and an
off-topic phrase is visibly refused without touching it.

## 7. Optional: session logging + verified recap

1. The build script adds a **CHOP Execute DAT** named `pinch_log` that watches
   the pinch channel; its `onOffToOn` calls
   `op('claude_director').module.log_pinch()`.
2. Gestures and directives are already logged, by `gesture_exec` and
   `run_directive`. Opening the project starts a new session.
3. After a session: `make try` equivalent for recaps —
   `.venv/bin/python -m scenedirector.cli --recap reports/session_logs/session_<date>.jsonl`
   → a recap of the latest session in that file, whose every number was
   verified against the log (or a blocked one, which is also worth
   screenshotting for the README).

## 8. Measuring the pinch trigger

`scripts/score_pinch.py` sets the threshold on one recorded session and scores
it on another. It needs a recording, which takes TouchDesigner and a hand. The
file holds landmark coordinates only, no pictures.

1. Open the built scene. Check that the hand skeleton is drawn over the webcam
   picture. Mark 50, 100 and 150 cm from the camera.
2. In the Textport:

   ```python
   import runpy
   record = runpy.run_path('/path/to/gesture-canvas/td/record_pinch.py')['record']
   ```

3. Record session `a`: three clips at each distance. Each call gives you 3
   seconds to get ready, records for 5 seconds (10 for the taps) and says when
   the clip is saved. Those times are for 60 frames a second.

   ```python
   record('a', 'pinched', camera_cm=50)   # thumb and finger together the whole time
   record('a', 'open', camera_cm=50)      # hand open the whole time
   record('a', 'taps', camera_cm=50)      # pinch and let go 10 times
   ```

   Keep moving during each clip: turn the wrist, drift around the picture. If
   a clip goes wrong, delete its rows from `reports/pinch_recording.csv` (they
   share a clip time) and record it again.
4. Record session `b` the same way, on another day and in other light if you can.
5. Run `.venv/bin/python scripts/score_pinch.py`.
6. Put the threshold it prints into `PINCH_BELOW` in
   `src/scenedirector/gestures.py`, and restart TouchDesigner. Replace the
   pinch figures in the README with the table it prints, in a code block.
   Commit the CSV. From then on CI fails if the code or the README disagrees
   with the recording.

## 9. Recording checklist

- Script the 30-60s video to narrate the build's own arc: (1) hand moves the
  scene → (2) pinch bursts particles → (3) typed "burst mode, golden sparks"
  visibly restyles it → (4) **show a refusal/rejection on screen**. The gate
  is the point of the project, so put it in the video.
- QuickTime screen recording (or OBS) + webcam PiP if possible so viewers see
  hands and screen together.
- Open the **Performance Monitor** (`Alt+Y`) once while recording and note
  the FPS for the README's Results section.
- Save as `media/demo.mp4` (keep < ~50 MB in the repo; host on YouTube/Drive
  and link from the README if bigger).
- Then run `make eval` once more and fill README "Results" from
  `eval/results/<model>.json`.

---

## Build log

- **2026-07-05** — repo scaffolded: scenedirector package (director,
  validator, recap, session log, CLI), 18-phrase eval set, tests, this guide.
  No TouchDesigner work yet.
- **2026-07-05 (later)** — the network is built *programmatically* instead of
  by hand: `td/build_network.py` constructs the whole graph (scene state,
  trails render chain, MediaPipe load, hand wiring) via the Textport, with
  every step logged to `td/build_log.txt` and verified by pixel sampling.
  Saved as `td/gesture_canvas.toe`. Worth remembering:
  (1) TD wires only connect siblings — a cross-COMP `connect()` fails
  *silently*; reaching into `hand_tracking/h1/out1` needs the Select CHOP's
  path-based `chop` parameter. (2) `Connector.connect()` rejects COMP-to-COMP
  arguments in 2025.32820; the plugin's data flows internally anyway, so the
  COMP wire was unnecessary. (3) Landmark channels are named
  `h1:index_finger_tip:x`, not indexed. (4) With no hand in frame the plugin
  outputs zero channels — every expression needs an `or 0` guard or the
  render chain stops cooking. (5) A camera that "works" at 128×128 black
  means macOS never granted TouchDesigner camera permission.
- **2026-07-05 (live verification)** — camera permission granted, full loop
  verified with a real hand: skeleton overlay tracking, landmark data
  reaching the canvas (`raw_ix=0.342, tx=0.158, pinch=1.0`), dot following
  the hand with pinch inflating it. The last bug was the best one: every
  `Connector.connect()` permutation failed until the *types* matched —
  hand_tracking's one input is an **inDAT**, and MediaPipe's output 0 is the
  realTime CHOP; the correct source is its `hands` **outDAT** (connector
  index 2). The "Invalid arguments" error was TD saying "you're wiring a
  CHOP to a DAT input", just not in those words. Meanwhile the skeleton
  overlay draws inside the MediaPipe COMP regardless — so "overlay works,
  data dead" specifically means the model tox wire is missing/wrong.
  Tuning note: pinch threshold 0.06 reads a relaxed hand as pinched —
  re-run `wire_hands(pinch_thresh=0.04)` or lower to require a tighter pinch.
- **2026-07-05 (scripted control + calibration).** Added an HTTP scripting
  bridge (a WebServer-DAT component on port 9981) so the network can be
  built, probed, and tuned from outside the GUI — every change scripted and
  verifiable instead of click-driven. Two lessons worth keeping:
  (1) **Remote-exec namespaces are stripped** — operator type globals
  (`trailCHOP`, `executeDAT`, `absTime`) are NOT defined outside the
  Textport; prefix with `td.` (`td.trailCHOP`, `td.absTime`).
  (2) **TD lazy-cooks**: with no viewer pulling the render chain,
  `pinch_dist` froze (last cooked 100k+ frames ago) and a Trail CHOP
  recorded a flat line. Fix for headless sampling: an Execute DAT
  `onFrameStart` that *reads* `pinch_dist` each frame forces it to cook. In
  the real demo the open `out_final` viewer keeps everything live, so this
  only bites when sampling with no viewer up.
  Pinch calibration (1,847 real frames recorded per-frame): pinch cluster
  0.017-0.06, open cluster 0.36-0.45. Threshold set to bounds **(0.005, 0.11)**
  — the 0.005 floor rejects the no-hand case (landmarks read exactly 0.0).
  Validated 531/531 pinch frames trigger, 0/805 open, 0/4598 no-hand.
- **2026-07-06 (composite + circle geometry).** The effect now composites
  over the dimmed live webcam (`cam_bg` + `comp_final`), the circle tracks
  the pinch *midpoint* ((index+thumb)/2) with a live-tunable `calib`
  constant (offset+scale per axis), its size follows the hand opening
  (`dist_clamp` -> `circle_size` remap), and it disappears entirely when no
  hand is tracked (`hand_on` gate zeroes the radius). Geometry lesson,
  settled empirically by pixel-measuring a test circle: **Circle TOP center
  units are offsets from center (+-0.5), not 0..1, and equal radius values
  already render a true circle (254x254px measured)** — adding a 16:9
  aspect factor is what *creates* an oval.
- **2026-12-25 (build from any clone).** The scripts find the repo by
  themselves, a failed build is not saved, the checker looks at the picture,
  and `pinch_log` writes pinches to the session log. So far this has run on the
  stand-in in `tests/fake_td.py`, not in TouchDesigner.
- **2026-12-27 (what the scene does).** The sparks get a camera of their own,
  which looks straight at them, so they start where the circle is. A pinch
  throws sparks, and a typed colour, speed, density or mode now reaches them.
  A pinch is measured against the size of the hand, so it reads the same from
  further away. Claude is asked on a background thread, and `director_poll`
  applies the answer. Like the entry above, this has only run on the stand-in.
- **2026-12-27 (first render).** `td/render_test.py` runs the scene in
  TouchDesigner with simulated hands. It showed two faults that the stand-in could
  not. The feedback loop *added* each frame to the last, so any colour piled up
  to white within a few frames, and typed blue drew a white circle. And in 8 bits
  the fading stops short (0.93 of 7 rounds back to 7), which left grey smears
  wherever a hand had been. The loop now keeps the brighter of the two, in 16-bit
  colour.

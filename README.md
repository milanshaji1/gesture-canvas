# gesture-canvas: a hand-driven particle scene with a schema-verified LLM scene director

[![tests](https://github.com/milanshaji1/gesture-canvas/actions/workflows/test.yml/badge.svg)](https://github.com/milanshaji1/gesture-canvas/actions/workflows/test.yml)

Type *"burst mode with golden yellow sparks"* and Claude turns it into settings
for a live scene. The reply has to pass a strict schema check before anything
is applied. If it fails, Claude gets one more try, and after that nothing
changes. The scene is built in TouchDesigner. It follows your hand through a
webcam, and a fist, an open palm or a peace sign switches its mode.

![A simulated hand drags a trail of sparks across a dark picture. They thicken and turn gold after the phrase "burst mode with golden yellow sparks", then blue after "make it blue and slow".](docs/scene.gif)

*Rendered in TouchDesigner. The hand is simulated and the replies are written by
hand, so there is no webcam or API key behind this clip.*

## Try it in a minute

You need Python 3.11 or later. You do not need TouchDesigner, a webcam or an
API key.

```bash
git clone https://github.com/milanshaji1/gesture-canvas
cd gesture-canvas
make setup demo
```

```
The model replies are written by hand, so this needs no API key.
The checks are the ones that run live.

"burst mode with golden yellow sparks"
  model     {"mode": "burst", "color": [1.0, 0.84, 0.0]}
  applied   {"mode": "burst", "color": [1.0, 0.84, 0.0]}

"cover it in glitter"
  model     {"glitter": 0.9}
  check     glitter: unknown parameter 'glitter' - not in the schema
  model     {"density": 0.9}
  applied   {"density": 0.9}

"go as fast as you can"
  model     {"speed": 9000}
  check     speed: speed=9000 outside allowed range [0.1, 5.0]
  model     {"speed": "maximum"}
  check     speed must be a number, got str
  blocked   nothing changes

"what's the weather in Brisbane tomorrow?"
  model     {"refusal": "not about the scene"}
  refused   nothing changes

scene now: {"color": [1.0, 0.84, 0.0], "speed": 1.0, "density": 0.9, "mode": "burst"}

a recap of reports/session_logs/session_20260710.jsonl
  model     You pinched 12 times in {{163.3|duration_s}} seconds.
  check     12: figure written without a valid citation
  model     You made {{3|n_events}} gestures in {{163.3|duration_s}} seconds.
  shown     You made 3 gestures in 163.3 seconds.
```

## How it works

```
  EVERY FRAME, no LLM
  webcam ─► MediaPipe hand tracking ─► hand position, pinch, gesture ─► scene
                                                                          ▲
  WHEN SOMEONE TYPES                                                      │
  phrase ─► Claude ─► schema check ─► passes ─► new settings ─────────────┘
              ▲            │
              └─ one retry ┴─► fails twice ─► blocked, nothing changes
```

- **One schema** (`src/scenedirector/schema.py`) writes the prompt and drives
  the checks, so what the model is told and what is enforced cannot drift
  apart. One bad field rejects the whole reply.
- **Recaps are checked too.** Gestures, pinches and phrases are logged. Every
  figure in a recap has to name the statistic it came from, and a figure that
  is wrong or has no source blocks the recap.
- **The eval set** is 18 hand-written phrases: 14 scene changes, one far out of
  range and three that should be refused. They are scored by rule, with cost
  and latency for each.

The idea comes from [Dispatch](https://github.com/milanshaji1/dispatch), where
an LLM's figures are checked against a database before a brief is published.
Here there is no database, so the check is a fixed schema.

## Results

- **Eval set**: not run yet. `make eval` writes accuracy, cost and latency to
  `eval/results/<model>.json`. No figure appears here until it comes from there.
- **Frame rate**: 60 a second on an Apple M2 with simulated hands, in burst mode
  at full density too. Not measured with the tracking plugin running.
- **Pinch trigger**: not measured yet. Thumb and fingertip count as a pinch
  when they are closer than 0.4 palms, which is only a starting value.
  `scripts/score_pinch.py` sets and scores it once there is a
  [recording](docs/TOUCHDESIGNER_BUILD_GUIDE.md#8-measuring-the-pinch-trigger).
- **The trigger before it** went by the gap in the picture alone, which shrinks
  as you step back. On 5 July 2026 it was on in 531 of 531 video frames
  labelled as a pinch, and in 0 of 805 frames of an open hand. These are
  frames, not pinches. The number of pinches and the distance from the camera
  were not written down, and the recording is not in the repo, so the check
  cannot be repeated. The [build log](docs/TOUCHDESIGNER_BUILD_GUIDE.md#build-log)
  gives 1,847 frames for setting the threshold and 5,934 for the check (those
  two counts, and 4,598 with no hand in view). It does not say how the two
  relate.

## Run the rest

```bash
make test                             # needs no key
cp .env.example .env                  # add your ANTHROPIC_API_KEY
make try TEXT="make it blue and slow"
make eval
```

With TouchDesigner on a Mac, `make render` runs the scene with simulated hands
and checks what it draws. To use your own hand you also need a webcam and a free
plugin. Start with the [build guide](docs/TOUCHDESIGNER_BUILD_GUIDE.md).

## Decisions and limitations

- **No LLM in the frame loop.** A call per gesture would lag, so Claude only
  answers typed phrases. It does that in the background, and the scene keeps
  moving until the answer comes.
- **Not tried on a real hand yet.** I last ran the scene with a webcam in July
  2026. Since then the sparks line up with your hand, fly out when you pinch, and
  take the colour, speed and density you type. The pinch trigger and the
  background calls are new too. All of that passes in TouchDesigner with
  simulated hands. How well it follows a real one is still to be seen, and there
  is a [checklist](docs/TOUCHDESIGNER_BUILD_GUIDE.md#then-look-at-it) for it.
- **I wrote the eval answers.** "Blue" means a blue channel of at least 0.6
  that is at least 0.25 above red and green. Changing something the phrase did
  not ask for is a fail. The rules are in `eval/phrases.jsonl`.
- **The check covers values, not taste.** A reply can pass and still look ugly.
- **Speed first.** The default model is `claude-haiku-4-5`, because someone is
  standing there waiting. To see what that costs in accuracy, set
  `SCENEDIRECTOR_MODEL` and run the eval again.

## Repo map

```
src/scenedirector/   schema, checks, Claude call, session log, recap, demo
eval/                the 18 phrases and their scorer
tests/               with stand-ins for the Claude API and TouchDesigner
td/                  builds, checks and renders the TouchDesigner network
td_bridge/           what runs inside it: gestures each frame, typed phrases
scripts/             scores the pinch trigger on a recording
docs/                TouchDesigner build guide and build log
reports/             the log of one session, used by the demo
```

---
*Built by [Milan Shaji](https://linkedin.com/in/milan-shaji). QUT Data
Science / Business (Entrepreneurship & Innovation).*

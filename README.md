# gesture-canvas: a hand-driven particle scene with a schema-verified LLM scene director

[![tests](https://github.com/milanshaji1/gesture-canvas/actions/workflows/test.yml/badge.svg)](https://github.com/milanshaji1/gesture-canvas/actions/workflows/test.yml)

A natural-language-to-parameter interface where an LLM's output is
schema-validated and rejected before it is applied to a running system,
demonstrated in a real-time generative graphics environment. Built in
TouchDesigner, driven by webcam hand tracking: pinch your fingers and
particles burst at the fingertip; type *"burst mode with golden yellow
sparks"* and Claude translates it into scene parameters that only reach the
render **after** passing a strict schema gate.

> This is the same verification discipline as
> [Dispatch](https://github.com/milanshaji1/dispatch), where an LLM
> analyst's every cited figure is re-executed against a database before a
> brief publishes, generalised to a domain with no database. Here the
> verification target is a fixed parameter schema instead of a SQL
> re-execution: unknown parameters, wrong types, out-of-range values, or
> malformed JSON reject the whole directive.

## Try it in a minute

This needs Python 3.11 or later. It does not need TouchDesigner, a webcam or
an API key.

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

## Architecture

Two loops, deliberately decoupled:

```
        REAL-TIME LOOP (60 fps, no LLM anywhere in it)
  webcam ─► MediaPipe hand tracking ─► landmark/pinch CHOPs ─► particles
                                                    ▲
        DISCRETE DIRECTIVE PATH (user-initiated)    │ reads
  typed phrase ─► Claude (strict-JSON contract) ────┤
                        │                           │
                        ▼                    scene_params CHOP
                  VALIDATOR: schema check    scene_mode DAT
                  unknown field / bad type /
                  out of range ─► one repair
                  round ─► still bad = REJECTED
                  (nothing touches the render)
```

## Engineering

1. **Reject-before-apply.** The model's JSON is validated against a fixed
   schema (`src/scenedirector/schema.py` is the single source of truth for
   both the system prompt *and* the validator, so the stated contract and the
   enforced contract cannot drift). One failed field rejects the whole
   directive; one repair round is allowed, then it blocks. Proven by a seeded
   test: a hallucinated parameter must fail
   (`tests/test_validate.py::test_seeded_hallucinated_parameter_is_blocked`).
2. **A refusal contract.** Off-topic requests ("what's the weather
   tomorrow?") must be answered with `{"refusal": "..."}` and change nothing.
   The eval set measures this.
3. **A golden-set eval harness.** 18 hand-authored phrases (14 parameter
   directives, 1 range-clamping adversarial case, 3 refusal cases) scored
   deterministically with per-phrase cost and latency. Swap
   `SCENEDIRECTOR_MODEL` and re-run `make eval` for a measured accuracy/cost/
   latency tradeoff between models.
4. **Verified session recaps.** Gesture and directive events are logged to
   JSONL; the end-of-session recap cites every figure as
   `{{value|stat_key}}`, each checked against stats computed from the log;
   a recap with an unverified figure is blocked. Dispatch's daily brief runs
   the same gate over a different substrate.
5. **Cost and latency are tracked per call**, so every number reported here
   comes from a run rather than an estimate.

## Results

<!-- RESULTS:START — measured runs only -->
**Pinch trigger**: on 5 July 2026 it was on in 531 of 531 video frames
labelled as a pinch, and in 0 of 805 frames of an open hand. These are frames,
not pinches, and the number of pinches was not written down. Neither was the
distance from the camera, which matters because a hand further away looks
smaller. The [build log](docs/TOUCHDESIGNER_BUILD_GUIDE.md) gives 1,847 frames
for setting the threshold and 5,934 for this check: the two counts above, and
4,598 frames with no hand in view, which say nothing about the trigger. It does
not say whether the two sets overlap. The recording is not in the repo, so the
check cannot be repeated.

`scripts/score_pinch.py` is there to replace those figures. It sets the
threshold on one recorded session, scores it on another, and counts pinches as
well as frames. It still needs the recording
([steps](docs/TOUCHDESIGNER_BUILD_GUIDE.md#8-measuring-the-pinch-trigger)).

**Test suite**: 50 tests green in CI (schema invariants 4, validator/reject-gate 15,
mocked-API director contract 7, recap verification 5, gesture maths 19).

**LLM eval set**: not yet run. `make eval` scores the 18-phrase golden set and writes
`eval/results/<model>.json` (accuracy, total cost, mean latency); no accuracy or cost figure
appears here until it comes from that file. Frame rate likewise comes from
TouchDesigner's Performance Monitor during the recorded demo.
<!-- RESULTS:END -->

## Quick start (no TouchDesigner required)

The `scenedirector` package has zero TouchDesigner dependency: the whole
LLM/validation/eval pipeline runs and tests standalone:

```bash
make setup                          # venv + deps (requests + pytest only)
make test                           # schema, validator, director-contract, recap tests
cp .env.example .env                # add your ANTHROPIC_API_KEY
make try TEXT="make it blue and slow"
make eval                           # 18-phrase golden set -> eval/results/<model>.json
```

The TouchDesigner build (webcam, hand tracking, particles, wiring the
director in) is a separate, hands-on track:
**[docs/TOUCHDESIGNER_BUILD_GUIDE.md](docs/TOUCHDESIGNER_BUILD_GUIDE.md)**.

## Design decisions & limitations

- **The LLM is deliberately outside the real-time loop.** A per-gesture live
  Claude call was considered and rejected: real-time graphics need
  frame-rate responsiveness and an API round trip per gesture would visibly
  lag the interaction. The director acts only on discrete, user-initiated
  text commands; hand tracking never waits on the network.
- **Ground truth for the eval set is human-authored,** unlike Dispatch's
  golden set (computed from the warehouse), because there is no database here
  to compute it from. Expectations are constraint specs ("blue" = blue channel
  at least 0.6, and at least 0.25 above red and green) that accept any
  reasonable reading of an inherently fuzzy phrase. Changing anything the
  phrase did not ask for is a fail. The specs are versioned in
  `eval/phrases.jsonl` for anyone to audit.
- **Out-of-range requests clamp; off-topic requests refuse.** "Speed of a
  million" becomes the schema maximum (5.0); "write me a haiku" changes
  nothing. Both behaviours are part of the prompt contract and both are
  measured in the eval set.
- **The validator checks values, not aesthetics.** A directive can validate
  perfectly and still look ugly. The gate guarantees only that nothing
  out-of-contract reaches the render. (Dispatch has the same boundary:
  figures verify, narrative quality is a separate problem.)
- **Latency-first model choice.** Default is `claude-haiku-4-5` because a
  person is standing at the canvas waiting; the eval harness exists precisely
  to check what that choice costs in accuracy.

## Repo map

```
src/scenedirector/   schema (single source of truth), director (Claude call +
                     repair round), validator (reject-before-apply), session
                     log, verified recap, CLI - zero TD dependency, fully
                     pytest-able
td/                  builds the TouchDesigner network from a script, and
                     checks the result
scripts/             scores the pinch trigger on a recording
td_bridge/           the two scripts that run inside that network: gestures
                     each frame, and typed directions
eval/                18-phrase golden set + deterministic scorer
                     -> results/<model>.json
tests/               schema invariants, seeded-bad-output gate tests,
                     mocked-API director contract, recap verification
docs/                step-by-step TouchDesigner build guide + running build log
reports/             the log of one session, used by the demo
```

---
*Built by [Milan Shaji](https://linkedin.com/in/milan-shaji). QUT Data
Science / Business (Entrepreneurship & Innovation). Companion project to
[Dispatch](https://github.com/milanshaji1/dispatch).*

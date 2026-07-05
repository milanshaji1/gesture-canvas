# 🖐️ gesture-canvas — a hand-driven particle scene with a schema-verified LLM scene director

[![tests](https://github.com/milanshaji1/gesture-canvas/actions/workflows/test.yml/badge.svg)](https://github.com/milanshaji1/gesture-canvas/actions/workflows/test.yml)

**A natural-language-to-parameter interface where an LLM's output is
schema-validated and rejected before it is applied to a running system** —
demonstrated in a real-time generative graphics environment. Built in
TouchDesigner, driven by webcam hand tracking: pinch your fingers and
particles burst at the fingertip; type *"burst mode with golden yellow
sparks"* and Claude translates it into scene parameters that only reach the
render **after** passing a strict schema gate.

> This is the same verification discipline as
> [GridPulse](https://github.com/milanshaji1/gridpulse) — where an LLM
> analyst's every cited figure is re-executed against a database before a
> brief publishes — generalised to a domain with **no database**. Here the
> verification target is a fixed parameter schema instead of a SQL
> re-execution: unknown parameters, wrong types, out-of-range values, or
> malformed JSON reject the whole directive. Trust the schema, not the model.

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

## Why this isn't just a VFX demo

1. **Reject-before-apply.** The model's JSON is validated against a fixed
   schema (`src/scenedirector/schema.py` is the single source of truth for
   both the system prompt *and* the validator, so the stated contract and the
   enforced contract cannot drift). One failed field rejects the whole
   directive; one repair round is allowed, then it blocks. Proven by a seeded
   test: a hallucinated parameter must fail
   (`tests/test_validate.py::test_seeded_hallucinated_parameter_is_blocked`).
2. **A refusal contract.** Off-topic requests ("what's the weather
   tomorrow?") must be answered with `{"refusal": "..."}` and change nothing
   — measured in the eval set, not assumed.
3. **A golden-set eval harness.** 18 hand-authored phrases (14 parameter
   directives, 1 range-clamping adversarial case, 3 refusal cases) scored
   deterministically with per-phrase cost and latency — swap
   `SCENEDIRECTOR_MODEL` and re-run `make eval` for a measured accuracy/cost/
   latency tradeoff between models.
4. **Verified session recaps.** Gesture and directive events are logged to
   JSONL; the end-of-session recap cites every figure as
   `{{value|stat_key}}`, each checked against stats computed from the log —
   a recap with an unverified figure is blocked. Same gate as GridPulse's
   daily brief, different substrate.
5. **Cost and latency are tracked per call**, so every number reported here
   is measured, not estimated.

## Results

<!-- RESULTS:START — filled by measured runs only; run `make eval` -->
*Not yet measured. `make eval` writes `eval/results.json` (accuracy, total
cost, mean latency); frame rate comes from TouchDesigner's Performance
Monitor during the recorded demo. No number appears here or in
RESUME_BULLETS.md until it comes from one of those two sources.*
<!-- RESULTS:END -->

## Quick start (no TouchDesigner required)

The `scenedirector` package has **zero TouchDesigner dependency** — the whole
LLM/validation/eval pipeline runs and tests standalone:

```bash
make setup                          # venv + deps (requests + pytest only)
make test                           # schema, validator, director-contract, recap tests
cp .env.example .env                # add your ANTHROPIC_API_KEY
make try TEXT="make it blue and slow"
make eval                           # 18-phrase golden set -> eval/results.json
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
- **Ground truth for the eval set is human-authored,** unlike GridPulse's
  golden set (computed from the warehouse) — there is no database here to
  compute it from. Expectations are constraint specs ("blue" = blue channel
  ≥ 0.7, red ≤ 0.4) that accept any reasonable reading of an inherently
  fuzzy phrase, and they're versioned in `eval/phrases.jsonl` for anyone to
  audit.
- **Out-of-range requests clamp; off-topic requests refuse.** "Speed of a
  million" becomes the schema maximum (5.0); "write me a haiku" changes
  nothing. Both behaviours are part of the prompt contract and both are
  measured in the eval set.
- **The validator checks values, not aesthetics.** A directive can validate
  perfectly and still look ugly — the gate guarantees nothing out-of-contract
  reaches the render, not that the result is beautiful. (GridPulse has the
  same boundary: figures verify, narrative quality is a separate problem.)
- **Latency-first model choice.** Default is `claude-haiku-4-5` because a
  person is standing at the canvas waiting; the eval harness exists precisely
  to check what that choice costs in accuracy.

## Repo map

```
src/scenedirector/   schema (single source of truth), director (Claude call +
                     repair round), validator (reject-before-apply), session
                     log, verified recap, CLI - zero TD dependency, fully
                     pytest-able
td_bridge/           the one thin file that knows TouchDesigner op() paths -
                     pasted into a Text DAT, ~50 lines
eval/                18-phrase golden set + deterministic scorer -> results.json
tests/               schema invariants, seeded-bad-output gate tests,
                     mocked-API director contract, recap verification
docs/                step-by-step TouchDesigner build guide + running build log
media/               demo video
```

---
*Built by [Milan Shaji](https://linkedin.com/in/milan-shaji) — QUT Data
Science / Business (Entrepreneurship & Innovation). Companion project to
[GridPulse](https://github.com/milanshaji1/gridpulse).*

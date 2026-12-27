# Scope contract

Written before opening TouchDesigner, to be checked against every time the
tool starts being fun and the original idea (two-hand vector lines, orbiting
3D rings, floating text labels) starts whispering.

## Phase A minimum (this is the whole of Phase A)

> **One hand. One landmark driving position. One pinch triggering one
> effect. No second hand, no rings, no text labels, no state machine.**

Built as three checkpoints, each independently demoable:

1. A shape on screen visibly follows one hand landmark's X/Y.
2. A pinch (thumb tip - index tip) triggers one visible discrete change.
3. The discrete change becomes a particle burst at the pinch point.

## Phase B minimum

A typed phrase changes particle colour/speed/density live, and a malformed
or off-topic phrase is **visibly rejected** — nothing applied, no crash.

## Amendment rule

Nothing gets added to scope until the demo video of the *current* scope is
recorded and saved in `media/`. Ideas that show up before then go in the
list below instead of into the .toe file:

- [ ] (parking lot — write ideas here, don't build them)

## Amendments

- **2026-07-10**: a second hand was added, and the distance between the hands
  zooms the trails and sparks. A gesture classifier was added too: an open
  palm, a fist or a peace sign switches the mode. Both went in before the demo
  video was recorded, so this broke the rule above.

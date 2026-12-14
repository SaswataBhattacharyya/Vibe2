# Build step 3 trial · one brief, two styles

**Goal.** Show that the stage packs and profiles direct. The same brief, directed once as suspense and once as comedy, should give two shot boards that differ for reasons you can name. Two agents given the same style should give similar boards.

**Who runs it.** You, with any two hosts. Every approval is yours. No image, audio, video or GPU generation; the trial stops at the shot board (step 03).

**Before you start**

- [ ] Sol's step 3 work is merged: `new_production.py`, `profile.py`, the beat fields, `check_slots.py`.
- [ ] `config/local.json` has `productions_root`.

## Setup

Create two productions from the same brief:

```bash
python3 vibe2/scripts/new_production.py lm-suspense --from-example lion-and-mouse-full --steps 01
python3 vibe2/scripts/new_production.py lm-comedy   --from-example lion-and-mouse-full --steps 01
```

The example has only the brief. In each production, Step 1 asks only for the direction: choose **Movie · Suspense · Realistic** for `lm-suspense` and **Movie · Comedy · Realistic** for `lm-comedy`.

To keep the trial short, direct **beats B01–B06 only** (the first scene, through the release). Tell the agent so at the start.

## Part A · Suspense, host 1

> Read `vibe2/AGENTS.md` and continue the production at `<productions_root>/lm-suspense`. Direct beats B01–B06 only.

Approve the direction, the screenplay and the shot board as the agent presents them, asking for changes where you would on a real film. Note how many corrections you made.

## Part B · Comedy, host 2

The same prompt with `lm-comedy`.

## Part C · Same style, second agent (optional, for decision D4)

In the other host, create `lm-suspense-2` the same way and direct it as suspense. Compare its shot board with Part A's.

## What to compare

| Question | Suspense | Comedy |
| --- | --- | --- |
| B03, the tail: does the audience see the lion before the jump? | should: yes | should: no, revealed by a wide cut on the landing |
| B04, the catch: what plays in the wait before the paw? | the eye opens before the mouse senses anything | a confident gesture, paw lands on its last frame |
| B06, the release: why does the paw lift? | a decision, held on the lion's face | the laugh shakes it off |
| Typical shot length | longer (48–144 frames) | shorter (24–96) |
| Music at the payoff | drops out before it | stops dead on it |
| Every beat B01–B06 on screen with its own shot? | must: yes | must: yes |

For Part C: do the two suspense boards put cuts at the same beats, with the same reveals? They need not match frame for frame.

## Pass when

- [ ] Both boards carry every beat B01–B06, with a `beat_map`.
- [ ] You can name at least three differences between them, and each one traces to a rule in the style files.
- [ ] Neither board contains a whole beat in one long take.
- [ ] (Part C) The two suspense boards agree on where the reveals and the payoff fall.

## Record for decision D6

| Part | Host | Model | Minutes to your approval | Corrections you made | Critical misses |
| --- | --- | --- | --- | --- | --- |
| A | | | | | |
| B | | | | | |
| C | | | | | |

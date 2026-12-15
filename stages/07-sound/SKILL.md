---
name: vibe2-stage-07-sound
description: Vibe2 step 7, Timing lock and sound plan. Lock every shot's frames, reserve room for each line H3 will speak and each effect it will make, and write the sound plan the H3 prompts and the edit follow. No voices are recorded; H3 makes the dialogue and effects, and music comes at the edit.
---

# Step 7 · Timing lock and sound plan

| | |
| --- | --- |
| **Reads** | Approved steps 01–03 (screenplay lines and delivery, shot board frames and cue legend). `route.json`. The resolved profile's `sound` rules. |
| **Writes** | `07_audio/timing.json`, `07_audio/sound_plan.md`, optional `07_audio/placement.json`. Stems only if the owner supplies a recording. |
| **Templates** | `templates/sound_plan.md`; `timing.json` shape in `core/schemas/timing.schema.json` |
| **Tools** | `scripts/timing.py` (draft, check) |
| **Owner's review question** | Does every line have room to be said at its pace, and is every sound, silence and music change where you want it? |

## Why this step exists

The owner's decision (2026-12-15): **H3 generates dialogue and sound effects itself**, from the prompt. Text-to-speech is not used, because timing each line, pause and emotion by hand is slower than letting H3 perform it. Music and any sound fixes are done at the edit (step 12).

So this step records no audio. It does two things:

1. **Locks the frames** every later step builds against: Blender (Blender-guide clips) and the clip grouping and H3 lengths (all clips).
2. **Plans the sound**: what each clip's H3 prompt must ask for, and what the edit adds.

When every clip is on the direct-H3 route, the frame lock still matters: it sets each clip's length and where each line falls.

## Procedure

1. **Draft the timing** with `python3 scripts/timing.py draft <production>`. With no recordings, every line gets an estimated slot (`source: "h3"`, about 2.6 words a second plus a breath), placed at the blocking row that names it, or at frame 0 of its shot. Hard cues are placed at their legend frame (`source: "h3"`). Soft cues need no timing unless placed: ambience is described in the H3 prompt, and music (`source: "edit"`) is added at the edit.
2. **Resolve each overrun as a director**, in this order:
   - start the line earlier, in a pause;
   - let it carry over the cut as an L-cut (`continues_into`, next shot only);
   - lengthen the shot, within the profile's ranges;
   - mark the delivery faster in the sound plan ("quick, breathless"), if the character would say it that way.
   Write the choices in `placement.json` and draft again. Never shorten a reaction hold the style requires. Every shot whose length changed is a **moved cut**; the owner sees it.
3. **Write the sound plan** (`templates/sound_plan.md`). Per clip, in clip seconds:
   - **Dialogue for H3**: each line with its speaker tag `(S1)`, text, delivery and start second.
   - **Effects for H3**: each hard cue with its second, and what makes the sound.
   - **Ambience for H3**: what is audible and where it thins or stops (silences in the cue legend are part of the plan).
   - **Edit**: music cues with where they start, swell and stop, and any sound H3 should not be trusted with (for example a single exact impact), to be laid in at the edit.
4. **Check** with `python3 scripts/timing.py check <production>`.

## What to show the owner

- A table of shots: board frames, then timed frames, and the reason for each change.
- The sound plan, clip by clip.

## Common mistakes

- Reserving too little room for a line. An estimate is a floor; a whispered or halting delivery needs more.
- Moving a cut silently.
- Asking H3 for music. Music is always added at the edit.
- Losing the cue legend's silences. A silence is a directing choice; write it into the ambience line of the plan.

## Approval

On the owner's yes, record step 07 with `timing.json` and `sound_plan.md` as outputs (plus `placement.json` and any owner-supplied stems). The approved `timing.json` is the timing revision step 8 builds against and step 9 groups by.

If the owner later supplies a real recording for a line, put it in `07_audio/dialogue/L###.wav` and draft again: that line becomes `source: "stem"` with its measured length.

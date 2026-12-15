---
name: vibe2-stage-07-sound
description: Vibe2 step 7, Sound first (audio book). Cast the voices, get dialogue, picture-synced effects, ambience and music, lay them on the shot board's timeline as a radio play, and approve the timing revision every later step builds against.
---

# Step 7 · Sound first (audio book)

> **Route and sound (owner, 2026-12-15).** This step runs only while at least one clip uses the Blender guide (`scripts/route.py show`). The owner has decided that H3 generates dialogue and effects itself; music and sound edits come at the edit (step 12). Until this pack is rewritten for that, use it only to lock shot timing for Blender, and generate no voices.

| | |
| --- | --- |
| **Reads** | Approved steps 01–03 (screenplay lines and delivery, shot board frames and cue legend), selected character sheets (for voice casting). The resolved profile's `sound` rules. |
| **Writes** | `07_audio/casting.md`, `07_audio/dialogue/L###.wav`, `sfx/Q###.wav`, `ambience/Q###.wav`, `music/Q###.wav`, `07_audio/timing.json`, `07_audio/radio_play.wav` |
| **Templates** | `templates/casting.md`; `timing.json` shape in `core/schemas/timing.schema.json` |
| **Tools** | the `audio` entries in `config/local.json`; `scripts/timing.py` (draft, check, mix) |
| **Owner's review question** | Listen to the radio play with your eyes closed: is every line, pause and sound where you want it, and does the scene play? |
| **Example** | `examples/lion-and-mouse/07_audio/timing.json` |

The radio play is the first time the film is heard. Picture follows it: Blender builds against the approved `timing.json`, not against the shot board.

## Procedure

1. **Casting** (`templates/casting.md`). For each speaking character: age, size, register, pace, texture, and one sentence on how they sound to the audience. Name the voice tool and voice preset or reference you propose. A big animal does not need a deep cartoon voice; match the look (realistic looks get natural, unforced voices). Show the owner the casting before generating anything.
2. **List what to generate.** From the screenplay and the shot board's cue legend: every line `L###` with its delivery note, every hard cue (picture-synced effect), every soft cue (ambience, music) with where it starts, changes and stops. Name the tool and the number of takes per item.
3. **Ask for the owner's Generate approval** for that list, by tool and count. Record each provider job with `approve.py job` before waiting. Never generate past the approved list.
4. **Choose takes with the owner.** Play alternatives for each line side by side. The owner picks. A line take is judged on delivery first, length second.
5. **Draft the timing** with `python3 scripts/timing.py draft <production>`. It starts from the shot board's frames, measures every chosen file, places each line at the frame the blocking gives, and reports where a real take does not fit: a line longer than its shot, a cue past the end of its shot, a hard cue off its frame.
6. **Resolve each misfit as a director**, in this order of preference:
   - move the line inside its shot (start earlier in a pause);
   - let it carry over the cut as an L-cut (`continues_into`, next shot only);
   - lengthen the shot, within the profile's ranges;
   - ask for a faster take.
   Never speed up audio to fit, and never shorten a reaction hold the style requires. List every shot whose length changed: that is a **moved cut**, and the owner must see it.
7. **Mix the radio play** with `python3 scripts/timing.py mix <production>`: every stem at its master frame, music ducked under dialogue by the profile's `music_ducking_db_under_dialogue`, silences where the cue legend says.
8. **Check before showing**: `python3 scripts/timing.py check <production>` passes; every line and hard cue from the shot board is placed; shot lengths still inside the profile's ranges.

## What to show the owner

- `radio_play.wav`, to be played once straight through.
- A table: shot, board frames → timed frames, and why each change was made.
- The lines and hard cues with their master frames.

## Common mistakes

- Generating before the casting and the list are approved.
- Fitting dialogue by speeding it up or trimming breaths. Move the line or the cut instead.
- Moving a cut silently. Every shot length that differs from the approved board is shown.
- Music under every second. Silence is a choice in the style; keep the cue legend's silences.
- A hard cue placed "near" its frame. The thump lands on the contact frame, exactly.
- Mixing effects so loud they mask lines.

## Approval

On the owner's yes, record step 07 with `timing.json`, `radio_play.wav`, `casting.md` and every chosen stem as outputs. The approved `timing.json` is the timing revision Step 8 builds against. If shot lengths changed, Step 3 is not edited: the timing revision supersedes the board's frames, and `impact.py` shows what else they affect.

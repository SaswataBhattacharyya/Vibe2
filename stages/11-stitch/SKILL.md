---
name: vibe2-stage-11-stitch
description: Vibe2 step 11, Stitch and lock. Trim each approved take to its clip's editorial length, join the takes in order with their own H3 sound, smooth the joins, and get the owner's approval of the locked cut with its cue sheet for audio post.
---

# Step 11 · Stitch and lock

| | |
| --- | --- |
| **Reads** | Approved takes (step 10), `clip_plan.json` and `timing.json` (step 07), the cut list if cuts moved (step 08). |
| **Writes** | `11_edit/edit.json` (which take per clip, join notes), `11_edit/locked_cut.mp4`, `11_edit/cue_sheet.json`, optionally an editing project (Kdenlive, HyperFrames) |
| **Tools** | `scripts/edit.py assemble`, `scripts/cue_sheet.py export`, an editor for joins that need more than a cut |
| **Owner's review question** | Watch it straight through: are picture and timing right? After this, only sound changes. |

## Procedure

1. **Choose the take per clip**: the latest approved take by default; name another approved take in `edit.json` `takes` (`{"C01": "T002"}`). Only approved takes, read from their frozen revision and checked against the approval hash, go into the locked cut.
2. **Assemble**: `python3 scripts/edit.py assemble <production>`. Each take is checked (decoded length at least the editorial length), trimmed at the tail to the editorial length (the H3 padding is at the tail), scaled to one frame size, and joined in clip order **with its own H3 sound**. To look at unapproved or partial material, make a preview instead: `edit.py assemble --preview [--partial] [--take C01=<file>]` writes `11_edit/preview.mp4`, never the locked cut.
3. **Watch it at normal speed**, then check every join: no jump in light, colour or position across a cut inside one scene; no sound pop; dialogue not clipped at a join. A join that needs a short cross-fade or a sound bridge is done in the editor and noted in `edit.json` `joins`. Never speed up or slow down a take to hide a timing error; that is a retake.
4. **Cue sheet**: `python3 scripts/cue_sheet.py export <production>`. It lists every cut, line, effect and ambience at its master frame from step 07. H3 decided where its lines and effects actually fall: watch the locked cut against the sheet: correct each event that moved (`source: "measured"`, `confirmed: true`) and mark the right ones `confirmed: true`. A later export keeps every measured or confirmed event; the report counts what is still unconfirmed. Audio post works from this sheet.
5. **Show the owner** the locked cut and the cue sheet. On their yes, picture and timing are frozen.

## Common mistakes

- Trimming the head of a take instead of its tail padding.
- Fixing a sound problem here. Sound is fixed in audio post, on the locked cut.
- Leaving the cue sheet at estimated positions without checking them against the cut.

## Approval

`approve.py approve --step 11 --files 11_edit/locked_cut.mp4 11_edit/cue_sheet.json` (and `11_edit/edit.json` if it exists). Audio post makes the final film only from these approved files.

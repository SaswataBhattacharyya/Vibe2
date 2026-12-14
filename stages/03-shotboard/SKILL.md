---
name: vibe2-stage-03-shotboard
description: Vibe2 step 3, Text shot board. Interim instructions for the build step 2 trial; the full pack is written at build step 3.
---

# Step 3 · Text shot board

**Status:** placeholder. The full stage pack (what to ask, how to draft, example output, common mistakes) is written at build step 3.

| | |
| --- | --- |
| **Reads** | approved steps 01–02 and the profile files |
| **Writes** | `03_shotboard/shotboard.json`, `shotboard.md` |
| **Owner's review question** | Read straight through: does every cut give the audience something it would lose by staying? |
| **Example** | `examples/lion-and-mouse/` |

Follow `core/conventions.md` and `core/approvals.md`. Read only approved revisions; write only this step's folder; record the owner's decision with `scripts/approve.py`.

## Interim instructions (build step 2 trial only)

Use these until the full pack replaces them at build step 3.

**Inputs.** The approved `01_direction/` and `02_screenplay/` revisions. The style named in `direction.json` may not exist yet; if so, direct from the brief's *Feel*, *Must keep* and *Must avoid*, and say so to the owner.

**Prompt to follow.** Read the approved screenplay, its scene intentions and the direction. Describe what the audience knows before and after each scene. Play the scene through in words, including pauses and off-screen sounds. Choose the fewest setups that deliver the intended rhythm. Explain each cut by naming what becomes visible or audible at that instant, and what would be lost by staying. For the hardest beat, consider holding instead and explain your choice. Write the selected coverage with timed blocking, framing, camera movement (push-ins as subject growth in frame), cues and continuity into the shot board. Show the owner the sequence in reading order for revision.

**Output.**
- `03_shotboard/shotboard.json`, valid against `core/schemas/shotboard.schema.json`. Keep the line and cue IDs the screenplay gave. Every shot needs `purpose`, `reveal` and `intended_frames`; give full detail to the shots the owner asks for, `outline_only: true` to the rest.
- `03_shotboard/shotboard.md` with a read-through table (shot, frames, what the cut gives the audience, what staying would lose) and a clip grouping table.

**Model answer.** `examples/lion-and-mouse/03_shotboard/`. Do not copy it: the trial checks that a second host can work from the folder, not that it reproduces the example.


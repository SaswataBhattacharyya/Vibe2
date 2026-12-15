---
name: vibe2-stage-12-edit
description: Vibe2 step 12, Edit and stitch. Trim each approved take to its editorial length, join the takes in order with H3's own sound, lay the music under it, fix sound and picture where needed, and render the film for the owner's approval.
---

# Step 12 · Edit and stitch

| | |
| --- | --- |
| **Reads** | Approved takes (step 11), the clip plan (`scripts/clips.py plan`), `07_audio/sound_plan.md`. |
| **Writes** | `11_edit/edit.json`, `11_edit/music/`, `11_edit/final.mp4`, optionally an editing project (Kdenlive, HyperFrames) |
| **Tools** | `scripts/edit.py assemble`; the audio tools for music (with the owner's Generate approval); an editor for finer work |
| **Owner's review question** | Watch the film straight through: does every cut, line, sound and music change play as directed? |

## Procedure

1. **Music.** From the sound plan's edit cues, list each music piece: where it starts, swells and stops (master frames), and its mood. Generate or choose it with the owner's Generate approval, into `11_edit/music/`. Write `11_edit/edit.json` with each piece's `file`, `master_start`, `master_end`, `gain_db` (start around −12 dB under speech), and fades.
2. **Assemble** with `python3 scripts/edit.py assemble <production>`. Each take is trimmed to its clip's editorial length (H3's padding is at the tail), the takes are joined in order with their own sound, and the music is laid under them. For a test of a few clips, pass `--partial` (consecutive clips only) and `--take C01=<file>` for takes not yet filed.
3. **Watch it straight through at normal speed**, then check every join: no jump in light, colour or position across a cut inside one scene; no sound pop; music silent where the cue legend asks for silence.
4. **Fix what the assembly cannot**: a sound H3 got wrong (lay a replacement effect in the editor), a level, a join that needs a short cross-fade. Keep every fix listed in the edit notes. Never speed up or slow down a take to hide a timing error; that is a retake.
5. Render `11_edit/final.mp4` and show it to the owner.

## Common mistakes

- Music over the silences the style asked for.
- Music so loud it masks a line.
- Trimming the head of a take instead of its tail padding.
- Re-timing a take to fix a cut.

## Approval

On the owner's yes: `approve.py approve --step 12 --files 11_edit/final.mp4 11_edit/edit.json` and the music files.

---
name: vibe2-stage-12-audio-post
description: Vibe2 step 12, Audio post. On the locked cut, decide what of H3's sound to keep, clean, replace or dub; add effects, ambience and BGM at their exact frames; mix and render the final film for the owner's approval.
---

# Step 12 · Audio post

| | |
| --- | --- |
| **Reads** | Approved step 11 (`locked_cut.mp4`, `cue_sheet.json`), `07_clips/sound_plan.md`, the lead genre per scene (music function, silences, ducking) and the BGM model rules. |
| **Writes** | `12_audio/{dialogue,sfx,ambience,music}/`, `12_audio/audio_post.json`, `12_audio/mix.wav`, `12_audio/final.mp4` |
| **Tools** | `scripts/audio_post.py mix`; the audio tools in `config/local.json` (music, effects, voice) with the owner's Generate approval; an editor or DAW for finer work |
| **Owner's review question** | Watch the film straight through: does every line, sound, silence and music change play as directed? |

## Procedure

1. **Listen to the locked cut** against the cue sheet and the sound plan. Mark per range what to do with H3's own sound: keep, mute (to replace), or change its level. Keep lip-synced dialogue unless the owner wants a different or more consistent voice.
2. **Plan the additions** on the cue sheet's master frames:
   - **Music**: one brief per piece (BGM model rules): start, hit points and end frames, function from the lead genre, mood, tempo, instruments, and the frames where it must be silent.
   - **Effects and ambience**: any sound H3 got wrong or missed, on its exact frame; room tone across clip joins.
   - **Dubs**: a line re-voiced only where the owner asks, aligned to the lips already in the picture.
3. **Generate or choose** the files with the owner's Generate approval, into `12_audio/<kind>/`. Record each job.
4. **Write `audio_post.json`**: `locked_cut`, `h3_audio` ranges (`keep | mute | gain`), `tracks` (kind, file, master start and end, gain, fades, `duck_under_dialogue`), `duck_db` from the genre.
5. **Mix**: `python3 scripts/audio_post.py mix <production>`. It uses only the approved step 11 locked cut and cue sheet (hash-checked); `--preview` mixes the working cut into `preview_final.mp4`. The picture is copied unchanged; the report checks the final frame count against the locked cut.
6. **Watch it straight through at normal speed**, then check every music entry and exit, every replaced effect on its frame, and every silence the genre asked for.
7. **Show the owner** the final film. Offer the Feedback box and, at the end of a project, the Learning drawer's retrospective.

## Common mistakes

- Music over the silences the genre asked for, or so loud it masks a line.
- A replaced effect a few frames off its contact.
- Re-timing picture to fit sound: picture is locked.

## Approval

`approve.py approve --step 12 --files 12_audio/final.mp4 12_audio/mix.wav 12_audio/audio_post.json` and the added audio files.

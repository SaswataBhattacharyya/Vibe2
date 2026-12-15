---
name: vibe2-stage-11-h3-takes
description: Vibe2 step 11, H3 takes. Submit each clip to H3 with the owner's Generate approval, file every take, review it at normal speed against the shot board and the sound plan, and approve or discard it with the reason, so retakes never repeat a failure.
---

# Step 11 · H3 takes

| | |
| --- | --- |
| **Reads** | Approved step 09 for the clip (`refs.json` or `refs_direct.json`, `h3.prompt.txt`), step 10 for Blender-guide clips, the approved timing and `sound_plan.md`. |
| **Writes** | `10_takes/<CLIP_ID>/review/<TAKE_ID>/` (filed), then `approved/` or `discarded/` |
| **Tools** | H3 through the Vibe Director tools; `scripts/takes.py` (file, decide, list); `scripts/clips.py frames` |
| **Owner's review question** | Watching at normal speed with H3's sound: approve, or retake with what change? |

## What H3 gets

| Route | References | Length |
| --- | --- | --- |
| Blender guide | `<Video 1>` the silent Blender clip (camera, blocking, timing), `<Picture 1>` the approved first frame, more pictures only as `refs.json` lists them | `request_frames` |
| Direct H3 | Only the pictures in the approved `refs_direct.json`, in label order | `request_frames` |

The prompt is the approved `h3.prompt.txt`, unchanged. Its `overall_soundscape` asks H3 for the dialogue, effects and ambience in the sound plan. Its `non_diegetic_music` is `N/A`.

## Procedure

1. **Ask for the owner's Generate approval**: the clips, takes per clip, and seeds if fixed. Record each job with `approve.py job` before waiting (the provider's job ID).
2. **File each result**: `python3 scripts/takes.py file <production> --clip <CLIP_ID> --video <file> --seed <n> --job-id <id>`. It copies the take, its prompt and seed, and checks the decoded length. A take shorter than the editorial length cannot be used.
3. **Review the take at normal speed**, then step through the frames around every cut and contact:
   - every shot of the clip present, in order, cutting near its clip-local frame;
   - camera and blocking as the board (and the Blender guide) give them;
   - contacts on their frame (the paw lands on the thump);
   - dialogue: right speaker, right words, delivery as planned, mouths moving with it;
   - identity and size held; no new characters, text or watermarks;
   - sound: the effects and ambience of the plan, no music.
4. **Show the owner** the take with what passed and what failed, in plain words.
5. **Decide** with the owner: `takes.py decide ... approve`, or `discard --reason "<what failed>"`. Then record it with the `approve.py` command `takes.py` prints.
6. **Retake** with one change at a time, named in the next job: a prompt line, a seed, a picture added or removed. If a clip fails three times on the Blender-guide route, tell the owner and suggest trying it on the direct route (the owner switches it).

## Common mistakes

- Judging a take on stills, or only by its first and last frames.
- Retaking without reading the discarded reasons for that clip.
- Changing the approved prompt silently. A prompt change reopens step 09 for that clip.
- Approving a take whose sound includes music.

## Approval

Approve: `approve.py approve --step 11 --item <CLIP_ID>/<TAKE_ID> --files <the take's files>`. Discard: `approve.py reject --step 11 --item <CLIP_ID>/<TAKE_ID> --reason 10_takes/<CLIP_ID>/discarded/<TAKE_ID>/reason.md`.

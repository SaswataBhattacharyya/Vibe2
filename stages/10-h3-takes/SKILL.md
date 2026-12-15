---
name: vibe2-stage-10-h3-takes
description: Vibe2 step 10, H3 takes. Write each clip's H3 prompt from the shot board and sound plan with a trace, get the owner's approval of the clip record and a Generate approval, file every take, review it at normal speed with its own H3 sound, and approve or discard it with the reason, so retakes never repeat a failure.
---

# Step 10 · H3 takes

| | |
| --- | --- |
| **Reads** | Approved step 07 (`clip_plan.json`, `sound_plan.md`, direct clips' `refs_direct.json`), step 08 for Blender clips (cut list, guide clip), step 09 (first frame), the pinned look and the H3 model rules (`settings/pinned/models/h3@*/rules.md`; the `h3-shot-prompt` skill once the owner approves it as a new version). |
| **Writes** | `10_takes/<CLIP_ID>/refs.json` (Blender clips), `h3.src.md`, `h3.prompt.txt` + `.trace.json`; takes under `review/`, then `approved/` or `discarded/` |
| **Tools** | `scripts/clips.py draft-refs`, `scripts/trace.py build --target h3`, H3 through the configured tool, `scripts/takes.py file | decide | list`, `scripts/clips.py frames` |
| **Owner's review question** | Watching at normal speed with H3's own sound: approve, or retake with what change? |

## What H3 gets

| Route | References | Length |
| --- | --- | --- |
| Blender guide | `<Video 1>` the silent guide clip (camera, cuts, timing, blocking), `<Picture 1>` the approved first frame; more pictures only after a retake shows identity drift | `request_frames` |
| Direct H3 | Only the pictures in the approved `refs_direct.json`, in label order | `request_frames` |

No `<Audio N>` unless the owner supplies a voice timbre reference for a speaker. H3 makes the dialogue, effects and ambience; `non_diegetic_music` is `N/A`.

## Procedure

1. **Clip record.** Blender clips: `clips.py draft-refs --clip <CLIP_ID> [--variant color]`, then write the real `pad_source` and roles. Direct clips: the approved `refs_direct.json` is the record.
2. **Write the prompt source** `h3.src.md` in the H3 model rules' six sections, each line ending with its trace markers (`core/specs/rev6.md` §6): the look sentence before `[Shot 1]`; per shot `[mm:ss–mm:ss]` in clip seconds with framing, action and CAMERA from the shot board, then SOUND for that beat from the sound plan; each line as `<d>[English] …</d>` with its speaker ID and delivery; contacts tied to their second ("the paw lands exactly on the thump at 1.83 s"). Concrete instructions only, never genre words. Build it: `trace.py build <production> 10_takes/<CLIP_ID>/h3.src.md --out 10_takes/<CLIP_ID>/h3.prompt.txt --target h3`.
3. **Check labels**: every label in the prompt has a file in the record, and every file is named.
4. **Show the owner** the clip slide: references as thumbnails, the prompt (the Studio's Prompt tab shows each line's sources), length. On their yes, record the clip: `approve.py approve --step 10 --item <CLIP_ID> --files 10_takes/<CLIP_ID>/refs.json 10_takes/<CLIP_ID>/h3.prompt.txt` (direct clips: the prompt and its trace).
5. **Generate approval**: clips, takes per clip, seeds if fixed. Record each job with `approve.py job` before waiting (the provider's job ID).
6. **File each result**: `takes.py file <production> --clip <CLIP_ID> --video <file> --seed <n> --job-id <id>`. A take shorter than the editorial length cannot be used.
7. **Review at normal speed with its own sound**, then step through the frames around every cut and contact:
   - every shot of the clip present, in order, cutting near its clip-local frame;
   - camera and blocking as the board (and the guide) give them;
   - contacts on their frame, with H3's sound on the same frame;
   - dialogue: right speaker, right words, delivery as planned, mouths moving with it;
   - identity and size held; no new characters, text or watermarks; no music.
8. **Show the owner** the take with what passed and what failed in plain words. Offer the Feedback box; a retake reason with Teach on can become an H3 rule.
9. **Decide** with the owner: `takes.py decide … approve`, or `discard --reason "<what failed>"`, then record it with the `approve.py` command it prints (`approve --step 10 --item <CLIP_ID>/<TAKE_ID>` or `reject --step 10 …`).
10. **Retake** with one change at a time, named in the next job: a prompt line, a seed, a picture added or removed. Read the clip's discarded reasons first. If a Blender-route clip fails three times, tell the owner and suggest the direct route; the owner switches it.

## Common mistakes

- Judging a take on stills, or only its first and last frames.
- Retaking without reading the discarded reasons.
- Changing the approved prompt silently: a prompt change is a new clip record approval.
- Approving a take whose sound includes music.
- Writing "keep the geometry" for a Blender guide (it copies the gray boxes).

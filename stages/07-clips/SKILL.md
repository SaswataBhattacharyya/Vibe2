---
name: vibe2-stage-07-clips
description: Vibe2 step 7, Clips and route. Lock each shot's frames with room for every line H3 will speak, group the shots into H3 clips with their compiled lengths, show the owner each clip's route (Blender guide or direct H3), propose the pictures for direct clips, and write the sound plan the H3 prompts follow. No audio is recorded.
---

# Step 7 · Clips and route

| | |
| --- | --- |
| **Reads** | Approved steps 01–06 (screenplay lines and delivery, shot board frames, cue legend and clip plan, panels, selected sheets). The pinned presets (`profile.py resolve`, per scene). `07_clips/route.json` via `scripts/route.py show`. |
| **Writes** | `07_clips/timing.json`, `07_clips/clip_plan.json`, `07_clips/sound_plan.md`, optional `07_clips/placement.json`; per direct clip `07_clips/<CLIP_ID>/refs_direct.json` |
| **Templates** | `templates/sound_plan.md`; shapes in `core/schemas/timing`, `clip_plan`, `refs_direct` |
| **Tools** | `scripts/timing.py draft | check`, `scripts/clips.py plan --write | draft-direct`, `scripts/route.py` |
| **Owner's review question** | Does every line have room, is each clip grouped at the right cuts, and does each clip go the right way with the right pictures? |

**Video first (owner, 14–15 Dec 2026).** H3 makes the dialogue and sound effects inside each take; nothing is recorded before it. This step only reserves the time each line and effect needs, so the Blender guide and the H3 request are the right length. Music and every audio fix happen in audio post on the locked cut (step 12).

## Procedure

1. **Read what changed** since your last turn (`changes.py since`), then `route.py show`.
2. **Draft the timing**: `python3 scripts/timing.py draft <production>`. Each line gets an estimated slot (`source: "h3"`, about 2.6 words a second plus a breath) at the blocking row that names it, or at frame 0 of its shot. Hard cues sit on their legend frame. Ambience is described for H3; music is `source: "edit"` and is placed in audio post.
3. **Resolve each overrun as a director**, in this order: start the line earlier in a pause; carry it over the cut as an L-cut (`continues_into`, next shot only); lengthen the shot inside the preset's range; mark a faster delivery in the sound plan if the character would say it that way. Write the choices in `placement.json` and draft again. Never shorten a hold the genre requires. Every changed shot length is a **moved cut** the owner sees. Check with `timing.py check`.
4. **Group the clips**: `python3 scripts/clips.py plan <production> --write`. Keep step 03's grouping unless a shot length changed. Each clip shows its shots, cut offsets, editorial frames and compiled `request_frames` (max(120, editorial) rounded up to 17n + 5, never over 345). A clip with a `problem` is regrouped at an approved cut. Every line stays inside one clip.
5. **Routes.** Show each clip's route. Recommend one per clip with a reason: **Blender guide** when exact timing, a contact or a complex camera path matters; **Direct H3** when the first frame and words are enough. The owner switches in Vibe2 Studio or in chat (record a chat choice with `route.py set … --owner-note "<their words>"`). **Never change a route yourself.**
6. **Direct clips: propose the pictures.** Run `clips.py draft-direct --clip <CLIP_ID>` for a starting point, then think shot by shot: who and what must be on screen, from which frame, and what H3 cannot invent. Edit `refs_direct.json` so each picture has a `label`, `kind`, `file`, `source`, `role` and a real `why` (replace every `CHECK:`):
   - **First frame (`<Picture 1>`)** when the opening composition matters: the panel at the clip's first shot frame 0, if it matches the board and was not flagged in step 06. Step 09 can turn it into a real first frame; the record then points at `09_first_frames/<CLIP_ID>/first_frame.png`.
   - **Character sheets** only for a character who enters after frame 0, or whose identity drifted in a take.
   - **Location sheet** only when there is no first frame or the camera reveals a part of the set the first frame does not show.
   - As few as possible. Every extra picture is heavier and can pull H3 off course.
   Fill `sound` and `dialogue` from the sound plan. `prompt_file` is `10_takes/<CLIP_ID>/h3.prompt.txt` (written at step 10).
7. **Write the sound plan** from the template, per clip in clip seconds: dialogue for H3 (speaker tag, words, delivery, start second), effects for H3 (second, what makes the sound), ambience for H3 (including the genre's silences), and what audio post adds (music, any sound H3 cannot be trusted with).
8. **Show the owner** one slide per clip: shots and seconds, route with your recommendation, pictures with roles and reasons, the clip's sound plan, and every moved cut.

## Common mistakes

- Choosing or switching a route for the owner.
- Too little room for a line. An estimate is a floor.
- Attaching every sheet "to be safe".
- Music in the sound plan's H3 column.
- Losing the cue legend's silences.

## Approval

- Step level: `approve.py approve --step 07 --files 07_clips/timing.json 07_clips/clip_plan.json 07_clips/sound_plan.md` (plus `placement.json`).
- Per direct clip: `approve.py approve --step 07 --item <CLIP_ID> --files 07_clips/<CLIP_ID>/refs_direct.json`. This is the owner's confirmation of the pictures. Generation still needs its own Generate approval at step 10.

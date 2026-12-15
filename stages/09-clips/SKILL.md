---
name: vibe2-stage-09-clips
description: Vibe2 step 9, Group into clips. Read the owner's route for each clip (Blender guide or direct H3), group shots into H3 clips, and prepare what that route needs. For a direct-H3 clip, propose which pictures H3 gets (first frame, character or location sheets) and why; the owner confirms before anything is generated.
---

# Step 9 · Group into clips

| | |
| --- | --- |
| **Reads** | `route.json` (through `scripts/route.py show`). Blender clips: approved step 08 `cut_list.json`. Direct clips: approved steps 03, 05 and 06 (shot board, panels, selected sheets). |
| **Writes** | `09_clips/<CLIP_ID>/`. Blender: `clip.mp4`, `first_frame_blender.png`, `refs.json`. Direct: `refs_direct.json`, `h3.prompt.txt`. |
| **Schemas** | `core/schemas/refs.schema.json`, `core/schemas/refs_direct.schema.json` |
| **Owner's review question** | Are the clips grouped at the right cuts, and does each clip give H3 the right pictures? |

## The route switch

After the storyboard, every clip is made one of two ways. The owner chooses in Vibe2 Studio (`python3 scripts/studio.py <production>`, then the switch on the Clips page) or in chat. Record a chat choice with `scripts/route.py <production> set <blender|direct_h3> [--clip C02] --owner-note "<their words>" --host <host> --model "<model>"`.

| Route | Path | Use when |
| --- | --- | --- |
| **Blender guide** | Blender gray-box (step 08) → clip and its first frame → real first frame (step 10) → H3 with the guide video | Camera moves, blocking or contact timing must be exact; a strong model (Claude Opus, Neon or Astra) builds the scene. |
| **Direct H3** | Pictures from the storyboard and sheets → H3 from the prompt | The fast path, or the fail-safe when the Blender guide is not followed. Simple staging, few characters, a held or gently moving camera. |

The default is Blender for every clip until the owner switches. A clip-level choice overrides the production default. Steps 07 and 08 are needed only while at least one clip uses the Blender guide. **Never change the route yourself;** if you think a clip would go better on the other route, say why and let the owner switch.

## Procedure

1. Run `python3 scripts/route.py <production> show` and list each clip in the shot board's `clip_plan` with its route.
2. **Group and time each clip.** Keep the proposed grouping from step 03 unless a Blender cut moved (step 08 `moved_cuts`). For each clip, list its shots with `clip_local_start` and `frames`. Compute `request_frames`: the editorial length (at least 120) rounded up to the next 17n + 5, never over 345. A clip that would exceed 345 is regrouped at an approved cut.
3. **Blender clips.** Render the clip from `master.blend` with the outgoing-action tail, export its first frame, and write `refs.json` (four durations, cut offsets, references) as the plan's "Rules for H3 clips" describe.
4. **Direct clips: propose the pictures.** Think shot by shot through the clip: who and what must be on screen, from which frame, and what H3 cannot invent without help. Then write `refs_direct.json`. Each picture has a `label`, `kind`, `file`, `source`, `role` and `why`. Rules:
   - **First frame (`<Picture 1>`, kind `first_frame`)** when the clip's opening composition matters: the panel at the clip's first shot frame 0, if it matches the shot board. Use that panel's approved image. Skip it when the panel contradicts the board or was flagged in step 06; say so.
   - **Character sheets** for each character who enters after frame 0, or whose identity drifted in a previous take. A character already clear in the first frame usually needs no sheet; add one only for identity marks the first frame does not show.
   - **Location sheet** only when the clip opens without a first frame, or the camera turns to show a part of the set the first frame does not.
   - As few pictures as possible: every extra picture makes the job heavier and can pull H3 off course. Never attach a picture the prompt does not use.
5. **Write the H3 prompt** in `h3.prompt.txt` with MiniMax's six sections, naming each picture by its label. Per shot, give clip-second timing, framing, action and camera from the shot board. In `overall_soundscape`, describe the diegetic sound H3 must make, including dialogue with speaker IDs and delivery. `non_diegetic_music` is `N/A`: music is added at the edit. Copy the sound description into `sound` and the line IDs into `dialogue`.
6. **Show the owner a table per clip**: shots and seconds, route, each picture as a thumbnail with its role and why, and the prompt. Vibe2 Studio shows unapproved `refs_direct.json` files as proposals.
7. On the owner's yes for a clip, record it: `approve.py approve --step 09 --item <CLIP_ID> --files 09_clips/<CLIP_ID>/refs_direct.json 09_clips/<CLIP_ID>/h3.prompt.txt` (Blender clips: their files). That approval is the owner's confirmation of the pictures. Generation still needs its own Generate approval at step 11.

## Common mistakes

- Choosing the route for the owner, or switching it because one take failed.
- Attaching every sheet "to be safe". Each extra picture costs and can override the first frame.
- Using a storyboard panel as the first frame when step 06 flagged it as contradicting the board.
- A prompt that names `<Picture 3>` when only two pictures are attached, or attaches a picture it never names.
- Putting music in the H3 prompt. Music is laid in at the edit.

## Approval

One approval per clip, with the clip's files as outputs. A changed picture, prompt or route reopens that clip only.

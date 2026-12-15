---
name: vibe2-stage-08-blender
description: Vibe2 step 8, Blender guide (Blender-route clips only). Write the Blender brief from the approved timing, shot board and storyboard, build the gray-box master on the approved frames, render the silent animatic and each guide clip with its tail, and report any cut that had to move.
---

# Step 8 · Blender guide

> **Route.** Build only the clips whose route is `blender` (`scripts/route.py show`). Direct-H3 clips skip this step; when every clip is direct, the whole step is skipped.

| | |
| --- | --- |
| **Reads** | Approved step 07 `timing.json` (the timing revision), `clip_plan.json` and `sound_plan.md`; steps 03, 05 and 06 (shot board, panels, selected sheets). The pinned presets (style camera scale, look's action timing floor) and the Blender model rules (`settings/pinned/models/blender@*/rules.md`). |
| **Writes** | `08_blender/blender_brief.md`, `master.blend`, `animatic.mp4` (gray), `animatic_color.mp4`, `cut_list.json`, `clips/<CLIP_ID>_guide.mp4`, `clips/<CLIP_ID>_guide_color.mp4`, `clips/<CLIP_ID>_first_frame_blender.png` |
| **Who** | Claude Opus, Neon or Astra only (owner's rule): they write, build, render and edit everything in Blender. Other models do not run Blender, not even a finished script. |
| **Template** | `templates/blender_brief.md`; `cut_list.json` shape in `core/schemas/cut_list.schema.json` |
| **Tools** | Blender through the MCP server or a `bpy` script, as named in `config/local.json`; `scripts/timing.py check` |
| **Owner's review question** | Watch the animatic at normal speed: does every cut, move and contact land on the approved frame? |
| **Example** | `examples/lion-and-mouse/08_blender/blender_brief.md` (S03 in full) |

The master is built for H3: it is a guide for camera, blocking, timing and contact, not a finished look. Fix timing here, in gray boxes, never later in H3.

## Procedure

1. **Write the brief** from the template, one section per shot, before touching Blender:
   - **Scene scale and fixed landmarks** from the location sheet, in metres. Landmarks never move.
   - **Proxies**: simple primitives with only the articulated parts the action needs (for an animal: body, head, jaw, the acting foreleg and paw, tail, an eyelid where an eye opening matters). Real sizes from the sheets. One flat proxy color per character from the sheet's notes, and a separate all-gray version.
   - **Camera per shot**: lens, sensor, height, framing at frame 0. Turn every move's growth in frame into travel: image size scales with 1 / distance, so growing by g % from distance d means moving to d / (1 + g/100). Write both numbers. A track keeps the distance to the subject constant.
   - **Blocking** at shot-local frames, from the shot board, re-timed to `timing.json`. Every physical action respects the look's `action_timing_floor_frames`.
   - **Contact and occlusion** on exact frames: what touches what, what must stay visible.
   - **Sound sync**: every line and hard cue with its master frame, and what must be on screen then.
   - **Tails**: for each clip in the shot board's clip plan, the extra frames its padding will need (`request_frames` in the approved `clip_plan.json`). Render them as a continuation of the outgoing action, or a hold where the action allows. Never the next shot's frames.
2. **Show the owner the brief** and get a yes before building. It is cheap to change words, expensive to change keyframes.
3. **Build** in Blender: one scene, one timeline at 24 fps, one camera per shot bound to markers at the approved master frames. Add a marker at the master frame of every line and hard cue (named by its ID) so contacts and speech can be checked without audio. Overlays, gizmos and text hidden. One render setting for everything: the H3 output's resolution and aspect.
4. **Render** `animatic.mp4` (gray) and `animatic_color.mp4`, silent (H3 makes the sound). A viewport playblast or Workbench render is enough. For each Blender-route clip, also render the clip on its own with its outgoing-action tail to its `request_frames`, gray and color-coded, and its first frame as a still: `08_blender/clips/<CLIP_ID>_guide.mp4`, `<CLIP_ID>_guide_color.mp4`, `<CLIP_ID>_first_frame_blender.png`. Check each with `clips.py check-guide --clip <CLIP_ID> [--variant color]`.
5. **Watch it yourself first**, at normal speed, with the line and cue markers visible. For every hard cue and contact, step to the frame and check it. If a beat feels late in gray boxes, fix the keyframes. If it can only be fixed by moving a cut, do it, record the shot's old and new master frames in `cut_list.json` `moved_cuts`, and tell the owner. Never move a cut silently.
6. **Write `cut_list.json`**: each shot's master range and camera, each clip's tail frames, and `moved_cuts`. `scripts/timing.py check` must pass against the approved timing revision.

## Common mistakes

- Building before the owner has read the brief.
- Detailed models, fur or textures. Gray boxes and primitives only; H3 supplies the look.
- A camera move typed as a distance with no growth, or growth with no derived distance.
- Contact "about" the right frame. The paw lands on the cue's frame, exactly.
- A landmark that drifts between shots, so H3 rebuilds the set each clip.
- Padding a clip with the next shot's frames.
- Fixing timing by changing playback speed.
- Reviewing only stills; watch the motion at normal speed.

## Approval

On the owner's yes to the animatic, record step 08 with `blender_brief.md`, `master.blend`, both animatics, the guide clips and stills, and `cut_list.json` as outputs. If cuts moved, the approved `cut_list.json` supersedes the timing revision's frames for steps 09–11, and `impact.py` shows what the moves affect.

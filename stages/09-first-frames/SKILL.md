---
name: vibe2-stage-09-first-frames
description: Vibe2 step 9, First frames. Turn each clip's start into the real first frame with an image-edit model: from the Blender first frame plus sheets on the Blender route, or from the storyboard panel plus sheets on the direct route, keeping every position, the camera and the light. The owner approves each one.
---

# Step 9 · First frames

| | |
| --- | --- |
| **Reads** | Approved step 07 (`clip_plan.json`, direct clips' `refs_direct.json`), step 08 for Blender clips (`08_blender/clips/<CLIP_ID>_first_frame_blender.png`), step 06 (panels, selected sheets), the pinned look and first-frame model rules. |
| **Writes** | `09_first_frames/<CLIP_ID>/source.png` (copy of the frame it starts from), `first_frame.src.md`, `first_frame.prompt.md` + `.trace.json`, `first_frame.png` |
| **Tools** | An image-edit model the owner names (GPT Image or another, as in `config/local.json`); `scripts/trace.py build` |
| **Owner's review question** | Is this the real first frame of the clip, with nothing moved? |

| Route | Source frame | When to skip |
| --- | --- | --- |
| Blender guide | The Blender first frame of the clip | Never: H3 needs a real first frame matching the guide |
| Direct H3 | The approved panel at the clip's first shot frame 0 | When the owner is happy to give H3 the panel itself (it is then `<Picture 1>` in `refs_direct.json`), or the clip has no first frame |

A previous take's last frame is a source only for a true continuation of that take.

## Procedure

1. **Copy the source frame** to `source.png`, so the record shows exactly what was edited.
2. **Write the prompt source** `first_frame.src.md` with trace markers (`core/specs/rev6.md` §6), then `trace.py build … --target first-frame`. Contents, in the first-frame model rules' order: the look's prefix; what must stay (exact composition, camera height and horizon, position, size and facing of every subject); each proxy or sketch shape named as what it becomes, with its sheet image numbered and given one role; the location as on its sheet; light from the shot board's lighting plan; the look's suffix.
3. **Continuity anchor.** For clips of the same scene, use the first approved first frame of that scene as the lighting anchor (an extra numbered image with that one role).
4. **Ask for the owner's Generate approval** (tool, clips, candidates). Record each job with `approve.py job` before waiting.
5. **Check each candidate against `source.png`**, side by side: every subject in the same place and size (the mouse stays tiny), the same facing, camera height and horizon unchanged, identity marks right, light from the same side. A beautiful frame that moved something is a retake: H3 follows the first frame.
6. **Show the owner** source and candidate side by side with what you checked. Offer the Feedback box for anything they want the first-frame rules to learn.

## Common mistakes

- Letting the model reframe or "improve" the composition.
- Losing the size contrast between characters.
- One prompt for several clips: every clip has its own source frame.

## Approval

Per clip: `approve.py approve --step 09 --item <CLIP_ID> --files 09_first_frames/<CLIP_ID>/first_frame.png 09_first_frames/<CLIP_ID>/first_frame.prompt.md 09_first_frames/<CLIP_ID>/source.png` (with the trace and source). A prompt can be approved first to fix the plan; the step stays open until its `first_frame.png` slot is filled and approved.

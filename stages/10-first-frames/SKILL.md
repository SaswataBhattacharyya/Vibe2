---
name: vibe2-stage-10-first-frames
description: Vibe2 step 10, First frames. For each Blender-guide clip, turn the Blender first frame into the real first frame with an image-edit model and the selected sheets, keeping every position, the camera and the light. Direct-H3 clips skip this step; their first frame is chosen at step 09.
---

# Step 10 · First frames

| | |
| --- | --- |
| **Reads** | Approved step 09 for the clip (`09_clips/<CLIP_ID>/first_frame_blender.png`, `refs.json`), the selected sheets, the resolved look (image prefix, suffix and negative). |
| **Writes** | `09_clips/<CLIP_ID>/first_frame.prompt.md`, `09_clips/<CLIP_ID>/first_frame.png` |
| **Tools** | An image-edit model the owner names (GPT Image, Qwen Image Edit through Vibe Director, or another). |
| **Owner's review question** | Is this the real first frame of the clip, with nothing moved? |

Direct-H3 clips (`scripts/route.py show`) skip this step: their first frame, if any, is the storyboard panel confirmed at step 09.

## Procedure

1. **Write the prompt** in `first_frame.prompt.md`: the look's prefix; "keep the exact composition, camera, horizon and the position, size and facing of every object in the reference"; then each proxy named as what it becomes (the ochre shape is the lion as on `CHR_lion`, the cyan shape the mouse as on `CHR_mouse`), the location as on its sheet, the light from the shot board; the look's suffix. Name each sheet image as a reference.
2. **Ask for the owner's Generate approval**: the tool, the clips and the number of candidates. Record each job with `approve.py job` before waiting.
3. **Check each candidate against the Blender frame**, side by side: every subject in the same place and at the same size (the mouse stays tiny), the same facing, the camera height and horizon unchanged, identity marks right (the mouse's notch on its left ear), light from the same side. A beautiful frame that moved something is a retake: H3 follows the first frame, and a moved subject breaks the guide.
4. **When clips are prepared together**, keep one lighting still as the anchor so adjacent clips match. For a clip that continues the previous take, its last kept frame may be the first frame instead.
5. Show the owner the Blender frame and the candidate side by side, with what you checked.

## Common mistakes

- Letting the image model reframe or "improve" the composition.
- Losing the size contrast between characters.
- Generating first frames for direct-H3 clips.

## Approval

Per clip: `approve.py approve --step 10 --item <CLIP_ID> --files 09_clips/<CLIP_ID>/first_frame.png` (with the prompt in the clip's step 09 files if it changed).

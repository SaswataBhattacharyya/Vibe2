<!-- EXAMPLE DATA: hand-written reference for Vibe2 build step 1. Not an approved production. The take itself (T001.mp4) is not included. -->

# C02 · T001 · Discarded

| | |
| --- | --- |
| **Variant** | A (gray Blender clip, reference generation) |
| **Seed** | see `seed.txt` |
| **Prompt** | `h3.prompt.txt` in this folder (exact copy of what was sent) |
| **Provider job** | recorded in `log/jobs.jsonl` |
| **Reviewed** | with its own H3 sound, at normal speed |
| **Decision** | Discarded by the owner |

## Why

1. **Paw contact is 7 frames late.** The paw lands on clip-local frame 51; the guide's contact frame and the planned thump are on 44 (H3 put its thump on 51, with the paw). Outside the 2-frame tolerance.
2. **The mouse grows.** Between frames 30 and 60 the mouse gets about 20 % larger relative to the paw.
3. Camera move and the eye opening follow the guide correctly; the lion's identity holds.

## What the retake changes

- Keep variant A and the same references.
- In `detailed_description`, tie the contact to the sound: "the paw lands exactly on the thump at 1.83 s".
- Add one sentence: "The mouse is tiny, smaller than one of the lion's toes, and stays that size."
- Use a new seed. If the mouse still grows, run the matched variant C pair next (Blender-guide test).

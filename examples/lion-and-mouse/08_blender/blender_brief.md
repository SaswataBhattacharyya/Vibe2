<!-- EXAMPLE DATA: hand-written reference for Vibe2 build step 1. Not an approved production. -->

# Blender brief · The Lion and the Mouse

**Builds against:** `07_clips/rev/001/timing.json` (approved timing, line lengths estimated from the shot board) · `03_shotboard/rev/001/shotboard.json` · selected sheets in `04_bible/`
**Render:** 24 fps, 16:9, same resolution as the H3 output. Overlays, gizmos and text hidden.
**Versions:** gray (all proxies neutral gray) and color-coded (lion ochre, mouse slate blue, set neutral).
**Sound:** none. The guide is silent; timeline markers at each line and hard-cue frame from `timing.json`. H3 makes the dialogue and effects.

This example covers S03 in full. The other shots follow the same pattern.

## Scene scale and fixed landmarks

| Object | Proxy | Size | Position (stays fixed for the whole scene) |
| --- | --- | --- | --- |
| Fallen trunk | Cylinder | 0.8 m diameter, 7 m long | Back of clearing, left to right, 3 m behind the lion |
| Fern clump | Cone cluster | 1.2 m tall | Front left edge |
| Beech trunk | Cylinder | 0.6 m diameter | Behind the clearing, just right of center |
| Ground | Plane with leaf texture noise | 12 × 12 m | — |

## Proxies

| Actor | Parts (articulated) | Size |
| --- | --- | --- |
| `lion` → `CHR_lion` | Body, head, jaw, near foreleg (upper, lower, paw), far foreleg, tail. Eyelid as a separate box on the near eye. | 2.4 m long lying down, head 0.45 m tall |
| `mouse` → `CHR_mouse` | Body, head, tail | 9 cm body, 3 cm head |

## S03 · The lion catches the mouse

**Master frames 240–359** (shot-local 0–119), plus **4 tail frames** (local 120–123) rendered for the clip pad.

### Intent

Use the mouse's low viewpoint. Keep the lion's eye and near paw readable together. The lion wakes and the audience sees it a long beat before the mouse senses anything; then the mouse stops, the paw closes the escape route on local frame 44, then hold long enough to see the mouse react under it. Keep the near paw, visible head and forest landmarks identifiable at the start, at contact and at the release of tension.

### Camera `CAM_S03`

- 45 mm lens, 36 mm sensor width. Height 8 cm above the ground (the mouse's eye height). Level, no roll.
- **Framing at local 0:** lion's eye on the upper right third line, near forepaw at center, mouse entering lower left. Frame width at the lion is about 1.6 m, which puts the lens about **2.0 m** from the lion's head.
- **Push-in, local 12 → 36:** the lion's head must grow about **15 %** in frame. Image size scales with 1 / distance, so the new distance is 2.0 / 1.15 ≈ **1.74 m**: a straight dolly of about **0.26 m** toward the head along the lens axis. Ease-in-out (Bezier, default handles).
- **Local 36 → 123:** locked.

*Why this derivation matters:* the shot board says "grows 15 %", not "moves 0.26 m". If the set were built at a different scale, the travel would change and the picture would stay the same.

### Blocking (shot-local frames)

| Frame | Lion | Mouse |
| --- | --- | --- |
| 0 | Asleep, eyelid closed, slow breath (body scale ±1 % on a 48-frame cycle) | Enters frame left, running right, about 0.25 m/s |
| 12 | Eyelid opens over 3 frames, as the push begins | Still running |
| 15–25 | Eye open, still; only the breath moves | Still running, unaware |
| 26 | — | Stops dead, head up |
| 30 | Near forepaw lifts: shoulder rotates, paw rises about 15 cm | Frozen |
| 44 | **Contact.** Paw down, covering the mouse's body; mouse's head and whiskers stay visible in front of the pads | Pinned |
| 50 | Head lowers toward the paw over 18 frames; breathing slows | Head tilts up |
| 63–105 | Jaw opens and closes with the line L001 (rough syllable shapes are enough) | Small trembles |
| 106–119 | Hold | Hold |
| 120–123 (tail) | Breath continues to settle, no new action | Hold |

### Contact and occlusion

- On frame 44 the paw's underside touches the ground plane exactly. No intersection with the mouse proxy: the mouse sits in a small hollow under the pad.
- From 44 to 123, the paw does not move. The mouse head stays fully in front of the pad edge, never hidden.
- The near eye stays visible from 12 onward: check that the push does not hide it behind the mane proxy.

### Sound sync to check in the playblast

| Master frame | Shot-local | Event |
| --- | --- | --- |
| 252 | 12 | Music silent, birdsong thinner, eye opens |
| 284 | 44 | Paw thump (Q003) lands with contact |
| 303–345 | 63–105 | "Where are you going?" (L001) with jaw movement |

### Review before export

Watch the playblast of S02–S04 with sound at normal speed. If the catch feels late in gray boxes, fix the timing here, before any fur or foliage. If a cut has to move, record it in `cut_list.json` under `moved_cuts` and show the owner.

---
name: vibe2-stage-03-shotboard
description: Vibe2 step 3, Text shot board. Break the approved screenplay into motivated shots that carry every beat, run the cut test, and propose how the shots group into H3 clips.
---

# Step 3 · Text shot board

| | |
| --- | --- |
| **Reads** | Approved steps 01–02. The resolved profile (type → style → look → overrides). |
| **Writes** | `03_shotboard/shotboard.json`, `03_shotboard/shotboard.md` |
| **Template** | `templates/shotboard.md`; JSON shape in `core/schemas/shotboard.schema.json` |
| **Owner's review question** | Reading straight through: is every beat on screen, and does every cut give the audience something it would lose by staying? |
| **Example** | `examples/lion-and-mouse/03_shotboard/` |

## Base prompt

Read the approved screenplay, its scene intentions and the resolved profile. Describe what the audience knows before and after each scene. Play each scene through in words, including pauses and off-screen sounds. Choose the fewest setups that deliver the intended rhythm, but never fewer than one shot per beat. Explain each cut by naming what becomes visible or audible at that instant, and what would be lost by staying. For the hardest beat, consider holding instead and explain your choice. Write the selected coverage with timed blocking, framing, camera movement as growth in frame, cues and continuity into the shot board. Show the owner the sequence in reading order for revision.

## Procedure

1. **Beat map first.** For each beat in the screenplay, decide its shots before writing any of them. Rules from the movie type: at least one shot per beat, at most one beat per shot, except one continuous physical action spanning two adjacent beats, which you must name and justify.
2. **Use the style.** For each beat, apply the style's `audience_knowledge`, `pacing`, `holds` and `cut_motivation_rules`. If the style has an example for this kind of beat, follow it or say why not.
3. **Write each shot**: purpose, the beat(s) it carries, what the cut into it reveals, why it ends, intended frames (within the profile's ranges), framing (size, angle, lens, sensor, and `setup` letter), camera (a move from the profile's vocabulary, and growth in frame), blocking with shot-local frames, light, dialogue IDs, cue IDs, transition, speed effect, continuity notes.
4. **Write the cue legend** (`sound_cues`). Every `Q` ID used on the board gets an entry: hard cues with shot and frame, soft cues (ambience, music) with where they start, change and stop. List a cue on a shot only while it is audible there. Follow the style's sound rules.
5. **Cut test.** Read the whole board in order with the scene intentions. For every cut, fill "what the audience gains" and "what staying would lose". If you cannot fill both, merge or remove the shot.
6. **Check against the profile**: shot lengths inside the ranges or with a stated reason; setup letters per scene within the budget; every dialogue line to a listener has a reaction cut; every physical action at least the look's timing floor; no anti-pattern from the type, the style or the look.
7. **Group into clips** (a proposal; Step 9 finalises it). Consecutive shots in the same place with the same cast, about 6–10 s and two or three cuts per clip, never over 345 frames after rounding, and never splitting a shot. A shot too short for a clip on its own is noted for disposable handles.

## Output

- `shotboard.json`, valid against the schema. Fields per shot as in the S03 example, plus `beats` (list of beat IDs). Top level adds `beat_map` (each beat ID → its shot IDs), covering every brief beat, or exactly the beats in `direction.json` `scope_beats` when that is set. When a scene mixes genres, add `beat_genres` (beat ID → the genre that drives it), aiming at the scene's `beat_targets` from `profile.py resolve --scene`; an unlisted beat follows the lead genre.
- `shotboard.md` from the template: the read-through table with the cut test, the beat map, then one section per shot, then the clip grouping.

## Common mistakes

- A beat with no shot, or one long take that plays setup, action and reaction together.
- "Coverage for safety": angles that show nothing new.
- A cut test answer that just describes the next shot instead of naming what is gained.
- Camera moves in metres or seconds with no growth in frame.
- Ignoring the style: suspense boards that reveal the threat at the same moment as the character; comedy boards that cut close during a physical gag.
- Merging beats to fill a clip. Clips are grouped from shots, never the other way round.

## Approval

Show `shotboard.md` in reading order. On the owner's yes, record both files as step 03.

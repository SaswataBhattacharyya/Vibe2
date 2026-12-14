---
name: vibe2-stage-02-screenplay
description: Vibe2 step 2, Screenplay. Write a screenplay the owner can read as a film, carrying every approved beat, with stable IDs for lines and synced sounds and one scene-intention paragraph per scene.
---

# Step 2 · Screenplay

| | |
| --- | --- |
| **Reads** | Approved step 01: `00_brief/rev/<NNN>/brief.md`, `01_direction/rev/<NNN>/direction.json`. The resolved profile (type → style → look → overrides; see `profiles/README.md`). |
| **Writes** | `02_screenplay/screenplay.md` |
| **Template** | `templates/screenplay.md` |
| **Owner's review question** | Can you read it as a film, is every beat there, and does each scene intention say what the scene is for? |
| **Example** | `examples/lion-and-mouse/02_screenplay/screenplay.md` (one scene) |

## Decisions you make

1. **Scenes.** Split the beats into scenes where time or place changes. Number them `SC01`, `SC02`…
2. **Point of view per scene.** Whose experience does the audience follow? The camera will live at that character's eye height.
3. **What the audience knows, and when.** Use the style's `audience_knowledge` rule. In suspense the audience learns of the danger first; in comedy usually at the same moment as the character.
4. **Dialogue.** Only lines that a character would really say aloud. Keep them short; the film must work without them if the brief says so.
5. **Sound that must land on picture.** A thump, a snap, a roar: give it an ID.

## How to draft

1. Write each scene with the template: heading, a short description of the place, then action and dialogue in story order.
2. **Mark every beat** where it happens with its ID in brackets, `[B03]`, at the start of the paragraph that plays it. Every brief beat appears exactly once, in order.
3. Give each line of dialogue an ID after the speaker, `` · `L001` ``, and each hard-synced sound an ID after it, `` `Q003` ``, numbered in story order across the whole film (`core/conventions.md` §2).
4. Write action as what the audience sees and hears, in present tense. Name a camera move only where it carries meaning ("Close on the lion's eye").
5. End each scene with its **scene intention**: one paragraph saying whose point of view we follow, what the audience knows going in, what changes, and which sight or sound reveals it.
6. End the screenplay with a **beat check**: a table of every beat ID and the scene it plays in. If a beat is missing, the draft is not finished.

## Common mistakes

- A missing beat, or two beats squeezed into one sentence so neither can be filmed.
- A scene intention that restates the plot instead of naming the change and what reveals it.
- Camera directions on every line. The shot board does the shots.
- Music cues in the screenplay. Music is decided at Step 3 and Step 7.
- Lines that explain what the picture already shows.
- Renumbering line or cue IDs after the owner has approved a revision. New lines get new numbers.

## Approval

Show the whole screenplay, then the beat check. On the owner's yes, record it as step 02. If the owner later changes an approved line, follow "Before any change to approved work" in `core/handoff.md`.

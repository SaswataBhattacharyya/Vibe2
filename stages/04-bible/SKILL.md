---
name: vibe2-stage-04-bible
description: Vibe2 step 4, Character and world build. Write one ready-to-run image prompt per character, prop and location sheet, in the chosen look, and let the owner choose the sheets early.
---

# Step 4 · Character and world build

| | |
| --- | --- |
| **Reads** | Approved steps 01–03. The resolved profile, especially the look. |
| **Writes** | `04_bible/<character|prop|location>/<SHEET_ID>/prompt.md`, and the empty `candidates/` folder beside each |
| **Template** | `templates/sheet_prompt.md` |
| **Owner's review question** | Do these sheets describe the characters and places you see? Do you want to fill and choose them now, before the storyboard? |
| **Example** | `examples/lion-and-mouse/04_bible/` |

## Decisions you make

1. **Which sheets.** One per speaking or acting character; one per location in the screenplay; one per prop that the story depends on (the net, the rope). Not for background extras. Sheet IDs `CHR_`, `PRP_`, `SET_` + a short name.
2. **Identity marks.** One or two visible marks per character that every later image and take must hold (a scar, an ear notch, a fur pattern). These go in the prompt and in the notes.
3. **Scale.** Real sizes from the look's `scale_rules` and the story. State them in every sheet that shares a frame with another.
4. **Fixed landmarks** for each location: the objects that must stay in place in every shot there.
5. **Blender proxy color** per character, distinct from each other and from the set, for the color-coded guide.

## How to draft

Fill `templates/sheet_prompt.md` for each sheet:

- Start the prompt with the look's `image_prompt.prefix`, end it with its `suffix`, and use its `negative` plus anything specific to this sheet.
- Characters: a turnaround on a plain neutral background (front, three-quarter, profile, head close-up), same animal in every view.
- Locations: the views the shot board actually uses (a wide, and one at the point-of-view character's eye height).
- Props: the object alone, plus one view at the scale it appears on screen.
- List where the sheet is used: shots, and later panels and clips.

## Choosing early

Ask the owner whether to fill and select the sheets now. If yes, generate candidates only after their Generate approval, or let them drop files into `candidates/`. Record their choice with `approve.py select`. Step 5 then cites the selected images. If they want all prompts first, Step 5 cites sheet IDs and Step 6 resolves them.

## Common mistakes

- A character described differently in two sheets (fur color, size).
- No identity marks, so H3 has nothing stable to hold.
- Look words mixed up: a realistic look with "cute big eyes", an anime look with "photograph".
- Location sheets that do not show the point-of-view height the film lives at.
- Generating images without the owner's Generate approval.

## Approval

Show every sheet prompt in one message. On the owner's yes, record them as step 04. Selections are recorded separately, whenever the owner chooses.

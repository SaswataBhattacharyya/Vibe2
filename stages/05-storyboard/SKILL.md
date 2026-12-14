---
name: vibe2-stage-05-storyboard
description: Vibe2 step 5, Storyboard. Write comic-book panel prompts frame by frame through the shot board, each citing the selected sheets, with one empty image slot per panel.
---

# Step 5 · Storyboard

| | |
| --- | --- |
| **Reads** | Approved steps 01–04, selected sheets if any. The resolved profile. |
| **Writes** | `05_storyboard/<PANEL_ID>.prompt.md` (the image slot `<PANEL_ID>.png` stays empty) |
| **Template** | `templates/panel_prompt.md` |
| **Owner's review question** | Read the panels in order: do they tell the story frame by frame, matching the shot board? |
| **Example** | `examples/lion-and-mouse/05_storyboard/P004–P006.prompt.md` |

## Which panels

- **One panel at the first frame of every shot.**
- **One more at each change inside a shot** that the audience must read: a contact, a reveal, the start of a line, the end pose of a camera move.
- Number panels `P001`, `P002`… in edit order. Record each panel's shot and shot-local frame.

A shot board of 40 shots usually needs 50 to 70 panels. If it needs many more, the shots may be doing too much; tell the owner.

## How to draft

Fill `templates/panel_prompt.md` for each panel:

1. Start with the look's `image_prompt.prefix`. State the framing exactly as the shot board does: size, angle, height, lens.
2. Place every character and landmark where the blocking puts them on that frame, with screen direction and relative size.
3. Cite sheets by ID ("the lion, as in CHR_lion"). If the sheet is already selected, Step 6 will attach the file.
4. Light as the shot board says, then the look's `suffix`.
5. One line of mood: what the audience should read in this frame.
6. Consecutive panels in one shot repeat the framing and change only what changed.

## Common mistakes

- A panel that contradicts the shot board (wrong framing, wrong side, wrong size).
- Describing the character again in full instead of citing the sheet, so details drift.
- Screen direction flipped between consecutive panels with no motivated turn.
- Missing the panel for the key moment (the contact, the reveal).
- Panels for moments between shots that the film never shows.

## Approval

Show the panel prompts in order with their shot and frame. On the owner's yes, record them as step 05.

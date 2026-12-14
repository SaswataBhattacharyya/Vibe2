---
name: vibe2-stage-06-slots
description: Vibe2 step 6, Fill the slots. Get every sheet and panel image filled, have the owner choose among candidates, and flag any image that contradicts the shot board before sound and Blender start.
---

# Step 6 · Fill the slots

| | |
| --- | --- |
| **Reads** | Approved steps 03–05; files in the sheet `candidates/` folders and panel slots. |
| **Writes** | `04_bible/*/*/selected.json` (through `approve.py select`), `05_storyboard/<PANEL_ID>.png` |
| **Tool** | `scripts/check_slots.py` |
| **Owner's review question** | For each slot with several candidates, which one? For any flagged panel, keep, regenerate or edit? |

## Procedure

1. Run `python3 scripts/check_slots.py <production>`. It lists empty slots, slots with candidates but no selection, and selections whose file has changed since it was chosen.
2. **Show the owner the list** and ask how they want to fill it: generate (name the tool and the count), drop files themselves, or a mix.
3. **Generate only after the owner's Generate approval** for the named tool and count. Record each job with `approve.py job` before waiting. Resolve sheet IDs in panel prompts to the selected sheet images as references.
4. For each sheet with candidates, show them side by side and **let the owner choose**. Record with `approve.py select`.
5. **Check panels against the shot board** before asking for panel approval:
   - framing and camera height match the shot;
   - characters on the side and facing the blocking says;
   - relative sizes right (the look's `scale_rules`);
   - identity marks present;
   - fixed landmarks where the location sheet puts them.
   Flag each contradiction with the panel, what is wrong and a suggested fix.
6. When `check_slots.py` reports nothing empty, unselected or changed, show the full board of images in order and ask for approval of step 06.

## Common mistakes

- Treating a dropped file as selected. It is a candidate until the owner chooses.
- Generating more images than the owner approved, or with another tool.
- Approving panels that contradict the shot board "because they look good". Flag them; the owner decides.
- Replacing an image under the same filename without telling the owner. Its hash changes, and everything that cited it becomes stale.

## Approval

On the owner's yes to the full board, record step 06 with the selected panel images as outputs.

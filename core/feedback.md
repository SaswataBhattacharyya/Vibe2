# Feedback vocabulary

The words the owner, the Studio and every agent use when they record a reaction (spec `core/specs/rev6.md` §7). One vocabulary, so feedback from the Studio, the Approve dialog and chat can be grouped.

## Verdict

| Value | Means |
| --- | --- |
| `good` | Keep this; worth repeating. A `good` with Teach on is a lesson too ("always do this"). |
| `needs_change` | Right idea, wrong amount or detail. |
| `wrong` | The decision itself is wrong. |

## What (one or more)

| Value | Covers | Typical lesson lands in |
| --- | --- | --- |
| `story` | Beats missing, squeezed or in the wrong order; scene intention | type, genre |
| `coverage` | Which setups, how many, what each cut reveals | style |
| `camera` | Position, height, move, lens | style (genre for framing during a wait or a gag) |
| `timing` | Shot length, holds, where a cut or contact lands | style numbers, genre numbers |
| `performance` | Blocking, gesture, delivery register | genre |
| `light` | Lighting plan (key, contrast, motivation) | genre; light *rendering* is look |
| `sound` | Ambience, effects, silence, music entry | genre; sound-to-cut grammar is style |
| `continuity` | Identity, size, position or light that changes between shots | model rules (image, first-frame, h3) |
| `look` | Palette, texture, character design | look |
| `model_behavior` | A model ignored or misread an instruction | that model's rules |

## Teach

Teach is **off** by default: the feedback fixes this item, or with the agent's help this project (`settings/overrides.json`). Only the owner turns it on and picks the target: type, genre (which one), style, look, or a model's rules (h3, image, first-frame, blender, bgm). The agent may ask "Teach this to *Riki Classic*?" when the same correction repeats; it never sets Teach itself.

**Where a lesson belongs.** Ask: would this still be true with a different video model? If not, it is a model rule. Would it still be true in a comedy scene? If not, it is a genre rule. Would it still be true in a different film? If not, it is project-only. "Cylinders came back in C01" is an H3 rule; "hold longer on the mouse after the paw lands" is a suspense genre rule; "the mouse is always shot from ground level" is project-only.

## Edits and retakes

- A direct edit by the owner (a shot length, a camera, a prompt line) is logged in `log/changes.jsonl` and, when the edited field has a trace, saved as an `edit` signal. Edits are weaker than feedback and never become lessons on their own: they appear as supporting evidence under a Teach-marked signal, or as a "Teach this?" suggestion.
- A discarded take's `reason.md` becomes a `retake` signal (`feedback.py import-retakes`). Write reasons with the `what` words above.

## Writing a good note

Name the item, what happened, and what should happen instead, in film terms: "S03: the cut to the mouse comes 10 frames after the paw lands; hold 24 more frames on the mouse under the paw." Not "feels off".

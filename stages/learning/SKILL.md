---
name: vibe2-learning
description: Vibe2 assimilate learning. Turn the owner's Teach-marked feedback into a proposed new version of a type, genre, style, look or model-rules preset, prove it on the fixture scene, and record it only after the owner approves each rule.
---

# Assimilate learning

| | |
| --- | --- |
| **When** | The owner presses **Assimilate learning** in the Studio's Learning drawer, or asks in chat, at any time in a project or at its end. |
| **Reads** | `feedback/signals.jsonl` (Teach-on signals), the change log and prompt traces they cite, the pinned presets, the library's current versions, `core/ownership.json`, `core/feedback.md`. |
| **Writes** | `feedback/proposals/PRP-NNN/` (`proposal.json`, `diff.md`, `fixture/old/`, `fixture/new/`). After approval, `learn.py` writes the new library version. |
| **Tools** | `scripts/learn.py pending | draft | fixture | decide`, `scripts/feedback.py list`, `scripts/trace.py explain`, the stage pack of the affected step |
| **Owner's review question** | For each rule: should the director always do this, under this preset, from now on? |

## Procedure

1. **List what is waiting**: `learn.py pending <production>`. Only signals the owner marked Teach are learned. Unmarked signals and plain edits may only be shown as supporting evidence.
2. **Group** signals that ask for the same thing in the same target. One group becomes one rule change.
3. **Check the target.** Use the trace of the item the signal is on: the preset rule that wrote the criticised line is the default target. Then apply the test in `core/feedback.md`: a lesson that only fits this story is **project-only**; flag it before drafting. A lesson about a model's behaviour goes to that model's rules, never into a style or genre.
4. **Never into Normal.** If the target is a `normal` preset, ask the owner for a name and an intent line, then `settings.py fork`. Draft against the fork.
5. **Draft the change** as the smallest diff that captures the lesson, in the target's own field (`core/ownership.json` says which fields it may touch). Prefer changing a number or adding one precise rule over rewriting prose. Write it in film terms an agent can apply without judgement calls ("hold 36–72 frames on the victim after a payoff contact", not "hold a bit longer"). Choose the bump: patch for wording, minor for a new or changed rule, major for a reversal. Run `learn.py draft` with the change list and the signal IDs.
6. **Check for conflicts** against the target's existing rules, its parent, and the other settings' rules for the same decision. A new rule that contradicts an inherited one must say it replaces it (`__remove`) and is a major bump.
7. **Prove it on the fixture.** Re-run the stage the rule feeds on the fixture scene, the Lion & Mouse catch (brief beats B03–B05 from `examples/lion-and-mouse-full/00_brief/brief.md`), once with the old version and once with the new, in a scratch copy, never in the live production. For a genre, style or type rule that is the shot board (step 03) for those beats; for a look or image rule, the image prompts (steps 04–05); for an H3, first-frame or Blender rule, that clip's prompt or brief. Generation is not part of the fixture: compare the text outputs only, unless the owner gives a Generate approval. Save both to `fixture/old/` and `fixture/new/` and run `learn.py fixture`.
8. **Show the owner each rule**: the diff, the signals that taught it (with the item and the note), and the fixture outputs side by side with one sentence on what changed and whether anything else changed that should not have. One rule per decision.
9. **Record the owner's decision** per rule: `learn.py decide <proposal> approve | reject | project-only --owner-note "<their words>"`. Approve requires the fixture. Edit means revise the draft and show it again.
10. **Tell the owner** the new version exists and that projects keep their pinned version until they upgrade from the chip.

## Common mistakes

- Learning from an edit the owner never marked Teach.
- Writing a story-specific fix into a genre or style.
- Putting a model failure ("H3 ignored the first frame") into a style.
- A vague rule that two agents would apply differently.
- Skipping the fixture, or running it in the live production.
- Changing Normal, or changing a running project's pin.

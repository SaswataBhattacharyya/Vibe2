---
name: vibe2-stage-01-brief
description: Vibe2 step 1, Brief and direction. Turn the owner's idea into an approved brief with numbered story beats, and choose the type, style and look that will direct every later step.
---

# Step 1 · Brief and direction

| | |
| --- | --- |
| **Reads** | Nothing from the production (first step). The profile folders under `profiles/`. A reference video only if the owner supplies one. |
| **Writes** | `00_brief/brief.md`, `01_direction/direction.json` |
| **Templates** | `templates/brief.md`, `templates/direction.json` |
| **Owner's review question** | Is this the film you want, with every beat you care about, in this type, style and look? |
| **Example** | `examples/lion-and-mouse-full/00_brief/brief.md` (beats), `examples/lion-and-mouse/01_direction/direction.json` |

## If the production does not exist yet

Follow "Starting a new production" in `core/handoff.md`: get a working title, create the folder with `scripts/new_production.py`, then continue here.

## What to ask

Ask only what the owner has not already said, in one message, most important first:

1. **The story or idea**, in the owner's words. If they have beats in mind, ask for them in order.
2. **How it should feel** and what the audience should feel at the end.
3. **Who it is for**, and whether it must work without words.
4. **Length**, **aspect ratio** (default 16:9) and **frame rate** (24 fps).
5. **Must keep** and **must avoid**: moments that must be in the film, things that must not.
6. **Type, style and look.** List what exists in `profiles/` with one line each, and recommend one of each with a reason. The owner chooses. A style can also be built from a reference video (a later stage).

## How to draft

1. Fill `templates/brief.md`. Keep the owner's words where you can.
2. **Write the beats.** One beat is one story event the audience must see happen: something changes. Number them `B01`, `B02`… in story order.
   - Every beat the owner named is in the list, in their order, in their words where possible.
   - When the story needs a beat the owner did not name (a cause, a release, a payoff), add it and mark it *added*. Never drop or merge an owner's beat.
   - A beat is not a shot. "The mouse jumps onto the lion's tail" is one beat; it may become three shots later.
3. Fill `templates/direction.json` with the chosen type, style and look and their current versions (read from the profile files). If the owner wants to direct only part of the brief now (a trial, or one act at a time), list those beat IDs in `scope_beats`; never trim the brief to do it. Add an override only when the owner asks for something the profiles would not do, with the reason and the shots or scenes it applies to.

## Common mistakes

- Dropping, merging or reordering the owner's beats. Vibe1's main fault was exactly this.
- Writing shots instead of beats ("close-up of the paw").
- Choosing the style or look for the owner instead of recommending.
- Putting rendering choices (anime, realistic) in the style, or directing choices in the look.
- Asking a long questionnaire when the owner has already answered most of it.

## Approval

Show the brief, including the full beat table with *added* beats marked, and the direction in one message. On the owner's yes, record both files as step 01 with `scripts/approve.py`.

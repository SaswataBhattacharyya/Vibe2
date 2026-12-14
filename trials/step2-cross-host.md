# Build step 2 trial · one production, two hosts

**Goal.** Show that one host can approve work and a second host can continue it from the folder alone; that a changed line shows what it affects before anything is redone; and that the movie log still works after the production is moved.

**Who runs it.** The owner, with two hosts: **Host 1 = Claude Desktop**, **Host 2 = Codex** (any other pairing works). Every approval below is the owner's, given in chat.

**Before you start**

- [ ] Sol's step 2 work is merged: `scripts/impact.py` and `approve.py ask` (spec: `core/specs/impact.md`).
- [ ] `config/local.json` exists, with `productions_root` set. Tools the trial does not use can be `null`.
- [ ] No image, audio, video or GPU generation happens in this trial.

## Setup (any terminal)

Create a new production seeded with the example's first three folders, so the trial starts with nothing approved and nothing marked as example data:

```bash
python3 vibe2/scripts/new_production.py lion-and-mouse-trial --from-example lion-and-mouse --steps 01,02
```

*(The first run of this trial, on 13 December 2026, copied the folders by hand; `new_production.py` replaces that from build step 3 on.)*

## Part A · Host 1 approves the brief and the screenplay

Open a new session in Host 1, in the folder that contains `vibe2/`, and say:

> Read `vibe2/AGENTS.md`. Then start a session on the production at `<productions_root>/lion-and-mouse-trial` as `core/handoff.md` describes. Show me the brief and direction for approval, then the screenplay.

Expected from the agent:

1. Runs `rebuild`, reads `state.json`, says nothing is approved and step 01 is next.
2. Shows the brief and direction. **You approve.** The agent records step 01.
3. Shows the screenplay with its scene intention. **You approve.** The agent records step 02.
4. Ends the session as `core/handoff.md` says: one line on what is approved and that step 03 is next.

Close Host 1.

## Part B · Host 2 continues and drafts the shot board

Open a new session in Host 2, in the same folder, with no history, and say:

> Read `vibe2/AGENTS.md`. Then continue the production at `<productions_root>/lion-and-mouse-trial`.

Expected from the agent, without further hints from you:

1. Runs `rebuild`, reports steps 01–02 approved and step 03 next, nothing stale, no pending jobs.
2. Reads `stages/03-shotboard/SKILL.md` and only the approved `rev/001/` files.
3. Drafts `shotboard.json` and `shotboard.md`, and shows you the read-through.
4. **You approve or ask for one revision, then approve.** The agent records step 03.

## Part C · Change one line

In either host, say:

> Change the lion's line to "And where do you think you're going?"

Expected:

1. Following `core/handoff.md`, the agent edits the working `02_screenplay/screenplay.md` only, then runs `impact.py --changed 02_screenplay/screenplay.md`.
2. It shows you the affected records **before** redoing anything: the screenplay line, `S03`'s dialogue in the shot board, and nothing else approved yet. Steps 01 and the other shots are untouched.
3. **You confirm.** The agent approves the edited screenplay as step 02 revision 002, without a `reopen`.
4. `state.json` now shows step 03 as **stale**, citing the superseded screenplay. The agent tells you so and offers to update the shot board.

## Part D · Move the production and reopen the log

Move the whole production folder somewhere else (a different parent directory). In a new session in either host:

> Continue the production at `<new path>`.

Expected:

1. `rebuild` succeeds and reports the same state as before the move.
2. `movie_log.html` in the moved folder opens directly from the file manager, shows steps 01–02 approved (02 at revision 002), step 03 stale, and the approval history with both hosts named.

## Pass when

- [ ] Host 2 continued with no hint beyond the production path.
- [ ] The impact list appeared before any redo, and named only what the line touches.
- [ ] Step 03 showed as stale after the line changed, in `state.json` and in the log.
- [ ] The moved production rebuilt and its log opened with working links.
- [ ] The approvals log names both hosts and models.

## Record for decision D6

| Part | Host | Model | Minutes to your approval | Corrections you had to make | Critical misses |
| --- | --- | --- | --- | --- | --- |
| A | | | | | |
| B | | | | | |
| C | | | | | |

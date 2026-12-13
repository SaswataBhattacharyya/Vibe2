# Handing a production between hosts

Any agent in any host can stop after an approval, and another can continue from the folder alone. Nothing about the previous session is needed: no chat history, no memory, no notes outside the production.

## Ending a session

1. Make sure the owner's last decision is recorded (`scripts/approve.py`). An unrecorded yes is lost.
2. If a provider job is still running, its job ID must be in `log/jobs.jsonl`.
3. If you asked the owner a question they have not answered, record it with `approve.py ask --step NN --question "…"`. It shows as the open question until the owner decides on that step.
4. Tell the owner in one line: the last approved step and what comes next.

Do not write handoff notes in other files. If something matters to the next agent, it belongs in an approved file or the log.

## Starting a session

1. Read `vibe2/README.md`, `core/conventions.md`, `core/approvals.md` and this file.
2. Run `python3 scripts/approve.py <production> rebuild`, then read `state.json`. Rebuilding first means you see the folder as it is now, not as the last host left it.
3. If `pending_jobs` is not empty, check each job by its recorded ID before anything else.
4. If any item is `stale`, tell the owner what is stale and why, before drafting anything new.
5. Open the stage pack for `next_step` under `stages/`. Read only the approved revisions it lists as inputs, from their `rev/<NNN>/` paths.
6. Tell the owner, in one or two lines, where the production stands and what you will draft next. Then draft.

## Before any change to approved work

When the owner asks to change something already approved (a line, a camera, a length, an image):

1. Run `python3 scripts/impact.py <production> --id <ID>` for each stable ID the change touches (see `core/specs/impact.md`).
2. Show the owner the list of affected records, grouped by step, and what each would need redone.
3. Only after the owner confirms, reopen the earliest affected step, make the change, and get it approved. Later steps then show as stale until they are redone or confirmed unchanged.

Untouched approved work is reused. Never redo a step the impact list does not name.

## What the owner can expect from any host

The same production gives the same `state.json` and the same `movie_log.html` in every host, because both are rebuilt from the log. If two hosts disagree, the log is right.

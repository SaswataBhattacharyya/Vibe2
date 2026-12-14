# Handing a production between hosts

Any agent in any host can stop after an approval, and another can continue from the folder alone. Nothing about the previous session is needed: no chat history, no memory, no notes outside the production.

## Ending a session

1. Make sure the owner's last decision is recorded (`scripts/approve.py`). An unrecorded yes is lost.
2. If a provider job is still running, its job ID must be in `log/jobs.jsonl`.
3. If you asked the owner a question they have not answered, record it with `python3 scripts/approve.py <production> ask --step NN --question "…" --host <host> --model <model>`. It shows as the open question until the owner decides on that step.
4. Tell the owner in one line: the last approved step and what comes next.

Do not write handoff notes in other files. If something matters to the next agent, it belongs in an approved file or the log.

## Starting a new production

1. Ask the owner for a working title. Make a slug from it (`core/conventions.md` §10).
2. Run `python3 scripts/new_production.py <slug>`, or `--path <folder>` if the owner named a place. Tell the owner where it was created.
3. Continue with "Starting a session" below; step 01 is next.

## Starting a session

1. Read `vibe2/README.md`, `core/conventions.md`, `core/approvals.md` and this file.
2. Run `python3 scripts/approve.py <production> rebuild`, then read `state.json`. Rebuilding first means you see the folder as it is now, not as the last host left it.
3. If `pending_jobs` is not empty, check each job by its recorded ID before anything else.
4. If `open_question` is not null, show it to the owner and wait for their answer before drafting anything new.
5. If any item is `stale`, tell the owner what is stale and why, before drafting anything new.
6. Open the stage pack for `next_step` under `stages/`. Read only the approved revisions it lists as inputs, from their `rev/<NNN>/` paths.
7. Tell the owner, in one or two lines, where the production stands and what you will draft next. Then draft.

## Before any change to approved work

When the owner asks to change something already approved (a line, a camera, a length, an image):

1. Make the change in the working file of the earliest affected step only (for a changed line, `02_screenplay/screenplay.md`). Do not touch later steps yet.
2. Run `python3 scripts/impact.py <production> --changed <that file>`. If you cannot edit first (an image swap, a length change decided in chat), run `--id <ID> --kind <kind>` for each stable ID instead. See `core/specs/impact.md`.
3. Show the owner the affected records, grouped by step, and what each would need redone.
4. If the owner confirms, approve the edited file as the step's next revision (`approve.py approve --step NN --expect-prior <current revision>`). No `reopen` is needed. Later steps then show as stale until they are redone or confirmed unchanged.
5. If the owner declines, restore the working file from the step's latest `rev/<NNN>/` copy.

Use `approve.py reopen` only when a change cannot be finished in this session, so the next host sees the step as open.

Untouched approved work is reused. Never redo a step the impact list does not name.

## What the owner can expect from any host

The same production gives the same `state.json` and the same `movie_log.html` in every host, because both are rebuilt from the log. If two hosts disagree, the log is right.

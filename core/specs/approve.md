# Spec · `scripts/approve.py`

The only writer of `log/`, `rev/` and `state.json`. The agent calls it in the same turn as the owner's decision. Behaviour is defined by `core/approvals.md` and `core/conventions.md`; this spec fixes the interface.

## Commands

```text
python3 scripts/approve.py <production> approve --step NN [--item ID] --files PATH... \
        [--expect-prior NNN] --owner-note TEXT --host TEXT --model TEXT
python3 scripts/approve.py <production> select  --sheet SHEET_ID --file PATH --owner-note TEXT ...
python3 scripts/approve.py <production> reject  --step 11 --item CLIP/TAKE --reason PATH ...
python3 scripts/approve.py <production> reopen  --step NN [--item ID] --owner-note TEXT ...
python3 scripts/approve.py <production> job     --item ID --provider NAME --job-id ID --status STATUS \
        [--request PATH] [--seed N]
python3 scripts/approve.py <production> rebuild
```

`--expect-prior` defaults to the latest revision the agent saw in `state.json`; `000` means "I believe nothing is approved yet".

## `approve`

1. Resolve and validate every `--files` path: inside the production, exists, belongs to a folder that step writes (table in `conventions.md`).
2. Validate JSON files against their schema (see `schemas.md`); refuse on failure.
3. Compute SHA-256 for each file.
4. **Stale check.** If the latest revision of this step (and item) is not `--expect-prior`, refuse with exit 2 and print the latest revision, its time, host and note.
5. **Idempotence.** If the set of `{path, sha256}` equals the latest revision's outputs, do nothing and exit 0 with `"unchanged": true`.
6. **Inputs.** Record the latest approved revision of each upstream step as `inputs` with their hashes (upstream map: step N reads all approved steps < N that it depends on; for step 1 build, use "all lower approved steps").
7. **Freeze.** Copy each file to `<folder>/rev/<NNN>/<filename>` (per-item: `<folder>/<ITEM>/rev/<NNN>/`). Never overwrite an existing `rev/` folder.
8. Append one line to `log/approvals.jsonl`.
9. `rebuild`.

## `select`

Records the owner's choice of a candidate image: writes `selected.json` (path, hash, time, note) beside the sheet's `prompt.md`, appends a `select` line, and rebuilds. Selecting a different file, or the same filename with a new hash, marks every later approved item that cited the old hash as **stale**.

## `reject`

Appends a `reject` line for a take. Requires `reason.md`, `h3.prompt.txt` and `seed.txt` in the take's `discarded/<TAKE>/` folder; refuses if any is missing.

## `reopen`

Appends a `reopen` line. The step's status becomes `open`; its approved revisions stay frozen. Downstream items that depend on it are listed as stale.

## `job`

Appends a line to `log/jobs.jsonl`. Must be called with `--status submitted` and the provider job ID **before** the agent waits on the job.

## `rebuild`

Reads the two logs and the folder and rewrites `state.json` (schema in `schemas.md`), then calls `build_log.py`. Computes:

- **status per step**: `approved` when the latest line is an approval and no input is stale; `stale` when an input hash no longer matches the latest approved revision; `open` when reopened or partly approved; otherwise `not_started`.
- **next_step**: the lowest step that is not approved.
- **empty_slots**: image files named as slots in prompt files (`**Slot:**` line) that do not exist, grouped by step (sheets and panels → 06, first frames → 10).
- **pending_jobs**: jobs whose latest status is `submitted` or `running`.

`rebuild` from the logs alone must produce the same `state.json` byte for byte (sorted keys, two-space indent, `rebuilt_at` taken from the last log line, not the clock).

## Concurrency

Take an exclusive lock on `log/.lock` (`fcntl.flock`) for every write command. A second process waits up to 10 s, then exits 2.

## Tests

The approval replay in `examples/lion-and-mouse/README.md`, plus: stale refusal, idempotent repeat, same-name image replacement marking dependents stale, crash between freeze and log append (rerun completes cleanly), and `rebuild` determinism.

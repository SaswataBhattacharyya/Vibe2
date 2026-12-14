# Specs for Sol · build step 1

These specs hand the code parts of build step 1 to Sol in Codex. Claude wrote them; Sol writes the code. Neon cross-checks the result against these files and against `core/conventions.md` and `core/approvals.md`, which are the contract.

## What to build in step 1

| Deliverable | Spec | Lands at |
| --- | --- | --- |
| Smallest schemas the S03 example needs | `schemas.md` | `core/schemas/*.schema.json` |
| Machine config template | `local_config.md` | `config/local.example.json` |
| Approval helper | `approve.md` | `scripts/approve.py` + tests |
| Static movie log | `build_log.md` | `scripts/build_log.py` + tests |
| Relocation check | `relocation_check.md` | `scripts/check_relocation.py` |

## What to build in step 2

| Deliverable | Spec | Lands at |
| --- | --- | --- |
| Change-impact preview | `impact.md` §1 | `scripts/impact.py` + tests |
| Open question | `impact.md` §2 | `approve.py ask` + schema update |
| Rebuild safety after a move | `impact.md` §3 | tests only |

## Step 2 follow-ups (before build step 3)

| Deliverable | Spec | Lands at |
| --- | --- | --- |
| Optional tools in the config | `step2_followups.md` §1 | `scripts/_config.py`, `config/local.example.json` |
| Create a production | `step2_followups.md` §2 | `scripts/new_production.py` + tests |
| Fixed host names | `step2_followups.md` §3 | `approve.py`, `approval_line.schema.json` |

## Build steps 3 and 4

| Deliverable | Spec | Lands at |
| --- | --- | --- |
| Profile schemas, resolver, beats, slot check | `step3.md` | `scripts/profile.py`, `scripts/check_slots.py`, schemas |
| Timing revisions: draft, check, radio-play mix, cut-list check | `step4.md` | `scripts/timing.py` + tests |

## Ground rules for every script

- **Python 3.10+ standard library only.** No third-party packages, so the folder runs on any machine with Python.
- **Nothing outside `vibe2/`.** No import from the parent checkout, no path that climbs out with `../`, no absolute path in code. Resolve `vibe2/` from the script's own location.
- **Production paths are relative to the production folder** and use `/`.
- **Atomic writes.** Write to a temporary file in the same folder, then rename. A crash never leaves a half-written `state.json`, log line or HTML file.
- **No network.**
- **Clear errors.** Exit code 0 on success, 2 on a refused decision (stale revision, unknown step), 1 on any other error, with a one-line human message on stderr and a JSON result on stdout.
- **Tests** live in `vibe2/tests/`, run with `python3 -m unittest discover vibe2/tests`, and use temporary copies of `examples/lion-and-mouse/`, never the example itself.

## Acceptance for step 1

1. The replay in `examples/lion-and-mouse/README.md` passes, including the idempotent repeat and the refused stale approval.
2. The generated `movie_log.html` opens from `file://` with no console errors and shows S03.
3. `check_relocation.py` passes on the skeleton in an isolated copy.
4. Every example JSON file validates against its schema.

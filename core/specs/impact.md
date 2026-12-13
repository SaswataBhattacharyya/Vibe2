# Spec · build step 2 · `scripts/impact.py` and `approve.py ask`

Build step 2 proves that one host can approve work and another can continue it, and that a change to approved work shows what it affects **before** the owner commits. Step 1's `approve.py` already marks items stale **after** a new revision is approved. Step 2 adds the preview, and a way to record an open question.

## 1. `scripts/impact.py` (read-only)

```text
python3 scripts/impact.py <production> --id ID [--id ID ...]
python3 scripts/impact.py <production> --changed PATH
```

Writes nothing. Reads only the latest approved revision of each step (from the approvals log and `rev/` folders), plus the working file given to `--changed`.

### `--id`

Accepts any stable ID from `core/conventions.md` §2: `SC01`, `S03`, `P005`, `C02`, `C02/T001`, `CHR_lion`, `L001`, `Q003`.

### `--changed PATH`

`PATH` is a working file of an approved step (for example `02_screenplay/screenplay.md`). Diff it line by line against the same file in the step's latest `rev/`. Collect every stable ID that appears on a changed, added or removed line, and on the nearest preceding line that names a speaker, shot or scene (so editing the text under `> **LION (S1)** · L001` yields `L001`). Then run as `--id` with those IDs. If the diff touches no ID, report "no traced records" and the changed line numbers, so the agent can ask the owner what the change means.

### Relations to follow

| From | Found in | Leads to |
| --- | --- | --- |
| Line `L…` | `timing.json` `lines[]` (`shot`, `continues_into`); `shotboard.json` `shots[].dialogue` | its shot(s); its voice file |
| Cue `Q…` | `timing.json` `cues[]`; `shotboard.json` `shots[].cues` | its shot (hard cues only) |
| Shot `S…` | `shotboard.json`; `timing.json` `shots[]`; `cut_list.json` | its panels (`shots[].panels`), clips (`refs.json` `shots[]`) |
| Sheet `CHR_/PRP_/SET_` | `shots[].sheets`; panel prompts (`**Cites:**` line); `first_frame.prompt.md` | panels, first frames, clips |
| Panel `P…` | `shots[].panels` | its shot |
| Clip `C…` | `09_clips/<C>/refs.json` | its takes in `10_takes/<C>/` |

Also report any approved text file that mentions the ID literally (word boundary match) and is not already covered, as "mentioned in".

### What each kind of change reopens

Apply `core/conventions.md` §8. The agent passes the kind with `--kind` when it knows it; otherwise list the union and mark the kind as unknown.

| `--kind` | Reopens |
| --- | --- |
| `line` | voice take and `timing.json` (07), the Blender shot (08), every clip carrying the line (09) and their takes (11) |
| `camera` | the panel(s) (05), the Blender shot (08), the clip (09), its first frame (10) and takes (11) |
| `length` | `timing.json` (07), the cut list (08), every clip the shot belongs to (09, 10, 11) |
| `image` | panels, first frames and takes that cited the old hash |

### Output

Human-readable table on stdout, then the same as JSON with `--json`. Sample for `--id L001 --kind line` on the replayed example (approved steps 01–05, 07–09 and 11):

```json
{
  "ids": ["L001"],
  "kind": "line",
  "affected": [
    {"step": "02", "item": null, "path": "02_screenplay/screenplay.md", "record": "L001", "action": "redo", "revision": "001"},
    {"step": "03", "item": null, "path": "03_shotboard/shotboard.json", "record": "S03.dialogue", "action": "redo", "revision": "001"},
    {"step": "07", "item": null, "path": "07_audio/timing.json", "record": "L001", "action": "redo", "revision": "001"},
    {"step": "08", "item": null, "path": "08_blender/blender_brief.md", "record": "L001", "action": "review", "revision": "001"},
    {"step": "09", "item": "C02", "path": "09_clips/C02/refs.json", "record": "<Audio 1>", "action": "redo", "revision": "001"},
    {"step": "11", "item": "C02/T001", "path": "10_takes/C02/discarded/T001", "record": "T001", "action": "none (discarded)", "revision": "001"}
  ],
  "unaffected_steps": ["01", "04", "05"]
}
```

`action` is `redo` for approved work that must be regenerated, `review` for approved text that mentions the ID but may not change, and `none (discarded)` for rejected takes. Steps never approved are not listed in `affected` or in `unaffected_steps`: the preview answers only which approved work the change would make stale. (Steps 06 and 10 are absent from the sample for that reason.)

### Expected results on the S03 example (after the step 1 replay)

| Command | Must list | Must not list |
| --- | --- | --- |
| `--id L001 --kind line` | 02 screenplay (source), 03 `S03.dialogue`, 07 `L001`, 08 brief (mentions), 09 `C02` | 04, 05, 10 |
| `--id S03 --kind camera` | 05 `P004–P006`, 08 `CAM_S03`, 09 `C02` | 07 |
| `--id CHR_mouse --kind image` | 05 `P004–P006`, 09 `C02` first-frame prompt | 07, 08 |
| `--changed 02_screenplay/screenplay.md` after editing the text of L002 | 02 screenplay (source); 07 `L002` (S04 and S05 are outline-only, so no 03 shot record) | `L001`, `C02` (clip `C03` is not approved in the example, so it is not listed) |

## 2. `approve.py ask`

```text
python3 scripts/approve.py <production> ask --step NN --question TEXT --host TEXT --model TEXT
```

Appends a `question` line to `log/approvals.jsonl` (`kind: "question"`, `step`, `question`, `host`, `model`, `time`; no outputs). `state.json.open_question` is the latest question whose step has had no decision since. Any later `approve`, `select`, `reopen` or `reject` on that step clears it. Add `question` to `approval_line.schema.json`.

## 3. Rebuild on start

`core/handoff.md` tells every agent to run `approve.py <production> rebuild` before reading `state.json`. Confirm `rebuild` is safe to run on a production that was moved (paths are relative) and changes nothing when nothing changed: same `state.json` bytes, same `movie_log.html` bytes.

## Tests

- The four rows of the expected-results table.
- `--changed` with an edit that touches no ID.
- `ask` sets `open_question`; a following `approve` on the same step clears it; an `approve` on a different step does not.
- Rebuild after moving the replayed example to a new directory: byte-identical `state.json` and `movie_log.html`.

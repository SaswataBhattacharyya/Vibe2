# Spec · Revision 6 build: settings library, change log, traces, feedback, learning, Studio editing, video-first steps

Source: plan revision 6 (`VIBE2_PLAN.rev6.md`, approved by the owner on 15 Dec 2026, with R6-2 settled: a shared `vibe2/library/` and a pinned copy in every project). This spec turns it into files, functions and checks. Where this spec and the plan differ, this spec wins and says why.

Rules that still hold: Python 3.10+ standard library only; nothing imports or reads outside `vibe2/` (the relocation check must still pass); generation only after the owner's Generate approval; the Studio never generates; Blender work only by Claude Opus, Neon or Astra.

## 0. Work split and file ownership

Each package is on its own branch, cut from `claude/build-step-4` after the commit that adds this spec. Owners must not edit files owned by another package; when they need a change there, they write it in their report.

| Package | Who | Branch | Owns |
| --- | --- | --- | --- |
| **A · Directing text** | Claude | `claude/build-step-4` | `library/**` content (presets, rules, changelogs), `core/ownership.json`, `core/feedback.md`, `core/specs/rev6.md`, `stages/**/SKILL.md` and templates, `stages/learning/` |
| **B · Core code** | Sol (Codex) | `codex/rev6-core` | `scripts/_library.py`, `scripts/settings.py`, `scripts/_changes.py`, `scripts/changes.py`, `scripts/trace.py`, `scripts/feedback.py`, `scripts/learn.py`, `scripts/migrate_rev6.py`, `scripts/_profiles.py` (retire), `scripts/profile.py`, `scripts/new_production.py`, `core/schemas/{preset,project,change_line,trace,signal_line,proposal,stale}.schema.json`, their tests |
| **C · Video-first steps 07–12** | Claude | `claude/build-step-4` | `scripts/_production.py` step map, `scripts/{approve,clips,takes,edit,route,timing}.py`, new `scripts/cue_sheet.py`, `scripts/audio_post.py`, `core/conventions.md`, their tests |
| **D · Studio editing** | Neon (Antigravity) | `antigravity/rev6-studio`, cut from `codex/rev6-core` once B is pushed | `scripts/studio.py`, `scripts/build_studio.py`, `scripts/studio_template.html`, `tests/test_studio_*.py` |
| **E · Cross-check** | Astra (Codex) | review only, no branch | Reads A–D against this spec and the plan; reports findings by file and line |

Order: A and the spec first (this commit). B and C in parallel. D after B is pushed (it calls B's functions). E after D. Claude merges B, C and D into `claude/build-step-4` and runs the whole suite.

## 1. Library layout

```text
vibe2/library/
  README.md
  types/<id>/<version>/preset.json, rules.md, changelog.md
  genres/<id>/<version>/…
  styles/<id>/<version>/…
  looks/<id>/<version>/…
  models/<model>/<version>/rules.md, changelog.md, preset.json   model ∈ image, first-frame, blender, h3, bgm
  log.jsonl                one line per library change (fork, new version, learned version)
```

- IDs: lowercase words joined by `-` (`normal`, `suspense`, `riki-classic`). Every kind ships `normal`.
- **`normal` is read-only.** Only a Vibe2 release changes it, as a new version folder. `learn.py` and `settings.py fork` refuse to write into any `normal` folder.
- A version folder is never edited after it is written. A change is a new version folder.
- `profiles/` is retired. Its 0.1.0 and 0.2.0 files are kept only as the snapshots inside existing productions (§3.4). Sol deletes `profiles/` in package B after the migration test passes; git history keeps it.

### 1.1 `preset.json`

```json
{
  "kind": "genre",
  "id": "suspense",
  "version": "1.0.0",
  "name": "Suspense",
  "intent": "The audience knows about the danger before the character does, and waits.",
  "parent": null,
  "fields": { "...": "only the fields this preset sets or changes" },
  "evidence": [{"claim": "...", "label": "Verified", "source": "..."}],
  "created": "2026-12-15",
  "created_by": {"host": "claude-code", "model": "Claude Opus 5.5 (medium)"},
  "learned_from": []
}
```

- `parent` is `null` or `{"id": "...", "version": "..."}` of the same kind. A custom preset stores only the fields it changes; `fields` is merged onto the resolved parent with the profile merge rules (objects merge key by key; `cut_motivation_rules`, `anti_patterns`, `review_questions`, `examples` accumulate; everything else replaces). To delete an inherited list item, a child uses `"<list>__remove": ["exact text"]`.
- A preset may set only the fields its kind owns or may modulate in `core/ownership.json` (§2). `_library.validate_preset` refuses other fields.
- `rules.md` explains the same rules in prose with examples. JSON wins when they disagree.
- `changelog.md`: newest first, one `## <version> · <date> · <who>` heading per version with the rule diff.
- Model presets: `fields` holds `{"rules": [{"id": "B3", "text": "...", "shown": false}]}`; `rules.md` is what the agent reads.

### 1.2 Versions

`major.minor.patch`. Wording fix → patch; new or changed rule → minor; a rule that reverses an old one → major. `_library.bump(old, kind)` with `kind ∈ patch|minor|major`.

## 2. Ownership table (`core/ownership.json`, written by Claude)

Encodes the plan's "What each setting is allowed to shape". Shape:

```json
{
  "version": "1.0.0",
  "load_order": ["type", "style", "genre", "look", "overrides", "owner_edits"],
  "decisions": [
    {"id": "info_release", "label": "What the audience knows, when",
     "fields": ["audience_knowledge"], "primary": "genre", "modulate": ["style"],
     "feeds_steps": ["02", "03"]}
  ]
}
```

- `fields` are top-level preset field names (a dotted path is allowed for a sub-field, e.g. `camera.framing_rule`).
- `primary` may set the field; kinds in `modulate` may set it only to a value inside the primary's range (numbers) or add to it (accumulating lists).
- `feeds_steps` is the first step whose output depends on the decision; every later step that reads that output is downstream of it.
- `_library.validate_preset` uses it to refuse foreign fields; `settings.py change` uses it to find stale steps (§5).

## 3. Projects: `project.json`, pinning, scene genre mix

### 3.1 `project.json` (production root)

```json
{
  "name": "Lion and Mouse, suspense",
  "slug": "lm-suspense",
  "created": "2026-12-14",
  "preset_format": "library-1",
  "pinned": {
    "type":  {"id": "normal", "version": "1.0.0"},
    "genre": {"id": "suspense", "version": "1.0.0"},
    "style": {"id": "normal", "version": "1.0.0"},
    "look":  {"id": "normal", "version": "1.0.0"}
  },
  "genres_available": [{"id": "suspense", "version": "1.0.0"}, {"id": "comedy", "version": "1.0.0"}],
  "default_genre_mix": {"suspense": 100},
  "scenes": {"SC01": {"genre_mix": {"suspense": 60, "comedy": 40}, "lead_tie_break": null}},
  "models": {"h3": "1.0.0", "image": "1.0.0", "first-frame": "1.0.0", "blender": "1.0.0", "bgm": "1.0.0"}
}
```

- `pinned.genre` is the project default genre (shown on the chip). Every genre named in a mix must be in `genres_available`, which lists the pinned genre versions.
- A mix has integer percentages summing to 100. A scene without an entry uses `default_genre_mix`.
- `01_direction/direction.json` keeps `format`, `overrides` and `scope_beats`; its `type/style/look` keys become read-only mirrors of `project.json` written by `settings.py` (so existing step-01 approvals stay valid). Step 01's approval includes `project.json`.

### 3.2 Pinned snapshots

`settings/pinned/<kind>/<id>@<version>/` holds a copy of each pinned version folder **and of every ancestor** (`parents/` chain), plus `settings/pinned/models/<model>@<version>/`. The resolver reads only these copies, never the library, so a moved project reproduces exactly. `settings.py pin` copies; it refuses to overwrite an existing snapshot whose hash differs.

### 3.3 Resolver (`_library.resolve(root, scene=None)`)

1. Load the pinned type, style, look (and, for each genre in the scene's mix, that genre), each flattened through its parents.
2. Merge in load order **type → style → genre → look → project overrides**. A later layer may only change what `ownership.json` allows it to.
3. **Genre mix** (scene given, or the default mix):
   - **Lead** = highest percentage; a tie uses `lead_tie_break`, else `resolve` raises `Refusal('genre tie in SCxx: ask the owner')`. The lead genre's non-numeric fields apply whole.
   - **Numbers**: when the mix has more than one genre, for each numeric field that at least one of them sets (`[lo, hi]` pairs and plain numbers), blend by weight: `lo = Σ wᵢ·loᵢ`, `hi = Σ wᵢ·hiᵢ`, rounded to whole frames. A genre missing the field contributes the style's value. The style's `limits` object gives the allowed range per numeric field (`"shot_length_frames.typical": [24, 192]`). If the blend falls outside it, it is **not clamped**: the result lists it in `conflicts` for the owner. A field with no limit is not checked.
   - **Beats**: `beat_targets(mix, n_beats)` by largest remainder; genres under 15 % get 0 beats and their share goes to the others.
   - A genre under 15 % still nudges numbers.
4. Return `(resolved, sources, info)` where `sources[field] = "genre.suspense@1.0.0"` (or a list for accumulating fields) and `info = {"lead": ..., "mix": ..., "beat_targets": ..., "conflicts": [...]}`.

`profile.py resolve <production> [--scene SC01]` prints it. `preset_format: "profiles-0"` (§3.4) keeps the old three-layer resolver unchanged.

### 3.4 Migrating existing productions (`migrate_rev6.py <production>`)

For `lm-suspense`, `lm-comedy` and the examples:

- Write `project.json` with `preset_format: "profiles-0"`, `pinned` copied from `direction.json` (type, style, look as they are) and no genre.
- Copy the exact old profile files they pinned into `settings/pinned/legacy/` so the old resolver reads them from the project, not from `profiles/`.
- Create empty `log/changes.jsonl`, `feedback/signals.jsonl`, `feedback/proposals/`, `settings/overrides.json` (`{"rules": []}`), `settings/stale.json` (`{"items": []}`).
- Change nothing in `rev/`, `log/approvals.jsonl` or `state.json`. Re-running is a no-op.
- Upgrading a legacy project to `library-1` is a normal setting change (§5), offered by the Studio, never automatic.

`new_production.py` writes `project.json` (`library-1`, Normal presets unless `--type/--genre/--style/--look` are given), pins, and creates the folders above.

## 4. Change log and hash-checked writes

### 4.1 `log/changes.jsonl`

```json
{"seq": 41, "time": "2026-12-15T09:12:03Z", "who": {"host": "studio"},
 "file": "03_shotboard/shotboard.json", "path": "/shots/2/frames",
 "before": "sha256:…", "after": "sha256:…", "summary": "S03 frames 48 → 36", "reason": "owner edit in Studio"}
```

- `seq` is the line number from 1, so readers can resume. `who` is `{"host": "studio"}` or `{"host": "<agent host>", "model": "<model>"}`.
- `path` is a JSON Pointer for JSON files; for text files it is `"#L12-L14"` (line range in the *after* file) or `""` for a whole-file write.
- `summary` is generated: for a single JSON value `"<id-ish context> <old> → <new>"`; otherwise `"edited lines 12–14"`.

### 4.2 Writing (`_changes.py`)

```python
write_file(root, rel, content: bytes|str, *, base_hash: str|None, who: dict, reason: str, path: str = "") -> dict   # returns the change line
set_json(root, rel, pointer: str, value, *, base_hash, who, reason) -> dict
current_hash(root, rel) -> str|None     # "sha256:<hex>" or None if missing
class Conflict(Refusal): current_hash, base_hash
```

- `base_hash` must equal the file's current hash (`None` for a new file) or `Conflict` is raised and nothing is written.
- Writes are atomic (temp file, fsync, rename) and the log append happens under an exclusive `fcntl` lock on `log/changes.lock`, after the file write.
- Refuses any path under `rev/`, `log/`, `state.json`, `settings/pinned/`, or outside the production.
- Writing an approved step's working file is allowed: the step becomes "edited since approval" (shown by the Studio), not unapproved.

### 4.3 Reading since the last turn (`changes.py`)

- `changes.py since <production> --reader <name>` prints the lines after the reader's cursor in plain words and moves the cursor (`log/cursors/<name>.json`, `{"seq": N}`). `--peek` does not move it. `--json` for machines.
- The agent's reader name is its host (`claude-code`, `codex`, `antigravity`). Every stage pack starts with this call (package A adds it to `AGENTS.md`).
- `changes.py record <production> --file <rel> --who-host --who-model --reason` lets an agent log a write it made with its own file tools (computes before from the last logged `after` or `null`).

Agents should prefer `_changes.write_file` / `set_json` (or the `changes.py write` CLI with `--base-hash`) for edits to working files; `approve.py` keeps writing `log/approvals.jsonl` only.

## 5. Changing a setting: stale items and the three-choice popup

`settings.py` CLI:

| Command | Does |
| --- | --- |
| `list` | Library presets by kind, with versions; marks the pinned ones for a production |
| `show <kind> <id>[@ver] [--resolved]` | The preset, its parent chain, each field marked inherited or changed |
| `fork <kind> <from-id>@<ver> --name "Riki Classic" [--intent ...]` | New custom preset `riki-classic@1.0.0` with `parent` set and empty `fields` |
| `impact <production> --kind <k> --to <id>@<ver>` | Dry run: the stale list for that change, as JSON |
| `impact <production> --scene SC01 --mix suspense=60,comedy=40` | Same for a scene mix change |
| `apply <production> … --choice redo-from-NN\|from-now\|cancel --host --model` | Performs the owner's choice |

**Impact**: diff the old and new resolved presets (field paths whose value changed); map each changed field through `ownership.json` to decisions and their `feeds_steps`; the earliest such step is `N`. Stale items are every approved item of step `N` and later that the change touches. Two sources narrow the list:

1. **Traces** (§6): an approved prompt whose trace cites a changed `preset rule` is stale.
2. **Scene scope**: a scene mix change marks only items belonging to that scene (its shots, their panels, clips containing them, those clips' first frames and takes).

A version upgrade of the same preset also returns the rule diff (from both `changelog.md` files).

**Apply**:
- `redo-from-NN`: pin the new version, write the stale list to `settings/stale.json` with `{"step", "item", "reason", "change_seq", "choice": "redo"}`, and run `approve.py reopen --step NN` (which already exists) so step N is the open step. Approved files are not touched.
- `from-now`: pin the new version, record `{"applies_from_step": "<next open step>"}` in `project.json` under `pinned.<kind>.since`, and write the stale list with `"choice": "keep"` (badges stay visible but muted).
- `cancel`: nothing changes.
- Every apply is logged in `log/changes.jsonl` with `reason: "setting change: <choice>"`. The owner's choice is the approval: `apply` requires `--owner-note` (the owner's words, or "Studio popup").
- Stale entries clear when the item is re-approved (approve.py removes matching entries) or when the owner dismisses one (`settings.py stale dismiss`).
- A scene mix change that keeps the same lead is applied straight away (no popup) with `choice: "redo"` for that scene's items; a change of lead uses the popup.

## 6. Prompt traces (`trace.py`)

The agent writes a **source** file with markers; `trace.py build` produces the clean prompt that goes to the model and its trace. This is the compiler the plan asks for, kept deterministic so the trace never depends on the agent's memory.

**Source syntax** (`<name>.src.md`, next to where the prompt belongs):

```text
The target video is photoreal natural-history footage. ⟦look.realistic@1.0.0#h3_visual_words; S03.light⟧
[00:00–00:02] Static low camera at the mouse's eye height. ⟦style.normal@1.0.0#camera.eye_height; S03.camera⟧
⟦rule h3@1.0.0#B3⟧
```

- A marker `⟦ref; ref⟧` at the end of a line attaches sources to that line and is removed from the output. ASCII fallback: `[[src: ref; ref]]`.
- A line that is only `⟦rule <model>@<ver>#<id>⟧` records a model rule applied but not shown; it produces no output line.
- Ref grammar: `<kind>.<id>@<ver>#<field-or-rule>` for presets (kind ∈ type, genre, style, look); `<model>@<ver>#<rule>` inside `rule`; shot-board fields `S03.camera`; scene `SC01.intention`; override `override#<index>`; owner edit `change#<seq>`; selected sheet `CHR_mouse`.
- Unknown refs are refused (presets checked against the pinned snapshots, shots against the latest approved shot board).

`trace.py build <production> <src> --out <prompt-file> --target <h3|image|first-frame|blender|bgm>` writes:
- the prompt file (exact text sent to the model; trailing whitespace stripped),
- `<prompt-file>.trace.json`: `{"prompt": "<rel>", "sha256": "…", "target": "h3", "model_rules": "h3@1.0.0", "lines": [{"n": 1, "text_sha256": "…", "sources": [...]}], "applied_rules": [...], "untraced": false}`,
- a copy into `prompts/history/<target>/<item>/<UTC time>-<sha8>.txt` with its trace.

`trace.py untraced <production> <prompt-file>` writes a trace with `"untraced": true` for prompts pasted by hand. `trace.py explain <prompt-file> --line N` prints the sources. `trace.py cites <production> <ref-prefix>` lists every approved prompt citing it (used by §5).

**Deviation from the plan, on purpose.** Prompts stay in their step folders (`04_bible/<id>/prompt.md`, `05_storyboard/P001.prompt.md`, `07_clips/C01/h3.prompt.txt`, …) because approvals freeze them there. `prompts/` holds the history and `prompts/index.json` (`{"items": [{"target", "item", "prompt", "trace", "src"}]}`, rebuilt by `trace.py build`), which the Prompts drawer reads. Project template overrides live in `prompts/base/<target>.md`.

## 7. Feedback and learning

### 7.1 `feedback/signals.jsonl` (`feedback.py`)

```json
{"id": "F0007", "time": "…", "who": {"host": "studio"}, "kind": "feedback",
 "item": {"type": "shot", "id": "S03", "step": "03"},
 "verdict": "needs_change", "what": ["timing"], "note": "Hold longer on the mouse after the paw lands",
 "teach": {"on": true, "target": {"kind": "genre", "id": "suspense"}},
 "trace": ["genre.suspense@1.0.0#holds.reaction_frames"], "pinned": {"genre": "suspense@1.0.0", "...": "..."}}
```

- `kind`: `feedback` (the box), `edit` (written automatically from a change line on a traced field: `change_seq` instead of verdict), `retake` (from a discarded take's `reason.md`), `teach` (a later toggle: `{"kind": "teach", "signal": "F0007", "teach": {...}}`; latest wins), `approve_note` (the optional line in the Approve dialog).
- `item.type` ∈ `scene, shot, panel, sheet, clip, first_frame, take, step, prompt`. `what` values from `core/feedback.md`. `verdict` ∈ `good, needs_change, wrong`.
- `teach.target.kind` ∈ `type, genre, style, look, model`; for `model`, `id` ∈ `h3, image, first-frame, blender, bgm`. **Teach is only ever set by the owner** (Studio switch or the owner's words in chat, quoted in `who.owner_note`). The agent may suggest it.
- CLI: `feedback.py add`, `feedback.py teach <id> --target genre:suspense|off`, `feedback.py list [--teach] [--item S03]`, `feedback.py import-retakes` (scans `discarded/*/reason.md`, idempotent).

### 7.2 Proposals (`learn.py`)

- `learn.py pending <production>`: Teach-on signals not yet in a proposal, grouped by target (the Learning badge count).
- `learn.py draft <production> --target genre:suspense --signals F0007,F0011 --bump minor` creates `feedback/proposals/PRP-001/proposal.json` and `diff.md` from a change list the agent supplies (`--changes changes.json`: `[{"op": "add|replace|remove", "path": "/fields/cut_motivation_rules/-", "value": …}]`). It refuses if any signal is not Teach-on, if the target is `normal` (message: fork first with a name), or if a path is not owned by the target kind.
- `proposal.json`: `{id, status: draft|fixture_ready|approved|rejected|project_only, target{kind,id,from_version,to_version}, changes, evidence[signal ids], project_only_hint: bool, fixture{old, new, notes}, created, who}`.
- `learn.py fixture <proposal> --old <dir> --new <dir>`: records the fixture re-run outputs (the agent runs the stage twice, §A stage `learning`). Status → `fixture_ready`.
- `learn.py decide <proposal> approve|reject|project-only --owner-note … --host --model`: approve writes `library/<kind>s/<id>/<new version>/` (copy of the old folder with the changes applied, `learned_from` listing the evidence, changelog entry), appends `library/log.jsonl`; project-only appends the rule to `settings/overrides.json`; reject keeps the signals as project feedback. Approve requires `fixture_ready`.
- A new library version never changes a project's pin; the Studio shows an "update available" dot on the chip, and upgrading is §5.

## 8. Studio editing (package D)

The Studio stays a static page plus `studio.py` on 127.0.0.1. It reads and writes the project folder only through B's modules. It never calls a generator.

### 8.1 Server API (all JSON; POST requires `Content-Type: application/json`, the Host and Origin checks already in `studio.py`)

| Method · path | Body / query | Calls |
| --- | --- | --- |
| `GET /api/projects` | — | Recent list from `~/.config/vibe2/recent.json` (paths only) plus the open one |
| `POST /api/projects/open` | `{path}` | Switch the served production (must contain `project.json` or `state.json`) |
| `POST /api/projects/new` | `{parent_dir, slug, name, presets?}` | `new_production.py` logic |
| `POST /api/projects/duplicate` | `{to_slug}` | Copy the folder (no media hardlinks), new `project.json.name` |
| `GET /api/state` | — | Everything `build_studio.collect` returns + `project`, `stale`, `changes_tail`, `pending_learning` |
| `GET /api/events` | — | Server-sent events: `{"type": "changed", "files": [...]}` when anything in the production changes (poll mtimes every 1 s; no extra dependency) |
| `GET /api/file?path=` | — | `{content, hash}` for a working file inside the production |
| `POST /api/file` | `{path, content, base_hash, reason}` | `_changes.write_file`; 409 with `{current_hash}` on conflict |
| `POST /api/json` | `{path, pointer, value, base_hash, reason}` | `_changes.set_json` |
| `GET /api/library` | — | `settings.py list` + each preset resolved with inherited/changed markers |
| `POST /api/library/fork` | `{kind, from, name, intent}` | `settings.py fork` |
| `POST /api/settings/impact` | `{kind, to}` or `{scene, mix}` | `settings.py impact` |
| `POST /api/settings/apply` | same + `{choice}` | `settings.py apply` with `--owner-note "Studio popup"` |
| `POST /api/stale/dismiss` | `{step, item}` | |
| `GET /api/prompts` | — | `prompts/index.json` + each trace |
| `POST /api/feedback` | signal body without id/time | `feedback.py add` |
| `POST /api/feedback/teach` | `{signal, target or null}` | `feedback.py teach` |
| `GET /api/learning` | — | `learn.py pending` + proposals |
| `POST /api/learning/decide` | `{proposal, decision}` | `learn.py decide` (`--owner-note "Studio"`) |
| `POST /api/approve` | `{step, item?, files, owner_note, feedback_line?}` | `approve.py approve` with `--host studio`; the optional "what should the director do differently next time?" line becomes an `approve_note` signal |
| `POST /api/route` | unchanged | |

Every write returns the new hash; the page keeps it as the next `base_hash`. On 409 the page shows "Changed by <who> just now: reload this card" and reloads that card only.

### 8.2 Page

- **Top bar**: project picker (New, Open, Duplicate, Recent) and four chips `Type · Normal 1.0.0`, `Genre · Suspense 1.0.0`, `Style · Normal 1.0.0`, `Look · Normal (photoreal) 1.0.0`. A dot on a chip when the library has a newer version. Clicking opens the Library drawer at that preset.
- **Pipeline tiles** relabelled to the rev6 steps: 01 Brief, 02 Screenplay, 03 Shot board, 04 Cast and world, 05 Storyboard, 06 Fill slots, 07 Clips and route, 08 Blender, 09 First frames, 10 H3 takes, 11 Stitch and lock, 12 Audio post. A tile shows approved / edited since approval / stale / open / skipped.
- **Scene cards** (Story and Shots tabs): genre sliders that always sum to 100 (moving one rescales the others proportionally), the lead shown as a badge, target versus actual beats per genre (actual = the beats' tagged genre from the shot board's `genre` field per beat, when present), and any blend conflicts.
- **Every card** (scene, shot, panel, sheet, clip, first frame, take) gets two tabs beside its content: **Prompt** (the prompt text, hover a line to see its sources from the trace; "untraced" badge; history list) and **Feedback** (verdict buttons, `what` chips, note, Teach switch with target picker defaulting to the trace's preset for the selected line). Editable fields (shot frames, camera, lines in the screenplay, prompt text) save through `/api/json` or `/api/file`.
- **Drawers**: Prompts, Library (fields with inherited/changed markers, version history, changelog, Fork), Learning (badge count, Teach-on signals by target, proposals with diff and fixture side by side, Approve / Edit-in-chat / Reject / Project only), Log (changes, approvals, jobs; footer link).
- **Setting change popup**: after `impact`, shows the stale list grouped by step and, for upgrades, the rule diff; buttons **Redo from step N**, **Use only from now on**, **Cancel**.
- **Stale badges** on tiles and cards from `settings/stale.json`.
- **Live reload** from `/api/events`; an open, edited card is never overwritten by a reload (it shows the conflict banner instead).
- `file://` opening still works read-only, with all editing hidden.

## 9. Video-first steps 07–12 (package C)

| Step | Name | Writes to |
| --- | --- | --- |
| 07 | Clips and route | `07_clips/timing.json`, `clip_plan.json`, `sound_plan.md`, `route.json`; direct clips `07_clips/<C>/refs_direct.json` |
| 08 | Blender guide (Blender-route clips) | `08_blender/` (`blender_brief.md`, `master.blend`, `animatic.mp4`, `cut_list.json`, `clips/<C>_guide.mp4`, `<C>_first_frame_blender.png`) |
| 09 | First frames | `09_first_frames/<C>/source.png`, `first_frame.src.md`, `first_frame.prompt.md` + trace, `first_frame.png` |
| 10 | H3 takes | `10_takes/<C>/refs.json` (Blender clips), `h3.src.md`, `h3.prompt.txt` + trace, `review/`, `approved/`, `discarded/` |
| 11 | Stitch and lock | `11_edit/edit.json`, `locked_cut.mp4`, `cue_sheet.json` |
| 12 | Audio post | `12_audio/{dialogue,sfx,ambience,music}/`, `audio_post.json`, `mix.wav`, `final.mp4` |

- Route moves from the production root to `07_clips/route.json` (same shape; `route.py` still reads a root `route.json` until migration). The Studio switch writes there through `route.py`.
- Step 07 keeps the timing lock without recorded audio (`timing.py draft`: estimated line slots), writes the clip plan (`clips.py plan --write`) and the sound plan.
- `cue_sheet.py export` reads the approved takes and edit and writes every line, effect and cut at its master frame from the shot board, corrected by the take offsets; owner review confirms against the locked cut.
- `audio_post.py mix` lays `12_audio/` stems on the locked cut per `audio_post.json` (keep/replace H3 audio per clip and time range, BGM, SFX, dubs) and renders `final.mp4`.
- No production has approved steps 07–12 yet, so no migration of approvals is needed; `migrate_rev6.py` moves `route.json` to `07_clips/route.json`, `09_clips/<C>/refs_direct.json` to `07_clips/<C>/`, and leaves other old `09_clips/` media where they are (the Studio still lists them). Built in package C: done on `claude/build-step-4`.

## 10. Acceptance (whole build)

1. The full test suite and `check_relocation.py` pass.
2. On a copy of `lm-suspense` migrated to `library-1`: changing the style chip from Normal to a forked "Riki Classic" with a different `shot_length_frames.typical` lists step 03 and later as stale and nothing earlier; choosing **Use only from now on** pins it without reopening anything.
3. A scene mix SC01 suspense 60 / comedy 40 resolves with lead suspense, the blended shot length range, beat targets 3/2 for 5 beats; a 50/50 mix asks for a tie break.
4. An edit in the Studio to S03's frames appears in `changes.py since --reader claude-code` on the agent's next turn, in plain words; a second writer with the old hash gets a conflict.
5. One Teach-on feedback signal on S03 becomes a proposal against a named genre preset; `learn.py` refuses `normal`; after the fixture re-run and the owner's approval, `library/genres/<id>/1.1.0/` exists with the changelog entry and the project still pins 1.0.0 with an "update available" dot.
6. The H3 prompt of one clip built through `trace.py build` shows, in the Prompts drawer, the sources of each line.
7. `movie_log.html` and `studio.html` still open from `file://` read-only.

# Spec · Schemas (smallest set for S03)

Write JSON Schema (draft 2020-12) files in `core/schemas/`. Derive them from the example files in `examples/lion-and-mouse/`: if a field is not in the example and not listed here, leave it out. Later build steps add fields when a stage actually needs them.

Validation is done by a small standard-library validator in `scripts/` covering the keywords these schemas use (`type`, `required`, `properties`, `items`, `enum`, `pattern`, `minimum`, `additionalProperties`, `$ref` within the file). Do not add a dependency for it.

General rules for all schemas:

- `example: true` is allowed on every top-level object and means "never treat as approved production data".
- Frame numbers are integers ≥ 0 at 24 fps. Master `*_end` values are **inclusive**.
- Paths are strings relative to the production folder: no leading `/`, no `..` segment, no backslash.
- IDs follow the patterns in `core/conventions.md` §2.
- `additionalProperties: true` for now, except on log lines and `refs.json`, where it is `false` so typos are caught.

## `direction.schema.json` · `01_direction/direction.json`

| Field | Type | Notes |
| --- | --- | --- |
| `production` | string | slug |
| `type`, `style`, `look` | object `{id, version}` | `version` is semver |
| `format` | object `{aspect_ratio, fps, target_seconds}` | `fps` is 24 for now |
| `overrides[]` | object `{id, rule, reason, applies_to[]}` | `id` pattern `^OV\d{2}$`; `applies_to` holds shot or scene IDs |

## `shotboard.schema.json` · `03_shotboard/shotboard.json`

Top level: `fps`, `profile_versions {type, style, look}`, `screenplay_revision` (path), `scenes[]`, `order[]` (shot IDs), `shots[]`, `clip_plan[]`.

`scenes[]`: `id`, `intention {point_of_view, audience_knows_before, change, revealed_by[]}`, all required.

`shots[]`: required on every shot: `id`, `scene`, `purpose`, `reveal`, `intended_frames`. When `outline_only` is not true, also require: `why_it_ends`, `framing {size, angle, lens_mm, sensor_mm}`, `camera {move}`, `blocking[] {frame, actor, action}`, `light`, `dialogue[]`, `cues[]`, `panels[]`, `sheets[]`, `review_question`. `camera.growth_pct` is required when `camera.move` is `push-in` or `pull-out`. Optional: `title`, `composition`, `transition_in`, `speed_effect`, `continuity[]`.

`clip_plan[]`: `clip`, `shots[]`, `note`.

Cross-checks (in the validator, not the schema): every ID in `order` exists in `shots` and vice versa; every `blocking.frame` < `intended_frames`; every shot appears in exactly one `clip_plan` entry.

## `timing.schema.json` · `07_audio/timing.json`

Top level: `fps`, `shotboard_revision`, `total_frames`, `shots[]`, `lines[]`, `cues[]`.

- `shots[]`: `id`, `master_start`, `master_end`, `frames`. Check `frames == master_end - master_start + 1`, shots contiguous, and the last `master_end + 1 == total_frames`.
- `lines[]`: `id`, `speaker` (sheet ID), `speaker_tag` (`^S\d$`), `text`, `master_start`, `master_end`, `shot`, `file`; optional `delivery`, `continues_into` (shot ID) and `edit_note`. `shot` is the shot where the line starts. Check the line starts inside `shot` and ends inside `continues_into` when given (an L-cut or J-cut across the cut), otherwise inside `shot`. `continues_into` must be the next shot in order.
- `cues[]`: `id`, `kind` (`sfx` | `ambience` | `music`), `description`, `sync` (`hard` | `soft`), `file`; either `master_frame` or `master_start` + `master_end`. A `hard` cue requires `master_frame` and `shot`.

## `cut_list.schema.json` · `08_blender/cut_list.json`

`fps`, `timing_revision`, `blend`, `shots[] {id, master_start, master_end, camera, tail_render_frames?}`, `moved_cuts[] {shot, from_start, from_end, to_start, to_end, reason}`.

## `refs.schema.json` · `09_clips/<CLIP_ID>/refs.json`

All fields in the example are required. Checks:

- `editorial_frames` = sum of `shots[].frames`.
- `request_frames` = smallest `n ≥ max(120, editorial_frames)` with `n % 17 == 5`. (120 is the local 5-second minimum.)
- `reference_frames == request_frames` and `≤ 345`.
- `pad_tail_frames == request_frames - editorial_frames`, between 0 and 16 when `editorial_frames ≥ 120`.
- `cut_offsets` = the `clip_local_start` of every shot after the first.
- `references[].label` matches `^<(Video|Audio|Picture) \d>$`, labels unique, numbered from 1 per type without gaps. `retention` in `fully_preserved` | `weak_reference` | `fully_copy`.
- At most one `<Audio N>`; when it has `source: "paired track of <Video 1>"`, the `<Video 1>` entry has `include_paired_soundtrack: true`.
- `decoded_frames` is `null` until measured.

## `selected.schema.json` · `04_bible/<kind>/<SHEET_ID>/selected.json`

`sheet` (sheet ID), `file` (path), `sha256`, `selected_at` (ISO-8601), `owner_note`.

## Log lines

`approval_line.schema.json`: see `core/approvals.md`. Fields: `kind`, `step`, `item` (nullable, e.g. `C02` or `C02/T001`), `revision`, `prior_revision` (nullable), `inputs[] {path, sha256}`, `outputs[] {path, sha256}`, `owner_note`, `host`, `model`, `time`.

`job_line.schema.json` (`log/jobs.jsonl`): `item`, `provider`, `job_id`, `status` (`submitted` | `running` | `finished` | `failed` | `cancelled`), `request` (path to the exact request or prompt file), `seed` (nullable), `time`. The latest line per `job_id` is its current state.

## `state.schema.json` · `state.json`

`production`, `rebuilt_at`, `steps {"01".."12": {status, revision, items?}}` where `status` is `not_started` | `open` | `approved` | `stale`, `next_step`, `open_question` (nullable string), `empty_slots[] {step, path}`, `pending_jobs[]`, `stale[] {path, reason}`.

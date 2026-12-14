# Spec · build step 3 · profile schemas, resolver, beats and slot check

Build step 3 adds the first stage packs (01–06) and profiles. Sol's part is three small tools and some schema fields. The directing text they serve is in `profiles/` and `stages/01-brief` to `stages/06-slots`.

Do the step 2 follow-ups (`step2_followups.md`) first: step 3 relies on `new_production.py` and the host list.

## 1. Profile schemas

Write `core/schemas/profile_type.schema.json`, `profile_style.schema.json` and `profile_look.schema.json` from the files in `profiles/`. Derive them from those files; do not add fields they do not use.

- Common: `id`, `version` (semver), `layer` (`type` | `style` | `look`), `summary`.
- Type requires: `story`, `scene_intention`, `shot_length_frames`, `holds`, `coverage`, `cut_motivation_rules`, `camera`, `sound`, `speed_effects`, `anti_patterns`, `review_questions`, `examples`.
- Style requires: `parent_type`, `audience_knowledge`, `pacing`, `cut_motivation_rules`, `anti_patterns`, `review_questions`, `examples`. It may set `shot_length_frames`, `holds`, `camera`, `sound`. It must not set any look field.
- Look requires: `palette`, `lighting`, `texture`, `character_design`, `scale_rules`, `image_prompt {prefix, suffix, negative}`, `h3_visual_words`, `anti_patterns`, `review_questions`. It must not set any directing field.
- `examples[]`: `situation`, `decision`, `why`, `exception`, all strings.
- Frame ranges are `[min, max]` integer pairs with `min ≤ max`; `growth_pct` is a number or a pair.

Add a test that every profile file validates, and that a style's `parent_type` exists.

## 2. `scripts/profile.py`

```text
python3 scripts/profile.py resolve <production> [--shot SHOT_ID] [--json]
python3 scripts/profile.py list
```

- `resolve` reads the latest approved `01_direction/rev/<NNN>/direction.json`, loads the named type, style and look at the named versions (refuse if a file's version differs), and merges them by the rules in `profiles/README.md`. With `--shot`, it also applies overrides whose `applies_to` names that shot or its scene.
- Output records the source of each top-level key (`"_sources": {"shot_length_frames": "movie/suspense@0.1.0", …}`) so a reviewer can see which layer set what.
- `list` prints every available type, style and look with id, version and summary, for Step 1's "what to offer" question.
- Read-only.

Tests: suspense over movie replaces `shot_length_frames.typical` and adds its `cut_motivation_rules` to the type's; the look adds `image_prompt` and leaves directing keys alone; a version mismatch is refused.

## 3. Beats in the shot board and timing

- `shotboard.schema.json`: each shot gets optional `beats` (list of `^B\d{2}$`); top level gets optional `beat_map` (object: beat ID → list of shot IDs).
- Cross-check, when `beat_map` is present: every beat in the approved brief (parse the `| B01 |` rows of `00_brief/rev/<NNN>/brief.md`) appears in `beat_map` with at least one shot; every shot's `beats` agree with `beat_map`; a shot with two or more beats has a non-empty `beat_exception` string.
- The step 1 example has no beats, so both fields stay optional. Boards written with the step 3 pack always have them.

## 4. `scripts/check_slots.py`

```text
python3 scripts/check_slots.py <production> [--json]
```

Read-only. Lists, grouped by step:

- **empty**: sheet with no candidates and no selection; panel `P###.png` missing;
- **unselected**: sheet with candidates but no `selected.json`;
- **changed**: `selected.json` whose file hash no longer matches the file;
- **orphan**: an image in a slot folder that no prompt names.

Exit 0 when nothing is empty, unselected or changed; 3 otherwise (a normal "not finished" answer, not an error). Reuse the slot logic in `approve.py` so `state.json.empty_slots` and this report never disagree.

## Done when

All existing tests pass; the new schema, resolver, beat and slot tests pass; `check_relocation.py` reports 0 hits.

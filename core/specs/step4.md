# Spec · build step 4 · timing revisions (`scripts/timing.py`)

> **Amended 2026-12-15.** The owner decided H3 makes dialogue and effects, so stems are optional. A line or cue with no stem is drafted with `source: "h3"` (lines get an estimated slot, `estimated: true`) or `source: "edit"` (music) and no `file`; `check` and approval accept them, and `mix` skips them. Stage 07 is now the timing lock and sound plan.

Build step 4 adds stages 07 (sound) and 08 (Blender). Sol's part is one tool that turns chosen audio into a timing revision, checks it, mixes the radio play, and checks Blender's cut list against it. The directing text it serves is `stages/07-sound/SKILL.md` and `stages/08-blender/SKILL.md`.

Use `ffprobe` and `ffmpeg` from `config/local.json` (`tools.ffmpeg`). No other dependency.

## Inputs

- Latest approved `03_shotboard/rev/<NNN>/shotboard.json`: shots, `order`, `intended_frames`, `blocking`, `dialogue`, `cues`, `sound_cues` legend.
- Latest approved `02_screenplay/rev/<NNN>/screenplay.md`: line IDs, speakers, text and delivery (parse the `· \`L###\`` lines).
- Chosen stems in the working folder: `07_audio/dialogue/L###.wav`, `sfx/Q###.wav`, `ambience/Q###.wav`, `music/Q###.wav`. A stem's ID is its filename.
- Optional `07_audio/placement.json`, written by the agent: per line `{"shot": "S08", "local_frame": 24, "continues_into": "S09"}`, per hard cue `{"shot", "local_frame"}`, per soft cue `{"start": [shot, frame], "end": [shot, frame], "duck_under_dialogue": true}`, and per shot `{"frames": n, "reason": "..."}` for any length change. Without it, positions come from the shot board: a line starts at the first blocking row that names it (`L###` in the action text) or at local frame 0; hard cues at their legend frame; soft cues per legend.

## `python3 scripts/timing.py draft <production> [--json]`

Writes `07_audio/timing.json` (valid against `timing.schema.json`): contiguous master ranges per shot in board order, each line and cue with master frames from the measured duration (frames = ceil(seconds × fps)), file paths, and `continues_into` where placed. Records `shotboard_revision` and the shot board frames beside the timed frames for every shot.

Reports, without failing: a line that runs past its shot's end and has no `continues_into`; `continues_into` naming anything but the next shot; a hard cue off its legend frame; a stem with no ID on the board; a board line or hard cue with no stem; a shot whose length differs from the board (**moved cut**, with the reason from `placement.json` or "no reason given"). Exit 0 if nothing is reported, 3 otherwise.

## `python3 scripts/timing.py check <production> [--against 08] [--json]`

Read-only. Validates the working `timing.json` (or, with `--against 08`, the working `08_blender/cut_list.json` against the latest approved timing revision): same shots in the same order, contiguous ranges, every line and hard cue inside its shot (or its `continues_into` shot), hard cues within one frame of their legend frame, shot lengths inside the resolved profile's `shot_length_frames.absolute_max`. For a cut list: every master range equals the timing revision's, except the shots listed in `moved_cuts` with old and new ranges. Exit 0 or 3.

## `python3 scripts/timing.py mix <production>`

Writes `07_audio/radio_play.wav` (48 kHz, stereo) from the working `timing.json`: each stem placed at its master start, soft cues trimmed at their master end with a 12-frame fade, music lowered by the resolved profile's `sound.music_ducking_db_under_dialogue` (use the midpoint) wherever a line plays, total length = last shot's end. Deterministic: the same inputs give byte-identical output, so its hash can be approved.

## Approvals

`approve.py` validates `timing.json` (schema plus `timing.py check`) when step 07 is approved, and `cut_list.json` against the approved timing revision when step 08 is approved. Stems listed as outputs are frozen with the rest.

## Tests

Fixture with three shots, two lines (one carried over as an L-cut), one hard cue and one soft music cue, using short generated sine and silence WAVs (no real voices):

- draft places lines and cues and reports a line that overruns its shot;
- `continues_into` to a non-adjacent shot is reported;
- a hard cue two frames off is reported; one frame off passes;
- a lengthened shot is reported as a moved cut with its reason;
- mix is byte-identical across two runs and ducks music under the line;
- a cut list with an unlisted moved range is refused; the same move listed in `moved_cuts` passes.

## Done when

All tests pass, `check_relocation.py` reports 0 hits, and `timing.py check` passes on `examples/lion-and-mouse/07_audio/timing.json`.

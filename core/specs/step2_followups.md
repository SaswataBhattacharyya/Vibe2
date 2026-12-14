# Spec · step 2 follow-ups (gaps found in the trial)

Running Part A of the step 2 trial from the files alone showed four gaps. Gap 3 (placeholder stage packs for steps 01–02) is build step 3's main work. The other three need small code changes, listed here. The rules they implement are in `core/conventions.md` §10 and §11.

## 1. `config/local.json`: optional tools and `productions_root`

Trial finding: copying `local.example.json` and setting only `productions_root` was refused, because the unused ComfyUI and H3 placeholders still contain `/absolute/path/`. Nothing read `productions_root`.

Change `scripts/_config.py` and `local.example.json`:

- `productions_root` is required, must be an absolute path, and must exist or be creatable.
- Any tool entry, or any path inside one, may be `null` or left out. `load_config()` with no tool argument checks only the required keys and `productions_root`.
- Placeholder paths are refused only when the tool that holds them is requested with `load_config(tool)`, with the message `tool <name> is not configured: edit config/local.json`.
- In `local.example.json`, add a one-line `"_comment"` saying that unused tools can be `null`.
- Update `core/specs/local_config.md` to match.

## 2. `scripts/new_production.py`

```text
python3 scripts/new_production.py <slug> [--path FOLDER] [--from-example NAME --steps 01,02]
```

- Without `--path`, creates `<productions_root>/<slug>/`. Slug pattern `^[a-z0-9]+(-[a-z0-9]+)*$`.
- Refuses if the folder exists and is not empty.
- Creates only the folder and an empty `log/`, then runs `approve.py <folder> rebuild` so `state.json` and `movie_log.html` exist from the start.
- `--from-example NAME --steps LIST` copies the working files of those steps from `examples/NAME/` (using the step-to-folder table in `core/conventions.md` §1). It then removes the example markers: a first-line `<!-- EXAMPLE DATA … -->` comment in Markdown files, and the top-level `"example": true` in JSON files. It never copies `rev/`, `log/` or `state.json`.
- Prints the created path as JSON: `{"production": "<absolute path>", "seeded_steps": ["01", "02"]}`.

Test: seed from `lion-and-mouse` with steps 01–02. The result has no example markers, `state.json` has no `example` key, step 01 is next, and the movie log has no "Example data" banner.

## 3. Host names

Trial finding: one log held `Claude Code (desktop)` and `Codex Desktop`. Free text makes the D6 comparison hard to read.

- `approve.py` accepts `--host` only from the list in `core/conventions.md` §11 (`claude-code`, `claude-desktop`, `codex`, `antigravity`, `other`). On any other value it refuses (exit 2) and prints the list.
- Update the `host` definition in `approval_line.schema.json` to that enum. Existing trial logs are disposable, so there's no migration.
- `--model` stays free text but must not be empty.
- Update the step 1 and step 2 tests that pass host names.

## Done when

All existing tests pass with the new host values, the new tests above pass, and `check_relocation.py` still reports 0 hits.

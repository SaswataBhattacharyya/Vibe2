# Spec · `scripts/check_relocation.py`

Proves that `vibe2/` (and optionally a production) works when moved somewhere the parent checkout cannot be read.

```text
python3 scripts/check_relocation.py [--production PATH] [--keep]
```

## Part 1 · Static scan (always)

Scan every text file in `vibe2/` (and the production, if given). Fail on any of:

- a Python `import` or `from … import` of a module that is not in the standard library or in `vibe2/`;
- a relative path that climbs out: `../` in code, JSON, Markdown links or HTML `src`/`href`;
- an absolute filesystem path (`/home/`, `/Users/`, `C:\`, `/mnt/`, `/tmp/`), except inside `config/local.json` (which is git-ignored) and placeholder values in `config/local.example.json`;
- a reference to the parent project's own folders or modules: `backend/`, `story_builder`, `local_data/`, `skills/vibe-director`, `skills/video-prompting`, `fixes/`, `design/vibe-editor`.

Print every hit as `file:line: reason`. Two files are exempt because they describe the rules: this spec and `NOTICES.md` (which names where copied files came from).

## Part 2 · Isolated run

1. Copy `vibe2/` (and the production) into a fresh temporary directory.
2. Run the copy under `bwrap` with only the system directories (`/usr`, `/lib*`, `/bin`, `/etc` read-only), the temporary directory (read-write), and `/proc`, `/dev` mounted. The original checkout and the user's home are **not** mounted. If `bwrap` is unavailable, fall back to `unshare --user --map-root-user --mount` with the same binds, and if that fails, report "isolation unavailable" as a failure, not a pass.
3. Inside the sandbox, from the copy:
   - `python3 -m unittest discover tests` passes (skip if no tests yet, and say so);
   - every script under `scripts/` answers `--help` with exit 0;
   - when a production is given: `approve.py <copy> rebuild` succeeds and `movie_log.html` is regenerated, and every relative link in it resolves inside the copy.
4. Delete the temporary directory unless `--keep`.

## Output

A short report: files scanned, hits, isolated-run steps with pass/fail, and the overall result. Exit 0 only when every part passes.

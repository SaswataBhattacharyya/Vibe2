# Rev 6 · fix round 4, the last one (after Astra's fourth review, 2026-12-15)

`origin/claude/build-step-4` now holds Sol's `codex/rev6-fixes-3` and Claude's fixes for O, P and R, each with a regression test in `tests/test_rev6_round3.py`.

This is the final round. Neon fixes Q. Astra then does the closing pass: it checks and fixes any remaining P0/P1 itself and pushes `codex/rev6-final`, which Claude merges into `main`. P2 items become follow-ups. No more review-only rounds.

---

## Prompt 1 · Neon (Antigravity) · Studio uses the shared trace check (finding Q)

```
Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, then create branch antigravity/rev6-fixes-4 from the latest origin/claude/build-step-4. You own scripts/build_studio.py, scripts/studio.py, studio/ and tests/test_studio*.py. Do not edit other files; report anything they need.

1. Finding Q: build_studio.py still does its own hash comparison for working prompts (around line 169) and reads raw trace sidecars for history (around line 192). Replace both with trace.inspect_trace(), passing the prompt bytes you already read. When it reports a trace invalid, show the prompt as untraced with the returned reason, and show no provenance (sources, rules) from that trace. Add a test: a trace with genre.invented@9.9.9#unknown in an otherwise intact sidecar shows untraced, with the reason, in both the working prompt view and the history view.
2. Missing frozen files: when an approved frozen file is missing (for example 03_shotboard/rev/001/shotboard.json), the state now marks that step stale, but build_studio.build() raises "missing file" (seen via _scenes_mix -> _library.count_beats). The Studio must still build: show that step as stale with the missing path and skip the data that needed the file. Add a test that deletes that frozen shot board from a completed production and builds the Studio.

Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py. Commit, push antigravity/rev6-fixes-4, and report what changed.
```

---

## Prompt 2 · Astra (Codex) · closing check and fix

```
This is the closing pass: check and fix, not review only. Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, create branch codex/rev6-final from origin/claude/build-step-4, and merge origin/antigravity/rev6-fixes-4 into it.

1. Check findings O, P, Q and R (tests/test_rev6_round3.py has test_o_*, test_p_*, test_r_*; Neon added Q tests) and try your own reproduction for each. Run the full suite, check_relocation.py, and one fresh Normal production through step 12.
2. Fix every P0/P1 problem you find yourself, in any file, with a regression test for each. Keep the standing rules: only the owner approves; no image, audio, video or GPU generation; nothing in vibe2/ imports from outside it; Blender only by Opus, Neon or Astra; do not change GPU clocks or guards.
3. Do not fix P2 items. List them as follow-ups.
4. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push codex/rev6-final, and report: what you fixed (with the tests), the P2 follow-ups, and whether the branch is ready for main.
```

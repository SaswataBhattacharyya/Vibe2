# Rev 6 · fix round 3 (after Astra's third review, 2026-12-15)

`origin/claude/build-step-4` now holds Sol's `codex/rev6-fixes-2`, Neon's `antigravity/rev6-fixes-2` and Claude's fixes for G, H, I (approve side), J, K, L, M and N, each with a regression test in `tests/test_rev6_round3.py`. 122 tests pass.

Only Sol has work this round (the trace check on its compile and read side). Send Astra's prompt when Sol reports.

---

## Prompt 1 · Sol (Codex) · one trace check everywhere (finding I)

```
Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, then create branch codex/rev6-fixes-3 from the latest origin/claude/build-step-4. You own scripts/trace.py, _library.py, settings.py, _changes.py, changes.py, feedback.py, learn.py and tests/test_rev6_*.py except test_rev6_full_replay.py and test_rev6_round3.py (Claude's). Do not edit approve.py, scripts/_trace_check.py (Claude's), library/, core/ or the Studio files; report anything they need.

Finding I: a fabricated citation (genre.invented@9.9.9#unknown) passed approval and trace.py cites. Claude added scripts/_trace_check.py: check_trace(root, prompt_name, prompt_bytes, trace) refuses a trace unless it names the prompt, its sha256 is the prompt's bytes, every line's text_sha256 matches, every preset citation is a version this production pins, every other citation passes trace.check_reference, and every applied rule passes trace.model_rule. approve.py now uses it for every approved *.trace.json.

Use that one check everywhere a trace is produced or read:
1. trace.build and the pasted-prompt register: run check_trace on the trace you are about to publish, before writing anything.
2. Every reader (explain, cites, approved_traces, the stale narrowing in settings._impact, learn's evidence, and the data the Studio reads): a trace that fails check_trace is reported as untraced with the reason, never used as evidence or narrowing.
3. check_reference must refuse a preset citation whose kind/id/version is not pinned by this production (today it can resolve versions straight from the shared library). Keep check_trace and check_reference consistent; if you need a change in _trace_check.py, describe it in your report and Claude will make it.
Add tests: a fabricated citation fails at build, at cites/explain (reported untraced), and in stale narrowing; a trace whose line hash was edited is untraced everywhere.

Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py. Commit, push codex/rev6-fixes-3, and report what changed and anything you could not do.
```

---

## Prompt 2 · Astra (Codex) · fourth check

```
Review only; do not commit. In your own scratch worktree of the vibe2 repo, merge origin/claude/build-step-4 with origin/codex/rev6-fixes-3. Re-check every finding of your third review (G–N and anything still partly fixed from earlier rounds), marking each fixed, partly fixed or open with the command or test you ran; tests/test_rev6_round3.py has one regression per item, so also try to break each fix another way. Repeat the cross-checks: fresh Normal production through step 12 by the CLIs, a direct-route production with and without generated first frames, legacy migration, two Studio tabs on two productions, interrupted settings apply then an approval attempt, a route change after step 10, preview outputs aimed at frozen or official files, moving both productions. Report new findings in the same format, with owners, and a merge recommendation for main.
```

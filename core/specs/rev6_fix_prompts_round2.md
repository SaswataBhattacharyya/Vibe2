# Rev 6 · fix round 2 (after Astra's second review, 2026-12-15)

`origin/claude/build-step-4` now holds everything: Claude's round-1 fixes (they had stayed on a local branch; now pushed), Sol's `codex/rev6-fixes`, Neon's `antigravity/rev6-fixes`, Claude's round-2 items (B, E, F) and the one-line Studio Teach call fix (C). 100 tests pass.

Sol and Neon can run at the same time: their files do not overlap. **Both start from the latest `origin/claude/build-step-4`, and nobody checks out a different branch in the owner's vibe2 checkout: use your own worktree** (round 1 lost commits because a shared checkout was switched under another agent).

---

## Prompt 1 · Neon (Antigravity) · Studio

```
Work in your own git worktree of the vibe2 repo (do not switch branches in the owner's vibe2 checkout). Fetch, then create branch antigravity/rev6-fixes-2 from the latest origin/claude/build-step-4. Read AGENTS.md and core/specs/rev6.md §8. You own scripts/studio.py, scripts/build_studio.py, scripts/studio_template.html and tests/test_studio_rev6.py. Do not edit other scripts, library/, core/ or stages/; report anything they need.

Fix, each with a test or browser check that fails before the fix:
A (critical). One Studio tab can save into another production. Repro: open one production in two tabs; type an unsaved S03 length in tab B; duplicate (or switch) the production in tab A; save in tab B: the edit lands in the duplicate because the server keeps one shared "current production" and both copies have the same hashes. Fix: every write, read and SSE connection carries the production identity it was opened for (for example a production id from project.json plus its path, sent with each request); the server refuses a request whose production is not the one it names; a tab whose production changed keeps its drafts and shows which production it belongs to until the owner resolves it. Never resolve a write against "the current production".
C. Already fixed by Claude on the base branch (feedback add/teach receive trusted_studio=True after request validation). Keep it that way: the payload must never be able to set trusted_studio; add a test that a payload field named trusted_studio has no effect.
D. Read once, hash once, per collect(). A panel prompt is read during panel collection and again during prompt collection, so the shown text and the hash can come from different reads. Cache each editable file's (content, sha256) once per collect() call and reuse it in every card and drawer.
P2. _project_summary() follows a symlinked project.json. Resolve every discovered project file through _production.safe (refuse links), as everywhere else.

Verify in a real browser on temporary copies (two tabs, two productions, duplicate while a draft is pending). Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py. Commit, push antigravity/rev6-fixes-2, and report what changed per item, screenshots, and anything you could not do.
```

---

## Prompt 2 · Sol (Codex) · core

```
Work in your own git worktree of the vibe2 repo (do not switch branches in the owner's vibe2 checkout). Fetch, then create branch codex/rev6-fixes-2 from the latest origin/claude/build-step-4. You own scripts/_library.py, settings.py, _changes.py, changes.py, trace.py, feedback.py, learn.py, migrate_rev6.py and tests/test_rev6_*.py except test_rev6_full_replay.py. Do not edit approve.py, library/, core/ownership.json, stages/ or the Studio files; report anything they need.

Fix, each with a test that fails before the fix:
1. Minority-genre lessons fail. A valid suspense pacing lesson (project-only override targeted at genre suspense) fails with "patch field does not exist" when suspense is the minority genre of a scene mix. Apply a targeted patch to that genre's own fields before the mix is resolved (blending then uses the patched value), never to the already-blended result.
2. Stale lists are over-broad. In settings._impact the generic "mix changed" effect overrides trace-based narrowing: a scene-mix change still marks unrelated items through step 12. Where frozen traces exist for a step, they decide exactly which items are stale; the generic rule applies only to steps with no traces, and only to the scenes whose mix changed.
3. The CLI can claim the Studio identity. changes.py (write and every other agent-facing command), feedback.py and settings.py must refuse host "studio" from the command line; only the Studio server's internal call may use it.
4. Override numeric limits. _library: validate the final value of every override (global or scoped) against the limits of the primary owner actually pinned in this production (its style preset), not Normal's.
E (with Claude, already half done). approve.decision now refuses every decision while settings/transaction.json exists, except the settings transaction's own reopens (decision(..., settings_transaction=True), called from finish_transaction). Give those reopens a verifiable identity: write the transaction id into the transaction file and into each reopen's owner_note or a field Claude can add to the approval line schema (tell Claude which), and make finish_transaction recognise its own reopen by that id, never by prior_revision alone. Add a test that an interrupted apply followed by an approval attempt is refused, then recover finishes cleanly.

Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py. Commit, push codex/rev6-fixes-2, and report what changed per item and anything you could not do.
```

---

## Prompt 3 · Astra (Codex) · third check

```
Review only; do not commit. In your own scratch worktree of the vibe2 repo, merge origin/claude/build-step-4 with origin/codex/rev6-fixes-2 and origin/antigravity/rev6-fixes-2. Re-check your second review's items (the 16 original findings, A–F and the P2 table), marking each fixed, partly fixed or open with the command or test you ran. Repeat the cross-checks: a fresh Normal production through step 12 by the CLIs (state must end with all 12 steps approved or skipped, next_step null, no empty slots), a direct-route production (step 08 skipped), legacy migration, two Studio tabs on two productions, interrupted settings apply followed by an approval attempt, and moving both productions. Report new findings in the same format, with owners, and a merge recommendation.
```

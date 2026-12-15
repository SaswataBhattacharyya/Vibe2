# Rev 6 · fix round 1 (after Astra's review, 2026-12-15)

Claude has fixed findings 1 (approvals for library-1 productions: project.json, traces, take requests, preset_format dispatch), 9 (approved-only locked cut and final film), 11 (Normal style hold defaults), 13's schema part (`beat_genres` on the shot board), 14 (cue sheet confirmed/measured events), 15 (Blender wording) and 16 (Studio approval host), with a new end-to-end test `tests/test_rev6_full_replay.py`. All on `claude/build-step-4` (commit 23c5668 or later).

Sol and Neon can run at the same time: their files do not overlap. Send Astra's prompt when both report.

---

## Prompt 1 · Sol (Codex) · core fixes

```
Work in the vibe2 folder of the Vibe Director checkout (its own git repo). Fetch, then create branch codex/rev6-fixes from the latest origin/claude/build-step-4. Read AGENTS.md, core/specs/rev6.md (§3–§7). The numbered items below are Astra's review findings 4, 5, 6, 7, 8 and 12, written out in full. You own scripts/_library.py, settings.py, _changes.py, changes.py, trace.py, feedback.py, learn.py, migrate_rev6.py and their tests (tests/test_rev6_*.py except test_rev6_full_replay.py, which is Claude's). Do not edit library/, core/ownership.json, stages/, approve.py, edit.py, audio_post.py, cue_sheet.py or the Studio files; report anything they need.

Fix, each with a focused test that fails before the fix:
4. Teach is owner-only. feedback.py must not trust a caller's --host. Only the Studio server's internal call (a function argument, never a CLI flag) may record Teach without quoted words; every CLI path that sets Teach (including feedback.py add --teach) requires --owner-words "<the owner's exact words>" and records them. An agent can never pass host "studio" from the CLI.
5. Prompt provenance. trace.py: when a prompt's bytes no longer match its trace sha256, report it untraced (explain/cites/approved_traces and the data the Studio reads); a rebuilt prompt gets a fresh trace. Add a function that, given the old and new text of a traced prompt, returns the changed line ranges with the sources those lines cited, and record an "edit" feedback signal from it (this is what the Studio's Save calls; give Neon its name and signature in your report). approve.py now refuses a prompt whose trace exists but is not approved with it, or does not match (Claude's change); keep your writers consistent with that.
6. Project-only lessons stay in scope. An override created from a lesson targeted at a preset (e.g. genre suspense) applies only when that preset is in play (for a genre: scenes whose mix includes it, and only to fields it owns), or to the scenes it was made for. Global overrides must say so explicitly ("scope": "global"). Update the overrides schema if needed (core/schemas is shared: add fields, do not rename).
7. Stale detection. Every field a preset may set has an impact rule: map shared and additive fields (anti_patterns, review_questions, examples, sound.*, any field in ownership any_kind_may_add) to the steps that read them (use feeds_steps of the decision that owns the field, and the decision's steps for additive fields). Evaluate each scene's mix (a genre change affects only scenes that use it). Where a frozen prompt trace cites the changed field, mark exactly that item; otherwise fall back to the step-level rule. A change that touches nothing must say so explicitly, never return an empty stale list silently.
8. settings.py apply is all-or-nothing: preflight the whole change (pins exist, snapshots copy, hashes match, the redo step is valid) before writing anything; hold the production lock for the whole operation; write a transaction record under settings/ first and finish or roll back an interrupted one on the next run (settings.py recover, and apply calls it first).
12. Modulation rules: _library.validate_preset enforces ownership's numeric (stay inside the primary owner's limits) and additive (append only, never replace) rules for modulating kinds.

Run the full suite (python3 -m unittest discover -q tests) and python3 scripts/check_relocation.py. Commit with a clear message, push codex/rev6-fixes, and report: what changed per finding, the new tests, the trace edit function's signature for Neon, and anything you could not do.
```

---

## Prompt 2 · Neon (Antigravity) · Studio fixes

```
Work in the vibe2 folder of the Vibe Director checkout (its own git repo). Fetch, then create branch antigravity/rev6-fixes from the latest origin/claude/build-step-4. Read AGENTS.md, core/specs/rev6.md §8. The numbered items below are Astra's review findings 2, 3, 5 (Studio part), 10 and 13, written out in full. You own scripts/studio.py, scripts/build_studio.py, scripts/studio_template.html and tests/test_studio_rev6.py (plus a browser check script if you keep one). Do not edit other scripts, library/, core/ or stages/; report anything they need. Sol is fixing the core in parallel on codex/rev6-fixes; when it is pushed, merge it before you push and use its trace edit function (finding 5).

Fix, each with a focused test or browser check that fails before the fix:
2. Unsaved edits survive live reload. Keep each dirty card's actual draft value, original hash, focus and selection. On a server-sent event, refresh only cards whose files changed and are not dirty; a dirty card whose file changed elsewhere shows "Changed by <who> <when>" with Keep mine (save against the new hash) and Reload. Never rebuild a dirty card's HTML.
3. Read once, hash once. Everywhere the Studio shows content it may later save (prompts, screenplay, shot board, /api/file, /api/json), read the bytes once and compute both the shown content and its hash from those bytes.
5. Prompt tab: show a trace only when the prompt's current sha256 matches; otherwise show the prompt as untraced with "Rebuild with trace.py". Saving a traced prompt calls Sol's trace edit function so changed lines become an edit signal (feedback), and their old citations are not shown on the new text.
10. Production boundary. Project duplication refuses symlinks and anything outside the production (copytree without following links, validate every entry with _production.safe); prompt history and every discovered file go through safe() too.
13. Genre beat counts per beat: read shot board beat_genres (new, optional: beat ID → genre; an unlisted beat counts for the scene's lead genre) and beat_map, not a per-shot genre.

Verify in a real browser on a temporary copy (two tabs editing, an agent writing another file while a card is dirty, a prompt edited after its trace). Run the full suite and python3 scripts/check_relocation.py (report the isolated part if the sandbox blocks it). Commit, push antigravity/rev6-fixes, and report what changed per finding, screenshots, and anything you could not do.
```

---

## Prompt 3 · Astra (Codex) · re-check

```
Review only; do not commit. In the vibe2 folder of the Vibe Director checkout (its own git repo), fetch and check out, in a scratch worktree, origin/claude/build-step-4 merged with origin/codex/rev6-fixes and origin/antigravity/rev6-fixes. Re-check each finding of your first review (1–16), marking it fixed, partly fixed or open with evidence (a command or test you ran). Then repeat your recommended cross-check: a fresh Normal production through step 12 (tests/test_rev6_full_replay.py is a start; also try it through the CLIs), migrate a legacy production, two Studio tabs editing at once, move both productions and verify again. Report new findings in the same severity format, with owners.
```

# Rev 6 build · prompts to paste

Order: paste **1 (Sol, Codex)** now. Paste **2 (Neon, Antigravity)** when Sol reports its branch is pushed. Paste **3 (Astra, Codex)** when Neon reports. Claude works on steps 07–12 meanwhile and merges everything at the end.

## 1 · Sol in Codex (core code, package B)

```text
Work in the vibe2 folder of the Vibe Director checkout (its own git repo). Fetch, then create branch codex/rev6-core from the latest origin/claude/build-step-4.

Read vibe2/AGENTS.md, then core/specs/rev6.md in full. You own package B (§0 lists your files; do not edit files owned by other packages, write any needed change in your report). Build:
- scripts/_library.py: load, validate (against core/ownership.json), flatten parents, bump, resolve with the genre mix (lead, weighted numbers with style limits and conflicts, beat_targets by largest remainder, <15 % rule). Keep the old resolver for preset_format "profiles-0".
- scripts/settings.py: list, show, fork, pin, impact, apply (redo-from-NN, from-now, cancel), stale dismiss (§5).
- scripts/_changes.py and scripts/changes.py: hash-checked atomic writes, locked append to log/changes.jsonl, since/peek/record/write CLI with reader cursors (§4).
- scripts/trace.py: build (⟦…⟧ and [[src: …]] markers), untraced, explain, cites, prompts/index.json and history (§6).
- scripts/feedback.py and scripts/learn.py (§7); learn refuses normal targets and non-Teach signals.
- scripts/migrate_rev6.py (§3.4) and new_production.py writing project.json (library-1, Normal presets by default).
- JSON schemas for preset, project, change line, trace, signal line, proposal, stale.
- approve.py: on approval, clear matching settings/stale.json entries (only this small change in approve.py; tell Claude in your report).
- Delete profiles/ only after migrate_rev6.py has snapshotted it into every production under examples/ and the tests pass.
Library content in library/ is written by Claude: do not change it; report problems. approve.py, timing.py and impact.py still call _profiles.resolve_layers for profiles-0 productions: keep that function working (a shim over _library is fine). Claude has already moved steps 07–12 to the rev 6 folders (package C, §9); build on that, and merge origin/claude/build-step-4 again before you push if it moved.

Tests: add focused unittest files under tests/ for each module, covering acceptance items 2–6 of §10 with temporary copies of examples/lion-and-mouse (replay as the existing tests do). Run the whole suite and python3 scripts/check_relocation.py. Standard library only. No generation of any media. Commit with clear messages and push codex/rev6-core. Report: what you built, test results, any spec point you could not follow and why, and any change you need in files you do not own.
```

## 2 · Neon in Antigravity (Studio editing, package D)

```text
Work in the vibe2 folder of the Vibe Director checkout (its own git repo). Fetch, then create branch antigravity/rev6-studio from origin/codex/rev6-core and merge origin/claude/build-step-4 into it (Claude's steps 07–12 moved folders; the Studio already reads the new ones).

Read vibe2/AGENTS.md, core/specs/rev6.md (all of it; §8 is yours, §4–§7 are the modules you call), and the current Studio: scripts/build_studio.py, scripts/studio_template.html, scripts/studio.py, tests/test_route_studio.py. You own package D: only those three scripts and tests/test_studio_*.py.

Build the §8 Studio on the existing page, keeping its colourful slide-like design, its eight tabs, the presenter keys and the read-only file:// mode:
- the server API in §8.1, every write through _changes (hash-checked, 409 on conflict), the existing Host/Origin/JSON checks kept, server-sent events for live reload;
- the top bar (project picker: New, Open, Duplicate, Recent; four setting chips with name and version and an update dot);
- pipeline tiles relabelled to the rev 6 steps (07 Clips and route … 12 Audio post) with approved / edited / stale / open / skipped states;
- per-scene genre sliders summing to 100, lead badge, target vs actual beats, blend conflicts;
- Prompt and Feedback tabs on every card (scene, shot, panel, sheet, clip, first frame, take): trace hover per line, untraced badge, history; verdict, what chips, note, Teach switch with target picker;
- drawers: Prompts, Library (inherited/changed markers, versions, changelog, Fork), Learning (badge, pending by target, proposals with diff and fixture side by side, decide buttons), Log;
- the setting-change popup (stale list by step, rule diff, Redo from step N / Use only from now on / Cancel);
- stale badges; Approve dialog with the optional "what should the director do differently next time?" line.
The Studio never starts any generation and never sets Teach on its own.

Verify in a browser on a migrated copy of a production (never the owner's live productions): edit S03's frames in the Studio and show the change line; produce a conflict from a second tab; change the style chip to a fork and walk the popup; mark one feedback signal Teach. Add tests for every endpoint (refusals included). Run the whole suite and python3 scripts/check_relocation.py. Commit and push antigravity/rev6-studio. Report with screenshots of the top bar, a shot card's Prompt and Feedback tabs, the popup and the Learning drawer, plus test results and anything you could not do.
```

## 3 · Astra in Codex (cross-check, package E)

```text
Review only; do not commit. In the vibe2 folder of the Vibe Director checkout (its own git repo), fetch and read: core/specs/rev6.md, library/, core/ownership.json, core/feedback.md, stages/learning/SKILL.md and stages 07–12 on origin/claude/build-step-4; scripts and tests on origin/codex/rev6-core; Studio files on origin/antigravity/rev6-studio.

Check each package against the spec and the plan's rules: Normal is never written; Teach only by the owner; versions frozen; pinned snapshots make a moved project reproducible; hash-checked writes cannot lose an edit; stale lists are complete and not over-broad; traces cannot cite unknown refs; nothing reads outside vibe2/; the Studio cannot start generation; the Host/Origin checks still hold for every new endpoint; Blender work stays with Opus, Neon or Astra. Run the whole test suite on a merge of the three branches in a scratch worktree outside the owner's checkout.

Report findings ranked by severity, each with file:line, the failure scenario and the fix. Say plainly what you verified and what you could not.
```

# Start from existing clips · build prompts (2026-12-15)

Spec: `core/specs/import_slots.md`. Claude built the UI. Neon builds the backend, then Astra checks and fixes and pushes the final branch. Claude merges it.

---

## Prompt 1 · Neon (Antigravity) · build the backend

```
Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, then create branch antigravity/import-slots from the latest origin/claude/build-step-4.

Build everything behind the new Slots and Timeline pages, exactly as core/specs/import_slots.md §2–§7 describes. Claude already built the UI in scripts/studio_template.html (functions slotsView, timelineView and the /api/slots/* calls); keep its data shape and endpoints, and change the UI only where the backend needs it (say so in your report).

That means: the `slots` data in build_studio.collect() for both import and pipeline productions; the endpoints in studio.py (insert, remove, image, fill, upload, prompt, approve, edits/add) with the same production check, lock and change log as other Studio writes; start="import" in new_production.py, the Studio's New production modal and `vibe2.sh start`; 07_clips/slots.json as the clip order in import mode, read by one function used by clips.plan, approve.rebuild and edit.assemble; the `imported` route in the route and take-request schemas; edits in 11_edit/edits/ that replace the clips they cover in the cut, and go stale as §5 says.

Keep these rules: only the owner approves; no image, audio, video or GPU generation; no Blender; nothing deleted except an empty slot; a fill copies the named file and never moves or changes it, never follows a symlink, and takes only video or image files; nothing in vibe2/ imports from outside it.

Add the §7 tests, check both tabs in a browser on a test production, run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push antigravity/import-slots, and report what you built, what you tested, and anything you could not do.
```

---

## Prompt 2 · Astra (Codex) · check and fix

```
This is a check-and-fix pass, not review only. Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, create branch codex/import-slots-final from origin/antigravity/import-slots.

1. Check the import start, Slots and Timeline against core/specs/import_slots.md. Run §7 end to end through the Studio API on a fresh import production with fixture clips: fill by path and by upload, insert, image slot, prompt request, approve 07 and every slot, add and approve an edit over C02+C03, assemble the locked cut and check the edit replaces those clips and the frame count matches.
2. Try to break it: fill from a symlink, a non-media file or a path inside log/ or rev/; remove a filled slot; approve a slot with no take; change a covered slot's take after the edit is approved; reorder so an edit's slots are no longer next to each other; a route change on an imported slot; a pipeline production's Slots page.
3. Fix every P0/P1 problem yourself, in any file, with a regression test for each. List P2 items as follow-ups; do not fix them.
4. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push codex/import-slots-final, and report what you fixed (with tests), the P2 follow-ups, and whether it is ready for main.
```

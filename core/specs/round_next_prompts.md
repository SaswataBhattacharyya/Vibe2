# Next round · build prompts (2026-12-16)

Plan: `core/specs/round_next_plan.md` (sections 1 to 7; the owner approved decisions 5a to 5g and the Bin page).
Order: **Sol builds** (prompt 1), **Neon checks and fixes** (prompt 2): both done. Then **Sol builds the copy feature** (1b), **Neon checks and fixes it** (2b), and **Astra checks and fixes everything** last (prompt 3). Claude merges Astra's branch.
Paste each prompt only after the previous one has reported back.

---

## Prompt 1 · Sol · build everything

```
Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, then create branch sol/round-next from the latest origin/claude/build-step-4.

Build everything in core/specs/round_next_plan.md, sections 1, 5 and 6, screens and backend both. The owner approved every recommendation in section 5 (a to g) and the Bin page in section 6.

1. Home screen in the Studio. ./vibe2.sh only checks the computer and opens the browser. Home shows recent productions, New production (any name is turned into a slug, so lion_mouse becomes lion-mouse; it re-asks when the name is taken), Start from brief or Start from existing clips, Open a folder, and Archive (moves the production to <productions>/archive/, never deletes; can be restored). Keep `./vibe2.sh start <folder>` working for scripts.
2. Rename the Slots tab to Sequence in the UI, everywhere the owner sees it. Keep 07_clips/slots.json and the API names, so nothing on disk changes.
3. Reject and Restore. Clips: Reject moves a take to 10_takes/<C>/discarded/<T>/ with a reason; Restore moves it back to review/. Edits: Retire and Restore. Images: each new fill keeps the previous file in 09_first_frames/<C>/history/ (numbered); a History strip lets the owner pick an earlier one. Sequence: History restores a saved slot order from 07_clips/rev/. Sounds: removing keeps the file. Decision 5b: a slot whose approved take is rejected falls back to the take approved before it, else becomes empty and step 11 reopens.
4. Bin tab: everything rejected, replaced, removed or retired, newest first, with preview, time, who, reason, Restore. "Stale now" list on top linking to stale items. The Bin reads the kept folders; it keeps no copies of its own.
5. Sound tracks on the Timeline: Dialogue, SFX and Music under the edits track. Drop a file on a track at a time; drag to move; trim the ends; set the volume; play picture and sound together in the browser. Save to 12_audio/ in a form audio_post can mix; the final mix stays FFmpeg (audio_post). Decision 5e: an imported clip's own sound becomes its Dialogue, with music ducked under it, mutable per clip.
6. Decision 5c: the production's own size and fps win in the cut; other clips are scaled and padded, never stretched. Decision 5d: a clip the browser cannot play (HEVC, ProRes) gets a small H.264 preview copy next to it; the cut uses the original.

Rules: Reject, Replace, Remove, Retire and Archive never delete. Every Restore is one line in log/approvals.jsonl, and restoring never approves (the owner approves again). Restore is refused, with a reason, if the file is missing or changed on disk. Only the owner approves. No image, audio, video or GPU generation; no Blender. FFmpeg-only work (preview copies, scaling, mixing) is allowed. Nothing in vibe2/ imports from outside it; Python standard library only.

Write tests for every item above and for the break tests in section 6. Check every new screen in a browser on a test production. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push sol/round-next, and report what you built, what you tested, and anything you could not do.
```

---

## Prompt 2 · Neon (Antigravity) · check and fix

```
This is a check-and-fix pass, not review only. Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, create branch antigravity/round-next-check from origin/sol/round-next.

1. Check Sol's build against core/specs/round_next_plan.md sections 1, 5 and 6, item by item. List anything missing or different and build it.
2. Use it as the owner would, in a browser, on a fresh production started from Home with "Start from existing clips": fill the sequence with fixture clips of mixed size and fps, one HEVC, one silent; approve; add an edit over two slots; drop music and an effect on the Timeline; reject a take the edit used, check the edit goes stale, restore the take from the Bin and check the edit is approved again; overwrite an image three times and restore the first; restore an old slot order; archive and restore the production.
3. Fix every P0/P1 problem yourself, in any file, with a regression test for each. List P2 items; do not fix them.
4. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push antigravity/round-next-check, and report what you fixed (with tests) and the P2 items.
```

---

## Prompt 1b · Sol · build "Copy for another tool"

Run this after Neon's pass (antigravity/round-next-check), which is done.

```
Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, then create branch sol/copy-prompts from the latest origin/antigravity/round-next-check, then run git merge origin/claude/build-step-4 (it adds only the updated specs, including section 7; it merges cleanly).

Build "Copy for another tool" exactly as core/specs/round_next_plan.md section 7 describes:
1. On every prompt the Studio shows (storyboard panels, character, prop and set sheets, first frames, clip prompts for H3 direct and Blender-guided, and the image and clip prompt requests on Sequence slots), add Copy for another tool (the full pack) and Copy text only.
2. The pack: production, item and kind; what to make (image or video, size, aspect, and for video fps, frames and seconds from the production settings and clip plan); the prompt (the box's current text, marked "(unsaved edit)" when not saved); the negative prompt if there is one; the files to attach, in order, with their <Picture N> labels, kind, file name and why; and warnings for a missing reference, an untraced prompt or a stale prompt.
3. Under the button, Bring these files: thumbnails in the same order, each with Download and Copy path, plus Download all (.zip). Name the zip entries "Picture 1 - <kind> - <file>". Serve files and the zip only through the Studio's existing token and production checks, only from inside the production, and never through a symlink.
4. Reference list source: refs_direct.json or refs.json for clips; for other prompts, the image files in the prompt's verified trace sources. Add it to build_studio.collect() as a `bring` list per prompt, so the UI does not guess. In your report, list each prompt kind and where its files come from.
5. Made elsewhere? Drop the result here, on the same card. An image goes into the matching image slot or first frame, keeping the earlier one in history. A clip is filed as a new take in review/, never approved, with origin "external" plus an optional tool name the owner types. Reuse the existing fill, upload and take-filing code; do not write a second import path.

Rules: copying never changes a file or approves anything; no network calls; no generation; Python standard library only; navigator.clipboard with a select-and-copy fallback.

Tests: the pack text for an H3 clip with 3 references, a Blender clip, a storyboard panel and a prompt with no references; a missing reference file named in the pack; an unsaved edit marked; the zip names and order; a symlinked or outside reference refused; an external clip filed in review/ and not approved; an external image keeping the earlier one in history. Check every prompt card in a browser, including the clipboard copy. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push sol/copy-prompts, and report what you built, what you tested, and anything you could not do.
```

---

## Prompt 2b · Neon (Antigravity) · check and fix the copy feature

```
This is a check-and-fix pass, not review only. Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, create branch antigravity/copy-prompts-check from origin/sol/copy-prompts.

1. Check Sol's build against core/specs/round_next_plan.md section 7, item by item. Build anything missing.
2. Use it as the owner would, in a browser, on a test production. For an H3 clip with references: Copy for another tool, paste the pack into a text file, and check that every file it names is in Download all (.zip) in the same order with the same labels. Then drop a clip "made elsewhere" and check it lands in review/, not approved, and can be approved, rejected and restored. Repeat for a storyboard panel image and for a Sequence slot image. Edit a prompt without saving and check the pack says "(unsaved edit)". Delete a reference file and check the pack names it.
3. Fix every P0/P1 problem yourself, in any file, with a regression test for each. List P2 items; do not fix them.
4. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push antigravity/copy-prompts-check, and report what you fixed (with tests) and the P2 items.
```

---

## Prompt 3 · Astra (Codex) · check and fix, round 2 break sweep

```
This is the final check-and-fix pass, not review only. Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, create branch codex/round-next-final from origin/antigravity/copy-prompts-check (it contains Sol's round-next build, Neon's fixes and the copy feature).

1. Run every break point in core/specs/round_next_plan.md section 4 and the break tests in section 6. That covers launch twice, two tabs on the same item, big and many-file drops, disk full, missing sources, odd media, edits after changes, sound past the end, rejecting the only approved take, old productions, and a moved production. Each one becomes a permanent test.
2. Copy for another tool (section 7): for every prompt kind, check the pack against the files in its zip, and that a result dropped back in lands in review or history, never approved. Add these to the sweep.
3. Check that nothing is ever deleted: after the whole sweep, every file ever filled, uploaded or recorded must still exist somewhere in the production, and the Bin must list every rejected, replaced, removed or retired item.
4. Fix every P0/P1 problem yourself, in any file, with a regression test for each. List P2 items as follow-ups; do not fix them.
5. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push codex/round-next-final, and report what you fixed (with tests), the P2 follow-ups, and whether it is ready for main.
```

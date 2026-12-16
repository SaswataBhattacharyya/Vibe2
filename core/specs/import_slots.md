# Start from existing clips: slot board and timeline · spec

**Owner's ask (2026-12-15):** continue the Lion and Mouse film already made in Vibe Director without redoing steps 01–06. Bring in only the clips the owner picks (the first 6 or 7, plus their stitched edit of clips 2 and 3), slot by slot, like the storyboard. Insert a slot when a new clip or image is needed. Write a prompt for a slot only when asked. Then edit and stitch. Show the edits next to the originals on a timeline.

**Split:** Claude built the UI (Slots and Timeline tabs in `scripts/studio_template.html`). Neon builds everything behind it (this spec, §2–§6). Astra checks and fixes. The UI already runs against this contract with a mock; it falls back to a read-only view of the production's clips when `slots` is missing from the Studio data.

## 1. What the owner sees (built)

| Page | What it does |
| --- | --- |
| **Slots** | One card per clip slot, in film order. Drop a clip (or several) on a slot, or click it to give a file path. **+** between cards inserts an empty slot. **+ image** adds an image slot (first frame or reference) to a clip slot. *Write clip prompt* / *write prompt* asks the director for a prompt; the card shows "prompt asked". **Approve** per slot. **Replace…** adds a new take to a filled slot. **Remove** only on an empty slot. |
| **Timeline** | Track 1: the slots' clips at their real durations (imported cyan, generated amber, approved green, empty hatched). Track 2: edits (violet), placed under the slots they cover. **Use edits** plays each edit in place of the clips it covers and dims those clips. **Play sequence** plays the whole film in order with a moving playhead. Zoom and Fit. **Add an edit…** takes a file path, a name and the slots it covers. Click a block to preview it; an edit can be approved there. |

## 2. Data the Studio reads: `slots` in `build_studio.collect()`

```json
"slots": {
  "mode": "import",                      // "import" for productions started from existing clips, else "pipeline"
  "fps": 24,
  "slots": [{
    "id": "C02", "label": "Mouse runs to the paw",
    "status": "empty | filled | approved | stale",
    "source": "imported | generated | null",
    "clip": {"file": "10_takes/C02/review/T001/take.mp4", "take": "T001",
             "origin": "/where/it/was/copied/from.mp4", "duration_s": 15.01} ,   // null when empty
    "images": [{"id": "C02-I1", "role": "first_frame | reference",
                "file": "09_first_frames/C02/C02-I1.png" , "status": "empty | filled | approved"}],
    "requests": [{"kind": "clip | image", "image": "C02-I1 | null", "time": "…"}]
  }],
  "edits": [{"id": "E01", "label": "C02+C03 stitched", "file": "11_edit/edits/E01/edit.mp4",
             "covers": ["C02", "C03"], "status": "filled | approved | stale",
             "origin": "/where/it/was/copied/from.mp4", "duration_s": 8.0}]
}
```

`file` paths are production-relative and served by the Studio. `duration_s` comes from ffprobe (the UI measures in the browser when it is missing). In pipeline mode, build `slots` from the clip plan and takes so both modes use one page.

## 3. Endpoints the UI calls (all POST, JSON unless noted; same production check, lock and change log as other Studio writes)

| Endpoint | Body | Effect / reply |
| --- | --- | --- |
| `/api/slots/insert` | `{after: "C02" or null, count?: 1}` | New empty slot(s) after `after` (null = first). IDs never renumber: a new slot takes the next free number (C08), and the order list sets its place. Reply `{slots: ["C08", …]}` |
| `/api/slots/remove` | `{slot}` | Only an empty slot with no files and no takes |
| `/api/slots/image` | `{slot, role}` | New empty image slot `C02-I1`, `C02-I2` … |
| `/api/slots/fill` | `{slot, image?: id, path}` | Copy a file from this computer into the slot. Clip → `takes.file_take` (a new take each time; nothing overwritten). Image → `09_first_frames/<C>/<id>.<ext>`. Only regular files with a video or image extension; never follow a symlink; the original is never moved or changed. |
| `/api/slots/upload?slot=&image=` | raw bytes; headers `Content-Type`, `X-Filename` (URL-encoded) | Same as fill, for files dropped from the desktop. Cap the size (e.g. 4 GB), write to a temp file in the production, then move. |
| `/api/slots/prompt` | `{slot, kind: "clip" or "image", image?}` | Records a request for the director (an `approve.py ask` open question plus `07_clips/requests.jsonl`). It never writes a prompt and never generates. The agent writes the prompt with `trace.py` on its next turn. |
| `/api/slots/approve` | `{slot, owner_note}` or `{edit, owner_note}` | Slot: approve its newest take for step 10 (same rules as `takes.decide` + `approve.py`). Edit: approve the edit (see §5). Studio approvals already use the owner's note from the modal. |
| `/api/edits/add` | `{path, covers: [...], label}` | Copy into `11_edit/edits/E0N/edit.mp4` with `edit.json` `{label, covers, origin}` |

Refusals reply `{error}` with a 4xx code; the UI shows the text.

## 4. Starting a production from existing clips

- `new_production.create(..., start="import")` and the Studio's New production modal get the choice *Start from brief* / *Start from existing clips*. `vibe2.sh start` → **n** asks the same.
- Steps 01–06 show **skipped** with the reason "imported" (not approved). Presets are still pinned in `project.json` and prompts for new slots use them.
- Slot list lives in `07_clips/slots.json` `{mode, order: [...], slots: {id: {label, images, route}}}`. **Step 07 approval = the owner approves the slot list**; inserting or removing a slot after that reopens 07, like any approved file.
- Every expected clip in import mode = the slots in `order`. `clips.plan()`, `approve.rebuild` (expected clips, steps 08–10) and `edit.assemble` read the order from `slots.json` in import mode, from the shot board otherwise. One function decides; nothing reads both.
- An imported clip's route is `imported`: add it to the route and take-request schemas. A slot later generated with H3 uses `direct_h3` or `blender` as today, and finding P (a take must match its slot's current route) still holds.

## 5. Edits and the cut

- An approved edit replaces the clips it covers in the official assembly (step 11), in the position of its first covered slot. Covered slots still need an approved clip (the edit is built from them) unless the owner approves the edit alone; record which in `edit.json`.
- An edit becomes **stale** when a slot it covers gets a different approved take, is removed, or is reordered out of a contiguous run.
- The preview cut and the locked cut use the same rule as **Use edits** on the timeline.

## 6. Rules that do not change

Only the owner approves. No generation, no Blender, nothing deleted (Remove only on an empty slot). Nothing in `vibe2/` reads outside it except the file the owner names for a fill or drop. Locks, the settings transaction, change log, frozen revisions and every existing refusal stay in force.

## 7. Acceptance

- A test production started with `start="import"`: steps 01–06 skipped; fill 7 slots from fixture clips (by path and by upload), insert one slot between C01 and C02, add an image slot and fill it, ask for a clip prompt (an open question appears; no prompt file written), approve the slot list (07), approve each slot (10), add an edit covering C02+C03 and approve it, assemble the locked cut: the edit plays in place of C02–C03 and the frame count matches.
- Refusals: remove a filled slot; fill from a symlink or a non-media file; approve a slot with no take; a stale edit in the cut.
- Pipeline productions: the Slots page shows the clip plan's clips; nothing else changes; the full suite passes.
- Browser check of both tabs on the test production (drop, insert, play sequence).

## 8. Follow-ups (P2, from Astra's closing pass, 2026-12-16)

Merged with Astra's GO (codex/import-slots-final, 38b32f3, 146 tests). Left for later on purpose:

1. **Browser codec compatibility.** Chromium playback was verified with WebM; MP4 output was verified with FFmpeg only. Check that H.264 MP4 takes play in the Studio's browsers, or offer a browser-friendly preview copy.
2. **Speed with large approved media.** State rebuilds hash every approved media file each time; cache by size and modified time.
3. **Image role chooser.** **+ image** always makes a first-frame slot; add a choice of first frame or reference.

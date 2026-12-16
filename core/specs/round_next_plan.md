# Next round: open in the app, reject, sequence, audio on the timeline · plan (2026-12-16)

## 1. Your questions, answered

**Is there a separate place for edited and accepted clips, or is it the slots page?** It is the slots page, and that is the right place. Each page has one job:

| Page | Job | Folder |
| --- | --- | --- |
| **Clips** | The workshop for one clip: every take, its prompt, its feedback | `10_takes/<C>/review/`, `approved/`, `discarded/` |
| **Slots** (rename proposed below) | The film in order: which approved take plays in each place | `07_clips/slots.json` |
| **Timeline** | The film playing: clips, your edits on top of them, and (new) sound | `11_edit/` (edits, preview, locked cut), `12_audio/` |

An approved clip shows green in its slot. An edit (like your stitched C02+C03) sits on the Timeline's edit track and replaces those slots when the cut is made.

```text
 Clips (takes)            Slots (order)            Timeline                         Final
 10_takes/C02/T001 ─┐
 10_takes/C02/T002 ─┼─► C02 = T002 (approved) ─► clips track ─┐
 10_takes/C03/T001 ───► C03 = T001 (approved) ─► clips track ─┼─► 11_edit/locked_cut.mp4 ─► 12_audio/final.mp4
 your C02+C03 edit ─────────────────────────────► edits track ─┤        (step 11)               (step 12)
 music, SFX, voice ─────────────────────────────► sound tracks ┘
        ▲                                                │
        └──────────── reject / replace / re-edit ◄───────┘   any step can be reopened; each approval is a new revision
```

**Reject in Clips.** Yes. Takes already have a `discarded/` folder; the button is missing. Reject moves a take there (kept, never deleted), its slot falls back to the previous approved take or becomes empty, and an edit that used it goes stale.

**Drag audio onto the Timeline.** Yes. Add sound tracks under the edits track (Dialogue, SFX, Music). Drop a file on a track at a time, drag it to move it, trim its ends, set its volume. The Timeline plays picture and sound together. The final mix is still made by `audio_post` (FFmpeg), so what you hear in the browser is a preview of the mix.

**The terminal questions inside the app.** Yes. `./vibe2.sh` will only check the computer and open the browser. The Studio opens on a **Home** screen: your recent productions, *New production* (name it in any form; `lion_mouse` becomes `lion-mouse`), *Start from brief* or *Start from existing clips*, and *Open a folder*.

## 2. Fixed today (pushed, 149 tests pass)

| Your error | Cause | Fix |
| --- | --- | --- |
| Studio traceback "approval_line.host: value outside allowed choices" | An old trial (13 Dec, build step 2) wrote hosts as free text, "Claude Code (desktop)" and "Codex Desktop". Today's code only accepts fixed names. | Old free-text hosts are read as the nearest real one (never as the Studio). The Studio rebuilds its state first and reports a broken production in one line, never a traceback. |
| `lion_mouse` refused, then a KeyError | The name rule wants hyphens; the launcher did not re-ask and crashed reading the error | The launcher turns `lion_mouse` into `lion-mouse`, re-asks on an empty or taken name, and shows the real error |
| A temporary test copy of `lm-suspense` in your list | A copy from my own testing was saved to your recent list | Removed; copies in the temp folder are never listed |

## 3. Break sweep, round 1 (26 cases plus a cut and a browser check)

| Case | Result |
| --- | --- |
| H.264, WebM, HEVC clips; clip with no sound; 30 fps 1080p next to 24 fps 720p; path with spaces and ü | Accepted |
| Text file renamed `.mp4`, half-copied mp4, symlink, missing file, PNG as a clip, unknown slot | Refused with a clear message |
| Remove a filled slot; approve an empty slot or without your note; edit over non-adjacent slots | Refused |
| Insert 50 slots, then remove them | Works |
| Cut of 24 fps 720p + 30 fps 1080p + silent clip | Works: 144 frames at 24 fps, 1280×720, sound track kept |
| Your real Vibe Director clips in your browser (Chromium) | H.264/AAC 1344×768 24 fps: plays. HEVC would not play |
| **Bug:** a clip in any folder named `rev` or `log` was refused | Fixed: only this production's own `log/` and `rev/` are protected |
| **Bug:** damaged `state.json` stopped the Studio | Fixed: it is rebuilt from the logs on open |
| **Bug:** damaged `slots.json` gave a raw Python error | Fixed: one-line message that says how to recover |

## 4. Break points still to test (round 2)

| Area | How it could break | Test |
| --- | --- | --- |
| Launch | Port taken; Studio already running; browser not opening; no productions yet; folder moved while open | Start twice; start with none; move the folder mid-session |
| Two windows | Two tabs or Studio + an agent editing the same slot or file | Concurrent fills, saves and approvals; the second must get a conflict, never a silent overwrite |
| Drag and drop | Dropping 10 large clips at once; dropping a folder; drop from a browser page; closing the tab mid-upload | Big-file and many-file uploads; half-written files must not appear as takes |
| Disk | Disk full mid-copy; a 4 GB clip; a clip on an unplugged drive | Fill with no space left; huge file; vanished source |
| Media | ProRes/HEVC/variable frame rate/odd sizes/portrait; 48 kHz vs 44.1 kHz sound; clips with no sound | Cut and mix each; check sync over a long film |
| Edits | A covered clip replaced or rejected after the edit was approved; slots reordered; edit longer than its slots | Edit goes stale or stays, per your decision (5a) |
| Sound (new) | Audio past the end of the film; overlapping music; very long files; mismatched sample rates; deleting a sound file | Mix and preview; final length must equal the picture |
| Reject (new) | Rejecting the only approved take; rejecting a take an edit uses; rejecting while a cut is locked | Slot, edit and step 11 states afterwards |
| Old productions | Pre-rev-6, pre-import, hand-edited logs | Open, upgrade, rebuild |
| Moving and sharing | Production copied to another computer or drive; vibe2 updated with `git pull` mid-production | Relocation check plus open on a copy |

Every case becomes a permanent test, as in round 1.

## 5. Your decisions (break points where the right answer is yours)

| # | Question | My recommendation |
| --- | --- | --- |
| a | You replace or reject a clip that an approved edit was made from. | The edit turns **stale** (shown amber) and the cut uses the clips until you re-approve or replace the edit. This is today's behaviour. |
| b | You reject the approved take of a slot. | The slot falls back to the take approved before it; if there is none, it becomes empty and step 11 reopens. |
| c | Clips differ in size or frame rate (yours are 1344×768). | The production's own size and fps win; other clips are scaled and padded to fit, never stretched. Today the first clip decides. |
| d | A clip will not play in the browser (HEVC, ProRes). | Accept it and make a small browser preview copy next to it automatically. The cut still uses the original. |
| e | Imported clips carry their own sound (H3 dialogue and effects). | Keep it as the Dialogue track and duck the music under it; you can mute it per clip. |
| f | Removing a production from inside the app. | Move it to an `archive/` folder inside your productions folder, never delete it. |
| g | The name "Slots". | Rename it **Sequence**: "the film's sequence of clips". Other options: *Reel*, *Cut list*. |

## 6. Undo: get back anything rejected, replaced or stale (added at your request)

**Decisions a to g: approved by you on 2026-12-16 ("Yes to all").**

There are two different things to get back.

| What | What it means | Who causes it | How you get it back |
| --- | --- | --- | --- |
| **Rejected** | You said "not this one" | You (a click) | **Restore** button. Rejected items are never deleted, so this is always possible. |
| **Stale** | An earlier approval no longer matches, because something it was built from changed | Vibe2 detects it on its own | Restoring what changed clears it on its own. Or **Re-approve** to keep it as it is now. |

So nothing is "marked stale" by hand. If you reject or replace something by mistake, you restore *that*, and anything that went stale because of it turns green again.

| Item | Today | After this round |
| --- | --- | --- |
| **Clip takes** | Rejected takes move to `10_takes/<C>/discarded/<T>/` with a reason, but there is no way back | A **Rejected** filter in Clips. **Restore** moves the take back to `review/` and logs it, and you can approve it again |
| **Edits** (your stitched clips) | Each new edit gets a new number (E01, E02 …), so nothing is overwritten | Reject or **Retire** an edit. It stays in `11_edit/edits/<E>/` and leaves the Timeline. **Restore** puts it back. A stale edit shows *what changed* and offers *restore that clip* or *re-approve* |
| **Images** (first frames, references) | **Risk found: filling an image slot again overwrites the old image** (`09_first_frames/<C>/<image>.png`). The old one is lost unless it was approved | Each fill keeps the previous image in `09_first_frames/<C>/history/`, numbered. A **History** strip under the image slot lets you pick any earlier one |
| **Slot order and removed slots** | Each save of the slot list is kept as a revision under `07_clips/rev/` | **History** on the Sequence page lists the last saves. *Restore this order* brings slots and removed slots back. Takes and files are never touched |
| **Sounds** (new) | Not built yet | Built the same way: removing a sound from a track keeps the file, and **Restore** puts it back |

**The Bin page (owner's choice, 2026-12-16).** One Studio tab lists everything rejected, replaced, removed or retired, newest first. That covers takes, edits, images, slot orders and sounds. Each row shows a preview, when it happened, who did it, the reason, and **Restore**. A **Stale now** list sits at the top: stale items stay in place, shown amber, and the list links to them. The Bin only shows the kept folders (`discarded/`, `history/`, `rev/`, `11_edit/edits/<E>` marked retired, `archive/`); it never stores its own copies. Emptying the Bin is not in this round.

**Rules for every Restore**

1. Nothing is ever deleted by Reject, Replace, Remove or Retire. Files only move to a kept folder.
2. Every Restore is one line in `log/approvals.jsonl`: who did it, when and what. Restoring gives no approval. You approve again with one click, so an approval always means you looked at it.
3. Restore is refused, with a reason, if the item's file is missing or was changed on disk.
4. Only **Archive production** (decision f) takes a production out of the list, and it can be restored too.

**Break tests added to round 2:** reject then restore a take that an approved edit used, and check the edit turns green again. Overwrite an image three times and restore the first one. Restore a slot order after its slots were refilled. Restore a file that was deleted on disk (must be refused). Reject and restore the same take quickly from two tabs.

## 7. Copy for another tool (owner's request, 2026-12-16)

Use: the owner, or anyone, makes an image or clip in a tool outside the agent (a website, another app), then brings the result back. Vibe2 still generates nothing.

**Where.** Every prompt the Studio shows: storyboard panels, character, prop and set sheets, first frames, clip prompts (H3 direct and Blender-guided), and the image and clip prompt requests on Sequence slots.

**The button: Copy for another tool.** It copies one plain-text pack to the clipboard:

```text
VIBE2 · lm-suspense · C04 · clip prompt (H3 direct)
Make: video, 1344×768, 24 fps, 121 frames (5.04 s)

PROMPT
<the prompt text; the box's current text, marked "(unsaved edit)" when not saved yet>

NEGATIVE (only if the prompt has one)
<...>

ATTACH THESE FILES, IN THIS ORDER (the prompt calls them <Picture N>)
<Picture 1> first frame  · C04_first_frame.png  · the opening frame
<Picture 2> character    · CHR_mouse.png        · the mouse's look
<Picture 3> location     · SET_jungle.png       · the jungle clearing

WARNINGS (only if any): reference missing on disk · prompt not traced · prompt stale
```

**Under the button: Bring these files.** One thumbnail per file, in the same order and labels, each with **Download** and **Copy path**, plus **Download all (.zip)**. Files in the zip are named `Picture 1 - first_frame - C04_first_frame.png`, so they sort in the right order in any upload box. There is also a small **Copy text only** button.

**Where the list comes from.**
- Clips: `07_clips/<C>/refs_direct.json` (H3 direct, labels `<Picture N>`) or `10_takes/<C>/refs.json` (Blender-guided).
- Other prompts: the image files in the prompt's verified trace sources.
- A prompt with no reference images shows "No files to attach".
- Output size, aspect, fps and frames come from the production settings and the clip plan.

**Bringing the result back.** The same card has **Made elsewhere? Drop the result here**.
- Images: the result goes into the matching image slot or first frame.
- Clips: the result is filed as a new take in `review/`, never approved.
- The source is recorded as external, with an optional tool name the owner types.
- The owner approves as usual. Reject and Restore work the same as for any other take.

**Rules.**
- Copying never changes a file and never approves anything.
- A missing reference file is named in the pack and the button still works.
- The clipboard uses `navigator.clipboard` (127.0.0.1 counts as secure). The fallback is select-and-copy, for browsers without it.
- No network calls and no generation.

## 8. Who builds what

Owner's choice (2026-12-16): **Sol builds everything** (screens and backend). **Neon checks and fixes.** **Astra checks and fixes last**, including round 2 of the break sweep. Claude writes the prompts and merges. The prompts are in `core/specs/round_next_prompts.md`.

## 9. Follow-ups (P2, from Astra's closing pass, 2026-12-16)

Merged with Astra's GO (codex/round-next-final, 5b72425, 177 tests, relocation pass). Left for later on purpose:

1. **Broken-pipe noise.** When Chromium drops a media request partway (seeking, closing a tab), the Studio prints a harmless traceback. Catch `BrokenPipeError` / `ConnectionResetError` in file serving and stay quiet.
2. **Slot-version speed.** Slot versions are recalculated many times for one Studio build; compute once per build for large productions.

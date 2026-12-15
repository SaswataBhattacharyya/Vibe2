# Production folder conventions

Every agent, in every host, reads and writes a production the same way. This file is the contract. If a stage pack and this file disagree, this file wins until the stage pack is corrected.

## 1. Layout

```text
<production>/
  project.json               name, pinned presets, scene genre mix (spec core/specs/rev6.md §3)
  settings/pinned/ overrides.json stale.json
  state.json                 rebuilt from the log; never edited by hand
  log/approvals.jsonl        one line per owner decision (see approvals.md)
  log/jobs.jsonl             provider jobs: submitted, running, finished, failed
  log/changes.jsonl          every write by the Studio or an agent (rev6 §4)
  log/route.jsonl            one line per route change
  feedback/signals.jsonl  feedback/proposals/
  prompts/index.json  prompts/history/  prompts/base/
  movie_log.html             static, rebuilt after each approval
  studio.html                Vibe2 Studio reader, rebuilt with the log (scripts/studio.py serves it)
  00_brief/brief.md
  01_direction/direction.json
  02_screenplay/screenplay.md
  03_shotboard/shotboard.json, shotboard.md
  04_bible/<character|prop|location>/<SHEET_ID>/prompt.md, candidates/, selected.json
  05_storyboard/<PANEL_ID>.prompt.md, <PANEL_ID>.png
  07_clips/timing.json, clip_plan.json, sound_plan.md, placement.json, route.json
           <CLIP_ID>/refs_direct.json            (direct-H3 clips)
  08_blender/blender_brief.md, master.blend, animatic.mp4, animatic_color.mp4, cut_list.json,
             clips/<CLIP_ID>_guide.mp4, <CLIP_ID>_guide_color.mp4, <CLIP_ID>_first_frame_blender.png
  09_first_frames/<CLIP_ID>/source.png, first_frame.src.md, first_frame.prompt.md (+ .trace.json), first_frame.png
  10_takes/<CLIP_ID>/refs.json (Blender clips), h3.src.md, h3.prompt.txt (+ .trace.json),
           review/<TAKE_ID>/  approved/<TAKE_ID>/  discarded/<TAKE_ID>/
  11_edit/edit.json, locked_cut.mp4, cue_sheet.json
  12_audio/dialogue/ sfx/ ambience/ music/  audio_post.json, mix.wav, final.mp4
  <step folder>/rev/<NNN>/   frozen copy of each approved revision of that step
```

There is no `06_*` folder. Step 6 fills the image slots inside `04_bible/` and `05_storyboard/`.

**Steps and folders.** Approvals name the step number (`01`–`12`). Folder numbers are not step numbers:

| Step | Name | Writes to |
| --- | --- | --- |
| 01 | Brief and direction | `00_brief/`, `01_direction/` |
| 02 | Screenplay | `02_screenplay/` |
| 03 | Text shot board | `03_shotboard/` |
| 04 | Character and world build | `04_bible/` |
| 05 | Storyboard | `05_storyboard/` |
| 06 | Fill the slots | `04_bible/*/selected.json`, `05_storyboard/*.png` |
| 07 | Clips and route | `07_clips/` |
| 08 | Blender guide (Blender-route clips) | `08_blender/` |
| 09 | First frames | `09_first_frames/<CLIP_ID>/` |
| 10 | H3 takes | `10_takes/<CLIP_ID>/` |
| 11 | Stitch and lock | `11_edit/` |
| 12 | Audio post | `12_audio/` |

Video first (plan revision 6): H3 makes each take's dialogue and effects; nothing is recorded before it. Productions started before revision 6 may still have `route.json` at the root and `09_clips/`; `scripts/migrate_rev6.py` moves them.

## 2. Stable IDs

IDs never change once written, even when the thing they name is rewritten. A rewrite is a new revision of the same ID.

| Thing | Pattern | Example |
| --- | --- | --- |
| Story beat (from the brief) | `B` + two digits | `B03` |
| Scene | `SC` + two digits | `SC01` |
| Shot | `S` + two digits | `S03` |
| Storyboard panel | `P` + three digits | `P005` |
| Clip (H3 generation unit) | `C` + two digits | `C02` |
| Take | `T` + three digits, per clip | `T001` |
| Character sheet | `CHR_` + name | `CHR_lion` |
| Prop sheet | `PRP_` + name | `PRP_acorn` |
| Location sheet | `SET_` + name | `SET_forest_clearing` |
| Speaker in dialogue and H3 prompts | `S` + digit in parentheses | `(S1)` |
| Dialogue line | `L` + three digits | `L001` |
| Sound cue | `Q` + three digits | `Q004` |

Line and hard-sync cue IDs are given in the screenplay (Step 2), written after the speaker or the action as `` `L001` `` or `` `Q003` ``, so a changed line can be traced from the first draft to every clip that carries it. Soft cues (ambience, music) get their IDs at Step 3.

Shot IDs are numbered in edit order when the shot board is first approved. A shot inserted later takes the next free number; order lives in `shotboard.json`, not in the number.

## 3. Revisions

- **Working files** live in the step folder and can be edited freely until approved.
- **Approved revisions** are frozen by the approval script into the revision directory for that step and item, with three-digit numbers starting at `001`. A frozen revision is never edited.
- Most steps use `<folder>/rev/<NNN>/`. Step 06 stores sheet selections in their sheet folder’s revision directory and panel images in `05_storyboard/<PANEL_ID>/rev/<NNN>/` (`05_storyboard/panels/rev/<NNN>/` for a panel batch).
- Step 07 per-clip approvals (direct clips) use `07_clips/<CLIP_ID>/rev/<NNN>/`; the step-level approval uses `07_clips/rev/<NNN>/`.
- Step 09 uses `09_first_frames/<CLIP_ID>/rev/<NNN>/`.
- Step 10 freezes the clip record (`refs.json`, prompt) in `10_takes/<CLIP_ID>/rev/<NNN>/` and each take, approved or rejected, in `10_takes/<CLIP_ID>/<TAKE_ID>/rev/<NNN>/`. Working takes stay under `review/`, `approved/` or `discarded/`.
- **Later steps read approved revisions only**, by their `rev/<NNN>/` path, never a working file.
- `state.json` names the latest approved revision of every step.

## 4. Paths

- Every path inside a production is **relative to the production folder** and uses `/`.
- No path climbs out with `../`. No absolute paths.
- Tool locations (Blender, FFmpeg, ComfyUI, HyperFrames) come from `vibe2/config/local.json`, never from a production file.
- Blender libraries, textures, caches and VSE media are stored inside the production and linked relatively.

## 5. Slots, candidates and selection

- **A slot** is a file named in a prompt file that does not exist yet. A missing file is an empty slot.
- **A candidate** is any image placed for a slot: generated by an agent or dropped in by the owner. Candidates for a sheet go in its `candidates/` folder; a single file dropped at the slot's own path is also a candidate.
- **A selection** happens only when the owner chooses a candidate in chat. The agent records it with `approve.py select`, which writes `selected.json` with the file's path and SHA-256 hash.
- **Replacing an image with the same filename** changes its hash. The agent flags only the panels, first frames and takes that cited the old hash.

A storyboard panel may cite a sheet by stable ID before the sheet is selected. Step 6 resolves the ID to the selected file.

## 6. Order of authority for timing

| Step | Owns | Later steps must |
| --- | --- | --- |
| 3 Shot board | The proposed edit: shots, order, intended lengths | Treat its lengths as proposals |
| 7 Sound | The approved timing revision (`timing.json`): exact frame ranges per shot, line and cue frames | Build against it |
| 8 Blender | The approved cut list (`cut_list.json`) | Report any cut it had to move, for owner review |
| 9 Clips | Clip grouping and the four durations in `refs.json` | Read the approved Blender cut list only |

All frame numbers are integers at 24 fps. Master frames count from 0 at the first frame of the film. Shot-local and clip-local frames count from 0 at the first frame of that shot or clip.

## 7. The four durations of a clip

| Field | Meaning |
| --- | --- |
| `editorial_frames` | What the final edit keeps |
| `request_frames` | What the local H3 compiler produces: the requested length rounded up to the next `17n+5` frame count |
| `reference_frames` | Length of the padded Blender clip sent as `<Video 1>`; equal to `request_frames` |
| `decoded_frames` | Length of the take as actually decoded; measured, never assumed |

A padded clip can be at most **345 frames** (14.375 s). Padding adds 0 to 16 frames of rendered outgoing action, never the first frames of the next shot.

## 8. What a change reopens

Before the owner commits to a change, the agent lists everything it affects. Untouched approved work is reused.

| Change | Reopens |
| --- | --- |
| A line of dialogue | Its voice take, `timing.json`, the Blender shot, the clip and its takes |
| A camera or framing | Its panel, the Blender shot, the clip and its takes |
| A shot's length | `timing.json`, the Blender cut list, every clip it belongs to |
| A selected sheet image | Every panel, first frame and take that cited the old hash |
| A profile version | Nothing silently: produces a proposal against approved work |

## 9. Example data

Any file that is example data says so on its first line (Markdown) or in an `"example": true` field (JSON). Files sent verbatim to a tool, such as `h3.prompt.txt`, carry no banner, because the banner would be sent too; the folder's README marks them. Agents never treat example data as an approved production.

## 10. Where productions live

- A production can sit anywhere. **The path the owner gives always wins.**
- When the owner starts a new film without naming a place, it goes in `<productions_root>/<slug>`, where `productions_root` comes from `config/local.json`. The slug is lowercase, words joined by `-` (for example `lion-and-mouse`).
- New productions are created with `scripts/new_production.py`, never by copying folders by hand. A production seeded from an example starts as real work: the script removes the example banners and flags, and no approval is carried over.

## 11. Host and model names in the log

Every decision records where and by which model the draft was made, so drafts from different hosts can be compared (decision D6). Use these exact values:

| `host` | For |
| --- | --- |
| `claude-code` | Claude Code, in the terminal or the desktop app's Code tab |
| `claude-desktop` | Claude Desktop chat |
| `codex` | Codex, in any of its apps |
| `antigravity` | Antigravity |
| `other` | anything else; say which in the owner note |

`model` is the model name as the host shows it, followed by the reasoning effort in parentheses when the host shows one: `Claude Opus 5.5 (medium)`, `Sol (high)`.


<!-- EXAMPLE DATA: hand-written reference for Vibe2 build step 1. Not an approved production. -->

# Lion & Mouse · reference example (shot S03)

This folder is the hand-written example every later build step follows. It traces one shot, **S03 · The lion catches the mouse**, through every step by stable IDs. The other shots appear only in outline, so the cuts around S03 have context.

Everything here is example data. No image, audio, Blender or video file exists yet: those are empty slots.

## The S03 thread, step by step

| Step | File | Linked by |
| --- | --- | --- |
| 0 Brief | `00_brief/brief.md` | — |
| 1 Direction | `01_direction/direction.json` | override `OV01` applies to `S03` |
| 2 Screenplay | `02_screenplay/screenplay.md` | scene `SC01`, its scene intention; lines `L001`, `L002` and the hard cue `Q003` tagged where they occur |
| 3 Shot board | `03_shotboard/shotboard.json`, `shotboard.md` | shot `S03`; lines `L001`; cues `Q001–Q003`; panels `P004–P006`; clip `C02` |
| 4 Bible | `04_bible/character/CHR_lion/`, `CHR_mouse/`, `location/SET_forest_clearing/` | sheet IDs cited by the panels and the first frame |
| 5 Storyboard | `05_storyboard/P004–P006.prompt.md` | shot `S03` frames 0, 44, 80 |
| 7 Clips and route | `07_clips/timing.json`, `clip_plan.json` | `S03` master 240–359; `L001` 303–345; `Q003` on 284; clip `C02` 120 → 124 frames |
| 8 Blender | `08_blender/blender_brief.md`, `cut_list.json` | camera `CAM_S03`; 4 tail frames |
| 9 First frame | `09_first_frames/C02/first_frame.prompt.md` | its slot `first_frame.png` stays empty |
| 10 Takes | `10_takes/C02/refs.json`, `h3.prompt.txt`, `discarded/T001/` | 120 editorial, 124 request and reference frames; a rejected take with its reason, prompt and seed |

Step 6 has no folder of its own; it fills the slots in steps 4 and 5. Steps 11 and 12 have no example files yet.

## Files sent verbatim to a tool

`10_takes/C02/h3.prompt.txt` and the copy in `10_takes/C02/discarded/T001/` carry no example banner, because their whole text would be sent to H3. They are example data like everything in this folder. The section syntax is confirmed against the extracted H3 reference grammar at build step 5.

## Frame arithmetic (24 fps)

| Clip | Shots | Editorial | Compiled (`17n+5`) | Tail pad |
| --- | --- | --- | --- | --- |
| C01 | S01, S02 | 240 | 243 | 3 |
| C02 | S03 | 120 | 124 | 4 |
| C03 | S04, S05 | 144 | 158 | 14 |

S03 shot-local frame *f* is master frame 240 + *f*. Contact: local 44 = master 284 = 1.83 s into the clip. The film is 504 frames (21 s).

## Approval replay (acceptance test for `approve.py` and `build_log.py`)

There is deliberately no `state.json`, `log/` or `rev/` here: they are never hand-written. Sol's acceptance test copies this folder to a temporary location and replays these owner decisions with `scripts/approve.py`, then builds the log:

1. `approve --step 01` → `00_brief/brief.md`, `01_direction/direction.json`
2. `approve --step 02` → `02_screenplay/screenplay.md`
3. `approve --step 03` → `03_shotboard/shotboard.json`, `shotboard.md`
4. `approve --step 04` → the three `prompt.md` files (no selection yet)
5. `approve --step 05` → `05_storyboard/P004–P006.prompt.md`
6. `approve --step 07` → `07_clips/timing.json`, `clip_plan.json`
7. `approve --step 08` → `08_blender/blender_brief.md`, `cut_list.json`
8. `approve --step 09 --item C02` → `09_first_frames/C02/first_frame.prompt.md`
9. `approve --step 10 --item C02` → `10_takes/C02/refs.json`, `h3.prompt.txt`
10. `job --item C02/T001 --provider h3-local --job-id EXAMPLE-0001 --status finished --request 10_takes/C02/discarded/T001/h3.prompt.txt`
11. `reject --step 10 --item C02/T001 --reason 10_takes/C02/discarded/T001/reason.md`
12. Repeat decision 4 unchanged → must add nothing (idempotence).
13. Approve step 03 again with `--expect-prior 000` → must be refused, naming revision 001 as the latest.

Expected: `state.json` shows steps 01–05, 07 and 08 approved, step 06 open with six empty slots (three sheets, three panels), step 09 open with the C02 first-frame slot, step 10's clip record C02 approved, no pending job, and `movie_log.html` shows S03 with its panels' prompts, timing, clip record and the discarded take.

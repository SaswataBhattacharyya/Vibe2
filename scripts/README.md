# Scripts

Small helpers the agent calls. Python 3.10+ standard library only; FFmpeg from `config/local.json` where media is read or written. None of them generates media.

| Script | Step | What it does |
| --- | --- | --- |
| `new_production.py` | 01 | Creates a production folder |
| `approve.py` | all | Records owner decisions, freezes revisions, rebuilds `state.json`, `movie_log.html` and `studio.html` |
| `profile.py` | 01 | Lists and resolves type, style and look profiles |
| `impact.py` | all | Lists what a change would make stale |
| `check_slots.py` | 06 | Empty, unselected or changed image slots |
| `timing.py` | 07–08 | Timing lock with estimated line slots (draft, check), Blender cut-list check |
| `route.py` | 07 | Blender guide or direct H3, per production and per clip (`07_clips/route.json`) |
| `clips.py` | 07, 08, 10 | Clip plan (17n + 5), direct-H3 picture draft, Blender guide frame check, Blender clip record, frame counts |
| `takes.py` | 10 | Files H3 takes for review, checks their length, moves them to approved or discarded |
| `edit.py` | 11 | Trims takes to editorial length and joins them with H3's sound into the locked cut |
| `cue_sheet.py` | 11 | Every cut, line and effect of the locked cut at its master frame |
| `audio_post.py` | 12 | Keeps, mutes or levels H3's sound, lays music, effects and dubs, renders the final film |
| `build_log.py` | all | Static `movie_log.html` |
| `build_studio.py` | all | `studio.html`, the Vibe2 Studio reader |
| `studio.py` | all | Serves Vibe2 Studio on 127.0.0.1 with the route switch |
| `check_relocation.py` | — | Checks Vibe2 runs from an isolated copy |

Specs for the earlier scripts are in `core/specs/`.

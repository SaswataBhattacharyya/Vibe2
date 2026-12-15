# Scripts

Small helpers the agent calls. Python 3.10+ standard library only; FFmpeg from `config/local.json` where media is read or written. None of them generates media.

| Script | Step | What it does |
| --- | --- | --- |
| `new_production.py` | 01 | Creates a production folder |
| `approve.py` | all | Records owner decisions, freezes revisions, rebuilds `state.json`, `movie_log.html` and `studio.html` |
| `profile.py` | 01 | Lists and resolves type, style and look profiles |
| `impact.py` | all | Lists what a change would make stale |
| `check_slots.py` | 06 | Empty, unselected or changed image slots |
| `timing.py` | 07–08 | Timing lock (draft, check), radio-play mix when stems exist, Blender cut-list check |
| `route.py` | after 06 | Blender guide or direct H3, per production and per clip |
| `clips.py` | 09 | Clip lengths (17n + 5), direct-H3 picture draft, Blender clip export, frame counts |
| `takes.py` | 11 | Files H3 takes for review, checks their length, moves them to approved or discarded |
| `edit.py` | 12 | Trims takes to editorial length, joins them with H3's sound, lays the music |
| `build_log.py` | all | Static `movie_log.html` |
| `build_studio.py` | all | `studio.html`, the Vibe2 Studio reader |
| `studio.py` | all | Serves Vibe2 Studio on 127.0.0.1 with the route switch |
| `check_relocation.py` | — | Checks Vibe2 runs from an isolated copy |

Specs for the earlier scripts are in `core/specs/`.

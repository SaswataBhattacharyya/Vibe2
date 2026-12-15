# Blender brief · {Title}

**Builds against:** `07_audio/rev/{NNN}/timing.json` · `03_shotboard/rev/{NNN}/shotboard.json` · `05_storyboard/rev/{NNN}/` · selected sheets in `04_bible/`
**Render:** 24 fps, {16:9}, {resolution} (the H3 output's). Overlays, gizmos and text hidden.
**Versions:** gray (all proxies neutral gray) and color-coded ({character} {color}, …; set neutral).
**Sound:** none in Blender (H3 makes it). Markers at the master frame of every line and hard cue, named by ID, from `07_audio/rev/{NNN}/timing.json`.

## Scene scale and fixed landmarks

| Object | Proxy | Size | Position (fixed for the whole scene) |
| --- | --- | --- | --- |
| {landmark} | {primitive} | {m} | {where} |

## Proxies

| Actor | Sheet | Parts (articulated) | Size | Color |
| --- | --- | --- | --- | --- |
| `{actor}` | {CHR_…} | {parts} | {m} | {color} |

## {S01} · {title}

**Master frames {a}–{b}** (shot-local 0–{n}){, plus {t} tail frames for clip {C01}}.

### Intent

{Two or three sentences from the shot board: what the audience must read, and when.}

### Camera `CAM_{S01}`

- {lens} mm, 36 mm sensor. Height {h} above the ground. {Level / tilt}.
- **Framing at local 0:** {composition}. Distance to {subject}: **{d} m**.
- **{Move}, local {a} → {b}:** {subject} grows **{g} %**, so the distance goes {d} → d / (1 + g/100) = **{d2} m** ({travel} m along the lens axis). {Easing}.

### Blocking (shot-local frames)

| Frame | {Actor 1} | {Actor 2} |
| --- | --- | --- |
| 0 | {…} | {…} |

### Contact and occlusion

- {Frame}: {what touches what; what must stay visible}.

### Sound sync to check

| Master frame | Shot-local | Event |
| --- | --- | --- |
| {f} | {l} | {line or cue, and what is on screen} |

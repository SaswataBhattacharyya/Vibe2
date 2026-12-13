# Spec · `scripts/build_log.py` (static movie log)

Builds `movie_log.html` in the production folder. Called by `approve.py rebuild`; can also be run alone:

```text
python3 scripts/build_log.py <production>
```

## Hard rules

- **One self-contained file.** Inline CSS and JS. No CDN, no fonts from the web, no network requests.
- **Opens from `file://`** in Chromium and Firefox with no console errors, from wherever the production folder has been moved.
- **Read-only.** No buttons that change anything. Decisions stay in the desktop chat.
- **Data embedded** as one `<script type="application/json" id="vibe2-data">` block built from `state.json`, the logs and the step files. Escape `</` in the JSON.
- **Media by relative link** (`<video src="09_clips/C02/clip.mp4">`). A missing file shows as an empty slot, not an error.
- **Approved revisions only** for content, from `rev/<NNN>/`. Working files are not shown, except slots and candidates, which are labelled as such.
- **Example data** gets a visible "Example data" banner.

## Page layout (step 1 scope)

1. **Header.** Production name, type · style · look with versions, next step, open question, pending jobs.
2. **Steps strip.** Steps 01–12 with status (`not started`, `open`, `approved rev N`, `stale`). Each links to its section.
3. **Shot list.** Shots in edit order with length, clip, and status.
4. **Shot view** (one per shot; only S03 is complete in the example):
   - scene intention for the shot's scene,
   - purpose, what the cut reveals, why it ends,
   - framing, camera, blocking table, light,
   - dialogue lines and cues with master and shot-local frames,
   - storyboard panels (image or empty slot, with the prompt text expandable),
   - linked sheets (image or slot),
   - the clip record: the four durations, cut offsets, references with labels and retention,
   - takes: approved and discarded, each with its reason and seed; video players when files exist,
   - who approved which revision, when, in which host.
5. **Approval history.** The approvals log as a table, newest first.

Audio-only and picture-only playback, guide-versus-render comparison and the cue timeline are build step 6. Leave room for them; do not build them now.

## Tests

Build the log for the replayed example; parse the HTML; check the embedded JSON round-trips, that every `src`/`href` is relative and stays inside the production, and that S03's blocking table has six rows. Open it headless from `file://` and assert no console errors.

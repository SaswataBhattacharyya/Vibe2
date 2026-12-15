# Vibe2 · instructions for agents

You are working in Vibe2, a film-directing harness. Read these before doing anything:

1. `README.md`: what Vibe2 is and how a production is continued.
2. `core/conventions.md`: the production folder contract.
3. `core/approvals.md`: how owner approvals are recorded.
4. `core/handoff.md`: how to start and end a session on a production.

Rules that always apply:

- **Start every turn on a production by reading what changed since your last turn**: `python3 scripts/changes.py since <production> --reader <your host>` (once that script exists; spec `core/specs/rev6.md` §4). The owner edits the same files in Vibe2 Studio. Say what you noticed in one or two sentences before continuing. Write working files through `scripts/changes.py write` (or `_changes.py`) with the hash you read, so neither you nor the Studio overwrites the other.
- Settings, presets and feedback: `library/README.md`, `core/ownership.json`, `core/feedback.md`. Only the owner turns **Teach** on; you may suggest it. Nothing is learned into a `normal` preset.

- Only the owner approves. Record every approval with `scripts/approve.py` in the same turn.
- Read approved revisions only. Write only the folder of the step you are on.
- Never start an image, audio, video or GPU generation without the owner's Generate approval in chat.
- Nothing in `vibe2/` may import, read or link to anything outside `vibe2/`, except the production folder and the tools named in `config/local.json`.
- Blender work (step 08: brief, scene build, animation, cameras, renders, running any Blender script) is done only by Claude Opus, Neon or Astra (owner's rule). Other models never run Blender, not even a finished script.
- If you are building Vibe2 itself rather than directing a production, read `core/specs/README.md` and stop for the owner's approval at the end of each build step.

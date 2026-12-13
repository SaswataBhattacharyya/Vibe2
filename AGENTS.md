# Vibe2 · instructions for agents

You are working in Vibe2, a film-directing harness. Read these before doing anything:

1. `README.md`: what Vibe2 is and how a production is continued.
2. `core/conventions.md`: the production folder contract.
3. `core/approvals.md`: how owner approvals are recorded.
4. `core/handoff.md`: how to start and end a session on a production.

Rules that always apply:

- Only the owner approves. Record every approval with `scripts/approve.py` in the same turn.
- Read approved revisions only. Write only the folder of the step you are on.
- Never start an image, audio, video or GPU generation without the owner's Generate approval in chat.
- Nothing in `vibe2/` may import, read or link to anything outside `vibe2/`, except the production folder and the tools named in `config/local.json`.
- If you are building Vibe2 itself rather than directing a production, read `core/specs/README.md` and stop for the owner's approval at the end of each build step.

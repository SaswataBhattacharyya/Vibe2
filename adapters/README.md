# Adapters

Thin calls from Vibe2 to the owner's tested tools: Blender MCP, image generators, audio tools, H3 Ref2VA (local ComfyUI) and HyperFrames. Each adapter reads its tool location from `config/local.json` and nothing else from the machine.

No adapter exists yet. The H3 adapter is written at build step 5; it copies the request-building logic Vibe2 needs into this folder with its tests and license notice, rather than importing it from the parent checkout.

Rules for every adapter:

- Record the provider job ID with `scripts/approve.py job` before waiting on a job.
- Never start a paid or GPU generation without the owner's Generate approval in chat.
- Return files into the production folder at the path the stage names.

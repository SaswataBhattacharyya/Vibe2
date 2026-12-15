# Vibe2 MCP server · build prompts (2026-12-15)

Spec: `core/specs/mcp.md`. Neon builds, then Astra checks and fixes and pushes the final branch. Claude merges it.

---

## Prompt 1 · Neon (Antigravity) · build

```
Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, then create branch antigravity/mcp from the latest origin/claude/build-step-4.

Build the optional Vibe2 MCP server exactly as core/specs/mcp.md describes: scripts/mcp_server.py (Python standard library only, stdio JSON-RPC, a thin wrapper that calls the existing script functions), tests/test_mcp_server.py, a `mcp` command in vibe2.sh that prints host setup snippets with this machine's path, and an "Optional: MCP server" section in README.md. Check the current MCP specification (protocol version, initialize, tools, elicitation) and each host's current config format before coding.

Keep these rules: approvals, Teach, route and settings changes and learn decisions stay owner-gated as spec §3 says (elicitation first, otherwise the owner's quoted words); host "studio" is refused; no tool starts image, audio, video or GPU generation, runs Blender, or deletes anything; nothing in the core imports the server; nothing in vibe2/ reads outside it. Do not change record schemas or existing script behaviour unless the spec needs it; list any such change in your report.

Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push antigravity/mcp, and report what you built, what you tested, and anything you could not do.
```

---

## Prompt 2 · Astra (Codex) · check and fix

```
This is a check-and-fix pass, not review only. Work in your own git worktree of the vibe2 repo (never switch branches in the owner's vibe2 checkout). Fetch, create branch codex/mcp-final from origin/antigravity/mcp.

1. Check Neon's MCP server against core/specs/mcp.md. Drive it over real stdio as a client would: initialize, tools/list, a fresh production through step 03 with elicitation, malformed messages, refusals.
2. Try to break the owner gate: approve or Teach without the owner's words, with elicitation declined, with host "studio", through another tool, or by writing log/ or state.json via vibe2_write. Confirm no tool can start generation, run Blender, or delete.
3. Fix every P0/P1 problem yourself, in any file, with a regression test for each. List P2 items as follow-ups; do not fix them.
4. Run python3 -m unittest discover -q tests and python3 scripts/check_relocation.py until both pass. Commit, push codex/mcp-final, and report what you fixed (with tests), the P2 follow-ups, and whether it is ready for main.
```

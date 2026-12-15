# Vibe2 MCP server (optional) · spec

**Goal.** An optional MCP server so chat hosts (Claude Desktop, Codex, Antigravity, any MCP client) can run a Vibe2 production with typed tools instead of shell commands. It is a **thin wrapper over the existing scripts**: every tool calls the same functions the CLIs call, so the rules, refusals, locks and logs stay in one place. Vibe2 works exactly as today without it.

**Built once:** Neon builds it (prompt 1 in `mcp_prompts.md`), Astra checks and fixes it and pushes the final branch (prompt 2). No review-only round.

## 1. Shape

| Item | Decision |
| --- | --- |
| File | `scripts/mcp_server.py` (one file, plus `tests/test_mcp_server.py`) |
| Transport | stdio, JSON-RPC 2.0, newline-delimited, as the MCP spec defines |
| Dependencies | **Python standard library only.** No MCP SDK, no pip install. Nothing in the core imports it. |
| Protocol | Implement `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`, and `elicitation/create` (server → client). Negotiate the protocol version the client offers when it is one the server supports; check the current MCP specification for the version strings and message shapes before coding, and record which version was implemented in the file header. |
| Start | `python3 scripts/mcp_server.py [--productions <folder>]`; default folder is `productions_root` from `config/local.json` |
| Output | Tool results are JSON text (the same JSON the CLIs print). A `Refusal` becomes a tool result with `isError: true` and the refusal text, never a crash. stdout carries only protocol messages; logs go to stderr. |
| Relocation | It must pass `check_relocation.py`: no absolute paths, nothing outside `vibe2/`. |

## 2. Tools

Every tool takes `production` (a folder path, or a slug under the productions folder) unless noted. Paths inside a production are production-relative and go through `_production.safe`.

| Tool | Calls | Notes |
| --- | --- | --- |
| `vibe2_productions` | the Studio's recent list + productions folder | no `production` argument; returns path, name, slug, next step |
| `vibe2_new_production` | `new_production.create` | slug, optional name and presets |
| `vibe2_status` | `approve.py rebuild` then read `state.json` | next step, open question, empty slots, stale items, pending jobs |
| `vibe2_read` | read a file + `changes peek` | returns text and its hash (for a later write) |
| `vibe2_write` | `changes write` | needs the hash read earlier; a stale hash is refused (same conflict rule as the Studio) |
| `vibe2_changes` | `changes since` | |
| `vibe2_route_show` / `vibe2_route_set` | `route.py show` / `set` | `set` needs the owner's words (see §3) |
| `vibe2_settings` | `settings.py list/show/impact/stale` | read-only; `apply`/`pin`/`fork`/`recover` need the owner's words |
| `vibe2_trace` | `trace.py build/explain/cites/untraced` | |
| `vibe2_feedback_add` | `feedback.add` | |
| `vibe2_teach` | `feedback.teach` | owner-gated (§3) |
| `vibe2_learn` | `learn.py pending/draft/fixture` | `decide` is owner-gated |
| `vibe2_ask` | `approve.py ask` | records the open question for the owner |
| `vibe2_job` | `approve.py job` | records a job the owner started; never starts one |
| `vibe2_takes` | `takes.py list/file`, `clips`, `timing draft`, `cue_sheet export`, `edit assemble --preview`, `audio_post mix --preview` | official (non-preview) assembly is allowed only as the CLIs allow it |
| `vibe2_approve` | `approve.py approve/select/reject/reopen` | owner-gated (§3) |

Not included, on purpose: anything that **starts generation** (image, audio, video, H3, ComfyUI, GPU work), anything that runs **Blender**, and any delete. Those stay with the owner's Generate click and the existing adapters.

## 3. Owner gate (approvals, Teach, route and settings changes, learn decisions)

The MCP must not make it easier for an agent to act as the owner than the CLI already is, and should make it harder.

1. **Ask the human through the client when it can.** If the client declared the `elicitation` capability at `initialize`, an owner-gated tool sends `elicitation/create` with a plain summary ("Approve step 03 with files …?") and a single required field for the owner's words. Only `action: "accept"` with non-empty words proceeds; `decline`/`cancel` returns a refusal. The words the human typed become `owner_note`.
2. **Without elicitation**, the tool requires `owner_note`: the owner's own words from the chat, quoted exactly, as the CLI requires today. The tool description must say that an agent never writes these words itself.
3. **Identity.** `host` must be a real agent host (`require_agent_host`): `studio` is refused, and the server never passes `trusted_studio=True`. `model` is required and non-empty. Each record notes `via: mcp` and whether the words came from elicitation or from `owner_note`, if the record schemas allow an extra field; otherwise add it to the note text. Do not change record schemas without saying so in the report.
4. The scripts keep every existing check (locks, settings transaction, stale inputs, traces, routes). The MCP adds no bypass.

## 4. Setup notes (go in the README, under "Optional: MCP server")

- **Claude Desktop:** `claude_desktop_config.json` → `"mcpServers": {"vibe2": {"command": "python3", "args": ["<vibe2>/scripts/mcp_server.py"]}}`
- **Claude Code:** `claude mcp add vibe2 -- python3 <vibe2>/scripts/mcp_server.py`
- **Codex:** `~/.codex/config.toml` → `[mcp_servers.vibe2]` with `command = "python3"` and `args = ["<vibe2>/scripts/mcp_server.py"]`
- **Antigravity:** its MCP settings, same command and args.
- `./vibe2.sh mcp` prints these snippets with this machine's real path filled in (add that command to `vibe2.sh`; it changes no host config itself).

Check each host's current configuration format before writing the notes; formats change.

## 5. Acceptance

- `tests/test_mcp_server.py` drives the server over real stdio pipes: initialize → tools/list → tool calls on a fresh production made by `new_production.create`, through approving steps 01–03 with elicitation answered by the test client.
- Owner gate: approve with no elicitation and no `owner_note` is refused; with elicitation declined is refused; `host: studio` is refused; Teach and route set follow the same rules.
- A refusal is an `isError` result and the server keeps running; a malformed message gets a JSON-RPC error.
- `vibe2_write` with a stale hash is refused.
- No tool can start generation or run Blender (assert the tool list).
- Full suite and `check_relocation.py` pass.

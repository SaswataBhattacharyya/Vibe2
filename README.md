# Vibe2

Vibe2 is a film director that runs inside your agent (Codex, Claude Desktop or Antigravity). It takes a story through twelve approved steps, from brief to final film. It writes the prompts and instructions your existing tools need: image generators, Blender, the audio tools, H3 Ref2VA and HyperFrames. Every approved step is saved in a production folder, so any agent in any host can continue from where the last one stopped.

This folder is self-contained. It can be moved anywhere. Nothing in it reads or imports files from outside `vibe2/`, apart from the production folders you point it at and the tools listed in your local config.

## Status

Build step 2 (cross-host transition) of six. The stage packs and profiles are placeholders until their build step. See [the build status](#build-status) below.

## Install and start (one step)

Clone the repo, then run one file. It checks this computer, installs only what is missing (asking before each install and before any `sudo`), writes `config/local.json`, and opens the Studio in your browser.

**Linux, macOS, or Windows inside WSL**

```bash
./vibe2.sh
```

**Windows:** double-click `vibe2.bat`. Vibe2 runs inside WSL on Windows, because its scripts use Linux-style file locks. If WSL is missing, `vibe2.bat` offers to install it (with your yes; this needs administrator rights and usually a restart), then runs `vibe2.sh` inside it. The Studio still opens in your normal Windows browser.

| Command | What it does |
| --- | --- |
| `./vibe2.sh` | Set up anything missing, then start the Studio |
| `./vibe2.sh check` | Report what is present and missing; changes nothing |
| `./vibe2.sh setup` | Install only what is missing, asking first |
| `./vibe2.sh start [production]` | Start the Studio; with no folder given, pick a recent production or create a new one |
| `./vibe2.sh icon` | Add **Vibe2 Studio** to the app menu (Linux) or the Desktop (macOS); `vibe2.bat icon` on Windows |
| `./vibe2.sh mcp` | Print optional MCP server setup snippets for Claude Desktop, Claude Code, Codex, and Antigravity (changes no host config) |
| add `--yes` | Accept every install question, for scripted setups |

What it checks and installs:

| Need | Why | If missing |
| --- | --- | --- |
| Python 3.10 or newer | Vibe2 itself | Installed with your package manager (apt, dnf, pacman, zypper, apk, or Homebrew). If your system Python is older, it is **not** replaced: setup offers a separate Python 3.12 in your home folder with `uv` (no sudo) |
| FFmpeg and ffprobe | Timing, the locked cut and the audio mix (steps 07, 11, 12) | Installed with your package manager |
| A way to open the browser | Opening the Studio | Optional: `xdg-utils` on Linux; otherwise open the printed address yourself |

What it does **not** need: Node/npm, pip packages or a virtual environment. Vibe2 uses only Python's standard library, so nothing is installed into any Python. The tools for the later steps (Blender, ComfyUI/H3, image and audio tools) are set up separately; add their paths to `config/local.json` when you reach those steps.

It never upgrades, removes or replaces anything you already have (`apt-get install --no-upgrade`, `pacman --needed`). It writes only inside this folder, `~/.config/vibe2/`, the productions folder you choose (default `~/Vibe2/productions`), and your app menu or desktop when you run `icon`.

## Point a host at this folder

1. Open this folder (or its parent) in your agent host.
2. Tell the agent: *"Read `vibe2/AGENTS.md`, then continue the production at `<path to production folder>`."*
3. The agent reads the production's `state.json`, finds the last approved step, and opens the stage pack for the next step under `stages/`.

Agents need no server: they call the scripts in `scripts/` and the tools named in your config. The Studio is the only server, and it is optional.

## Optional: MCP server

If you prefer typed MCP tools over shell commands, Vibe2 includes an optional stdio JSON-RPC MCP server (`scripts/mcp_server.py`, Python standard library only). It is a thin wrapper over the existing scripts: approvals, Teach, route/settings changes, and learn decisions stay owner-gated (via MCP elicitation when the host supports it, or the owner's verbatim words otherwise), and no tool starts generation, runs Blender, or deletes files. Vibe2 works identically without it.

Run `./vibe2.sh mcp` to print these snippets with this machine's real path filled in (it edits no host configuration itself):

- **Claude Desktop** (`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS, `%APPDATA%\Claude\claude_desktop_config.json` on Windows):

  ```json
  {
    "mcpServers": {
      "vibe2": {
        "command": "python3",
        "args": ["<vibe2>/scripts/mcp_server.py"]
      }
    }
  }
  ```

- **Claude Code:**

  ```bash
  claude mcp add vibe2 -- python3 <vibe2>/scripts/mcp_server.py
  ```

- **Codex** (`~/.codex/config.toml`, or `codex mcp add vibe2 -- python3 <vibe2>/scripts/mcp_server.py`):

  ```toml
  [mcp_servers.vibe2]
  command = "python3"
  args = ["<vibe2>/scripts/mcp_server.py"]
  ```

- **Antigravity** (`~/.gemini/config/mcp_config.json`):

  ```json
  {
    "mcpServers": {
      "vibe2": {
        "command": "python3",
        "args": ["<vibe2>/scripts/mcp_server.py"]
      }
    }
  }
  ```

Pass `--productions <folder>` after `mcp_server.py` if you want to override `productions_root` from `config/local.json`.

## Fill in the local config

Copy `config/local.example.json` to `config/local.json` and set the paths and endpoints for the tools on this machine. `local.json` is never committed. Secrets such as API keys stay in environment variables; the config names the variable, never the value.

*(`local.example.json` is written by Sol at build step 1; see `core/specs/local_config.md`.)*

## Continue a production

A production is a folder (for example `productions/lion-and-mouse/`) laid out as in `core/conventions.md`. It holds only paths relative to itself, so it can be moved or shared with its media.

- `state.json` says which step is next and what question is open.
- `log/approvals.jsonl` is the history of every approval.
- `movie_log.html` is a read-only page you can open in a browser to see every approved step.
- `studio.html` is **Vibe2 Studio**: the same production as a colourful, slide-style reader (story beats, screenplay, one slide per shot with its panels, storyboard, cast, clips with their videos). Open it directly to read, or run it live to switch how clips are made:

  ```bash
  ./vibe2.sh start <production>
  # or directly: python3 scripts/studio.py <production> [--port 8765 | --port 0] [--open]
  ```

  Live, the Clips page has a switch per clip: **Blender guide** (gray-box animation, then first frame, then H3) or **Direct H3** (H3 straight from the storyboard and sheets, with the pictures the director proposes and you confirm). It listens on this computer only.

Approvals are always given by the owner in chat. The agent records them with `scripts/approve.py`.

## Folder map

```text
vibe2/
  README.md            this file
  AGENTS.md            instructions every host reads (CLAUDE.md points to it)
  config/              local.example.json; your local.json (not committed)
  core/                conventions, approval and state rules, specs/ for the scripts
  stages/01-brief … 12-edit/   one stage pack per step
  profiles/            types, styles and looks: the director's taste
  scripts/             small helpers the agent calls
  adapters/            thin calls to Blender, image, audio, H3 and HyperFrames tools
  examples/lion-and-mouse/     the hand-written reference example (shot S03)
  trials/              run sheets for build-step trials the owner runs
```

## Who writes what

| Part | Written by |
| --- | --- |
| Stage packs, profiles, base prompts, the Lion & Mouse example, specs in `core/specs/` | Claude (directing text) |
| Scripts, schemas, config, adapters, the movie-log page, the relocation check | Sol in Codex, from the specs |
| Cross-checks of both | Neon |

## Build status

| # | Milestone | State |
| --- | --- | --- |
| 1 | Skeleton and one hand-written example | Done (merged) |
| 2 | One cross-host transition | Handoff procedure, host entry files and run sheet written; `impact.py` and `approve.py ask` pending (Sol); trial pending (owner) |
| 3 | Writing stages 1–6 | Not started |
| 4 | Sound and Blender, stages 7–8 | Not started |
| 5 | Clips, H3 and one replaced shot, stages 9–11 | Not started |
| 6 | Edit, reference-video styles and final relocation, stage 12 | Not started |

## Licenses

Vibe2 text is the owner's. Files copied from upstream projects carry their own license notice beside them and are listed in `NOTICES.md` when the first one is added.

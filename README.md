# Vibe2

Vibe2 is a film director that runs inside your agent (Codex, Claude Desktop or Antigravity). It takes a story through twelve approved steps, from brief to final film. It writes the prompts and instructions your existing tools need: image generators, Blender, the audio tools, H3 Ref2VA and HyperFrames. Every approved step is saved in a production folder, so any agent in any host can continue from where the last one stopped.

This folder is self-contained. It can be moved anywhere. Nothing in it reads or imports files from outside `vibe2/`, apart from the production folders you point it at and the tools listed in your local config.

## Status

Build step 2 (cross-host transition) of six. The stage packs and profiles are placeholders until their build step. See [the build status](#build-status) below.

## Point a host at this folder

1. Open this folder (or its parent) in your agent host.
2. Tell the agent: *"Read `vibe2/AGENTS.md`, then continue the production at `<path to production folder>`."*
3. The agent reads the production's `state.json`, finds the last approved step, and opens the stage pack for the next step under `stages/`.

There is no server to start. The agent calls the scripts in `scripts/` and the tools named in your config.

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
  python3 vibe2/scripts/studio.py <production>      # then open http://127.0.0.1:8765/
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

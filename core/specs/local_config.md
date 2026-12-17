# Spec · `config/local.example.json`

One file holds everything machine-specific. `local.json` is copied from `local.example.json` on each machine and is git-ignored. Secrets are never stored: the file names the environment variable that holds them.

## Shape

```json
{
  "_comment": "Unused tools can be null.",
  "schema_version": 1,
  "productions_root": "/absolute/path/to/productions",
  "tools": {
    "python":     { "path": "python3" },
    "ffmpeg":     { "path": "ffmpeg", "ffprobe": "ffprobe" },
    "blender":    { "path": "blender", "version": "4.x or 5.x", "mcp_server": "blender" },
    "comfyui":    { "url": "http://127.0.0.1:8188", "input_dir": "/absolute/path/ComfyUI/input", "output_dir": "/absolute/path/ComfyUI/output" },
    "h3":         { "adapter": "comfyui-local", "workflow": "/absolute/path/to/h3_r2v_workflow.json" },
    "hyperframes":{ "path": "hyperframes", "mcp_server": null },
    "image":      [ { "name": "local", "adapter": "comfyui-local" }, { "name": "gpt-image", "adapter": "openai-image", "api_key_env": "OPENAI_API_KEY" } ],
    "audio":      [ { "name": "voice", "adapter": "...", "api_key_env": null } ]
  },
  "mcp_servers": { "blender": "blender", "kdenlive": "kdenlive" },
  "models": {
    "directing": { "host": "any", "preferred": "claude-opus", "effort": "medium" },
    "implementation": { "host": "codex", "preferred": "sol" }
  },
  "gpu_guard": { "max_temp_c": 90 }
}
```

## Rules

- Every value in `local.example.json` is a placeholder that obviously needs editing; no real paths from the build machine.
- Machine-specific paths belong in `local.json`. `productions_root` is required, absolute, and must exist or be creatable. Production files use relative paths. The environment variable `VIBE2_PRODUCTIONS_ROOT`, when set, replaces it for that run (tests use it so they never list the owner's real productions).
- Scripts read it through one function (`scripts/_config.py: load_config()`), which reports every missing required key at once.
- With no tool argument, the loader checks only the required config keys and `productions_root`. Tool entries and their paths can be omitted or null. Requesting a missing tool or one with an unedited path placeholder reports `tool <name> is not configured: edit config/local.json`.
- `api_key_env` names an environment variable; the loader checks the variable is set when the tool is used, and never prints its value.

#!/usr/bin/env bash
# Vibe2: one script to set up and start the Studio on Linux, macOS or Windows (WSL).
#
#   ./vibe2.sh                 set up what is missing (asks first), then start the Studio
#   ./vibe2.sh setup           check this computer and install only what is missing
#   ./vibe2.sh check           report what is present and missing; changes nothing
#   ./vibe2.sh start [path]    start the Studio on a production (asks which, if no path)
#   ./vibe2.sh icon            add a Vibe2 icon to the app menu / desktop
#   add --yes to accept every install question (for scripted setups)
#
# Rules this script keeps: it never upgrades, removes or replaces anything you already have,
# it asks before every install and before every sudo, and it writes only inside this folder,
# ~/.config/vibe2, the productions folder you choose, and (for `icon`) your app menu.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG="$HERE/config/local.json"
MIN_PY_MINOR=10          # Python 3.10 or newer; Vibe2 itself uses only the standard library
YES=0
ARGS=()
for arg in "$@"; do
  case "$arg" in
    --yes|-y) YES=1 ;;
    *) ARGS+=("$arg") ;;
  esac
done
set -- "${ARGS[@]+"${ARGS[@]}"}"

say()  { printf '%s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
miss() { printf '  \033[33m✗\033[0m %s\n' "$*"; }
die()  { printf '\033[31m%s\033[0m\n' "$*" >&2; exit 1; }
ask()  {  # ask "question" -> 0 for yes
  if [ "$YES" = 1 ]; then say "$1 [y/N] y (--yes)"; return 0; fi
  if [ ! -t 0 ]; then say "$1 [y/N] n (no terminal to ask; rerun with --yes to accept)"; return 1; fi
  local reply; read -r -p "$1 [y/N] " reply; [[ "$reply" =~ ^[Yy] ]]
}

# ---------------------------------------------------------------- detect this computer
OS="unknown"; DISTRO=""; PKG=""; WSL=0
detect() {
  case "$(uname -s)" in
    Linux)
      OS="linux"
      if grep -qi microsoft /proc/version 2>/dev/null; then WSL=1; fi
      if [ -r /etc/os-release ]; then DISTRO="$(. /etc/os-release; echo "${PRETTY_NAME:-$ID}")"; fi
      for manager in apt-get dnf pacman zypper apk; do
        if command -v "$manager" >/dev/null 2>&1; then PKG="$manager"; break; fi
      done ;;
    Darwin)
      OS="macos"; DISTRO="macOS $(sw_vers -productVersion 2>/dev/null)"
      command -v brew >/dev/null 2>&1 && PKG="brew" ;;
    MINGW*|MSYS*|CYGWIN*)
      die "This is Git Bash / MSYS on Windows. Vibe2 runs in WSL on Windows: double-click vibe2.bat (or run vibe2.ps1) instead." ;;
    *) die "Unsupported system: $(uname -s)" ;;
  esac
}

# Python: any python3 that is new enough, including one installed earlier by `uv` for Vibe2.
PY=""
find_python() {
  PY=""
  local candidate saved="$HOME/.config/vibe2/python"
  for candidate in "$( [ -f "$saved" ] && cat "$saved")" python3 python3.13 python3.12 python3.11 python3.10; do
    [ -n "$candidate" ] || continue
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c "import sys; sys.exit(0 if sys.version_info >= (3, $MIN_PY_MINOR) else 1)" 2>/dev/null; then
      PY="$(command -v "$candidate")"; return 0
    fi
  done
  return 1
}

browser_opener() {
  if [ "$WSL" = 1 ]; then echo "explorer.exe"; return; fi
  if [ "$OS" = macos ]; then echo "open"; return; fi
  command -v xdg-open >/dev/null 2>&1 && echo "xdg-open"
}

# ---------------------------------------------------------------- check
MISSING=()
check() {
  detect
  say "Vibe2 setup check"
  say "  system: ${DISTRO:-$OS}$([ "$WSL" = 1 ] && echo ' (WSL on Windows)')"
  say "  package manager: ${PKG:-none found}"
  MISSING=()
  if find_python; then ok "Python $("$PY" -c 'import platform; print(platform.python_version())') ($PY)"
  else
    if command -v python3 >/dev/null 2>&1; then
      miss "Python 3.$MIN_PY_MINOR or newer (found $(python3 -c 'import platform; print(platform.python_version())'), too old)"
      MISSING+=(python-new)
    else miss "Python 3 (not found)"; MISSING+=(python); fi
  fi
  if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
    ok "FFmpeg $(ffmpeg -version 2>/dev/null | head -1 | awk '{print $3}')"
  else miss "FFmpeg and ffprobe (needed from step 07: timing, the locked cut, the audio mix)"; MISSING+=(ffmpeg); fi
  if [ -n "$(browser_opener)" ]; then ok "a way to open the browser ($(browser_opener))"
  else miss "xdg-open (to open the Studio in your browser; optional, you can open the address yourself)"; MISSING+=(xdg-utils); fi
  if [ -f "$CONFIG" ]; then ok "config/local.json"; else miss "config/local.json (created by setup)"; fi
  say "  not needed: Node/npm, pip packages or a virtual environment. Vibe2 uses only Python's standard library."
  say "  optional, set up separately when you reach those steps: Blender (step 08), ComfyUI/H3 (steps 09-10), image and audio tools."
}

# ---------------------------------------------------------------- install (only what is missing)
SUDO=""
need_sudo() {
  [ "$(id -u)" = 0 ] && { SUDO=""; return 0; }
  command -v sudo >/dev/null 2>&1 || { say "  sudo is not available; install the package as an administrator."; return 1; }
  SUDO="sudo"
}

package_names() {  # package_names <need> -> names for this package manager
  case "$1:$PKG" in
    python:apt-get) echo "python3" ;;     python:dnf) echo "python3" ;;
    python:pacman) echo "python" ;;       python:zypper) echo "python3" ;;
    python:apk) echo "python3" ;;         python:brew) echo "python@3.12" ;;
    ffmpeg:*) echo "ffmpeg" ;;
    xdg-utils:brew) echo "" ;;            xdg-utils:*) echo "xdg-utils" ;;
  esac
}

install_command() {  # the exact command; never an upgrade of what is installed
  local names="$1"
  case "$PKG" in
    apt-get) echo "$SUDO apt-get update && $SUDO apt-get install -y --no-upgrade $names" ;;
    dnf)     echo "$SUDO dnf install -y $names" ;;
    pacman)  echo "$SUDO pacman -S --needed $names" ;;
    zypper)  echo "$SUDO zypper install $names" ;;
    apk)     echo "$SUDO apk add $names" ;;
    brew)    echo "brew install $names" ;;
  esac
}

install_missing() {
  local need names command
  for need in "${MISSING[@]+"${MISSING[@]}"}"; do
    if [ "$need" = python-new ]; then
      say ""
      say "Your system Python is older than 3.$MIN_PY_MINOR. Vibe2 will not replace it (other programs may rely on it)."
      say "It can install a separate Python 3.12 just for you with 'uv' (into ~/.local, no sudo, system Python untouched)."
      if ask "Install uv and a separate Python 3.12 in your home folder?"; then
        command -v uv >/dev/null 2>&1 || { command -v curl >/dev/null 2>&1 && curl -LsSf https://astral.sh/uv/install.sh | sh; } ||
          { say "  could not install uv (needs curl); see https://docs.astral.sh/uv/"; continue; }
        local uv; uv="$(command -v uv || echo "$HOME/.local/bin/uv")"
        if "$uv" python install 3.12; then
          mkdir -p "$HOME/.config/vibe2"
          "$uv" python find 3.12 > "$HOME/.config/vibe2/python" && ok "Python 3.12 for Vibe2: $(cat "$HOME/.config/vibe2/python")"
        else say "  uv could not install Python 3.12"; fi
      fi
      continue
    fi
    if [ -z "$PKG" ]; then
      if [ "$OS" = macos ]; then
        say "  $need is missing and Homebrew is not installed. Install Homebrew from https://brew.sh, then rerun ./vibe2.sh setup."
      else say "  $need is missing and no known package manager was found; install it yourself, then rerun."; fi
      continue
    fi
    names="$(package_names "$need")"; [ -n "$names" ] || continue
    [ "$PKG" = brew ] || need_sudo || continue
    command="$(install_command "$names")"
    say ""
    if ask "Install $need with: $command ?"; then
      bash -c "$command" || say "  install failed; you can run the command above yourself."
    else say "  skipped $need."; fi
  done
}

write_config() {
  [ -f "$CONFIG" ] && return 0
  local root="$HOME/Vibe2/productions" reply
  if [ "$YES" != 1 ] && [ -t 0 ]; then
    read -r -p "Folder for your productions [$root]: " reply
    [ -n "$reply" ] && root="${reply/#\~/$HOME}"
  fi
  mkdir -p "$root" || die "cannot create $root"
  root="$(cd "$root" && pwd)"
  "$PY" - "$HERE/config/local.example.json" "$CONFIG" "$root" "$(command -v ffmpeg || echo ffmpeg)" \
        "$(command -v ffprobe || echo ffprobe)" "$PY" <<'PYCODE'
import json, sys
example, target, root, ffmpeg, ffprobe, python = sys.argv[1:]
config = json.load(open(example, encoding='utf-8'))
config.pop('_comment', None)
config['productions_root'] = root
config['tools']['python'] = {'path': python}
config['tools']['ffmpeg'] = {'path': ffmpeg, 'ffprobe': ffprobe}
# Tools this computer has not set up yet stay null until you fill them in.
for name in ('comfyui', 'h3', 'hyperframes'):
    config['tools'][name] = None
config['tools']['image'] = []
config['tools']['audio'] = []
with open(target, 'w', encoding='utf-8') as handle:
    json.dump(config, handle, indent=2)
    handle.write('\n')
PYCODE
  ok "wrote config/local.json (productions in $root; edit it later for Blender, ComfyUI and other tools)"
}

setup() {
  check
  if [ "${#MISSING[@]}" -gt 0 ]; then install_missing; check; fi
  find_python || die "Python 3.$MIN_PY_MINOR+ is still missing; Vibe2 cannot start without it."
  write_config
  say ""
  if [ "${#MISSING[@]}" -eq 0 ]; then say "Ready. Start with: ./vibe2.sh start"
  else say "Ready to start, with these still missing: ${MISSING[*]}. Vibe2 works up to the steps that need them."; fi
}

# ---------------------------------------------------------------- start
pick_production() {
  "$PY" - "$CONFIG" <<'PYCODE'
import json, sys
from pathlib import Path
config = json.load(open(sys.argv[1], encoding='utf-8'))
root = Path(config['productions_root'])
seen, rows = set(), []
recent = Path.home() / '.config' / 'vibe2' / 'recent.json'
paths = []
if recent.is_file():
    try:
        raw = json.load(open(recent, encoding='utf-8'))
        paths = raw['paths'] if isinstance(raw, dict) else raw
    except (OSError, ValueError, KeyError):
        pass
if root.is_dir():
    paths += sorted(str(p) for p in root.iterdir() if p.is_dir())
import tempfile
temp = Path(tempfile.gettempdir()).resolve()
for path in paths:
    p = Path(path)
    if p.resolve().is_relative_to(temp):
        continue  # scratch and test copies
    if str(p) not in seen and ((p / 'project.json').is_file() or (p / 'state.json').is_file()):
        seen.add(str(p)); rows.append(str(p))
print('\n'.join(rows))
PYCODE
}

start() {
  detect
  find_python || { say "Python 3.$MIN_PY_MINOR+ not found; running setup first."; setup; }
  [ -f "$CONFIG" ] || setup
  local production="${1:-}" reply slug
  if [ -z "$production" ]; then
    local found=() line
    while IFS= read -r line; do [ -n "$line" ] && found+=("$line"); done < <(pick_production)
    say "Which production?"
    local i=1
    for item in "${found[@]+"${found[@]}"}"; do say "  $i) $item"; i=$((i + 1)); done
    say "  n) new production"
    [ -t 0 ] || die "No production given and no terminal to ask. Use: ./vibe2.sh start <production folder>"
    read -r -p "Choose [1]: " reply; reply="${reply:-1}"
    if [[ "$reply" =~ ^[Nn] ]]; then
      local start_mode="brief" mode_reply
      while :; do
        read -r -p "Name for the new production (for example lion-mouse): " slug
        # lion_mouse, "Lion Mouse" -> lion-mouse
        slug="$(printf '%s' "$slug" | tr '[:upper:]_ ' '[:lower:]--' | tr -cd 'a-z0-9-' | sed 's/--*/-/g; s/^-//; s/-$//')"
        if [ -z "$slug" ]; then say "  use letters, numbers and hyphens"; continue; fi
        if [ -e "$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["productions_root"])' "$CONFIG")/$slug" ]; then
          say "  $slug already exists; choose another name"; continue; fi
        say "  name: $slug"; break
      done
      read -r -p "Start from (b)rief or (i)mport existing clips? [b/i]: " mode_reply
      [[ "$mode_reply" =~ ^[Ii] ]] && start_mode="import"
      local created
      created="$("$PY" "$HERE/scripts/new_production.py" "$slug" --start "$start_mode" 2>&1)"
      production="$(printf '%s' "$created" | "$PY" -c 'import json,sys
try: print(json.load(sys.stdin)["production"])
except Exception: sys.exit(1)')" || die "could not create the production: $created"
      ok "created $production ($start_mode)"
    elif [[ "$reply" =~ ^[0-9]+$ ]] && [ "$reply" -ge 1 ] && [ "$reply" -le "${#found[@]}" ]; then
      production="${found[$((reply - 1))]}"
    else die "no production chosen (there are ${#found[@]}; choose a number or n)"; fi
  fi
  if [ ! -f "$production/project.json" ] && [ -f "$production/state.json" ]; then
    say "This production was made before revision 6 (it has no project.json)."
    say "The one-time upgrade keeps every approval and its exact presets, adds project.json and the"
    say "settings/feedback folders, and moves route.json into 07_clips/. Nothing is deleted."
    if ask "Upgrade $(basename "$production") now?"; then
      "$PY" "$HERE/scripts/migrate_rev6.py" "$production" >/dev/null && "$PY" "$HERE/scripts/approve.py" "$production" rebuild >/dev/null &&
        ok "upgraded" || say "  the upgrade was refused; the Studio opens read-mostly (no Settings Library)."
    fi
  fi
  local opener; opener="$(browser_opener)"
  [ -n "$opener" ] && export BROWSER="${BROWSER:-$opener}"
  local port=8765
  if "$PY" -c "import socket,sys; s=socket.socket(); s.bind(('127.0.0.1', $port))" 2>/dev/null; then :; else port=0; fi
  exec "$PY" "$HERE/scripts/studio.py" "$production" --port "$port" ${opener:+--open}
}

# ---------------------------------------------------------------- icon
icon() {
  detect
  local svg="$HERE/config/vibe2-icon.svg"
  if [ "$OS" = linux ] && [ "$WSL" = 0 ]; then
    local dir="$HOME/.local/share/applications" file
    mkdir -p "$dir"; file="$dir/vibe2.desktop"
    cat > "$file" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Vibe2 Studio
Comment=Start the Vibe2 film director's Studio
Exec=bash "$HERE/vibe2.sh" start
Icon=$svg
Terminal=true
Categories=AudioVideo;Video;
DESKTOP
    chmod +x "$file"
    ok "added Vibe2 Studio to your app menu ($file)"
    local desktop; desktop="$(command -v xdg-user-dir >/dev/null 2>&1 && xdg-user-dir DESKTOP || echo "$HOME/Desktop")"
    if [ -d "$desktop" ] && ask "Also put an icon on your desktop ($desktop)?"; then
      cp "$file" "$desktop/vibe2.desktop" && chmod +x "$desktop/vibe2.desktop"
      command -v gio >/dev/null 2>&1 && gio set "$desktop/vibe2.desktop" metadata::trusted true 2>/dev/null
      ok "desktop icon added (if your desktop asks, choose 'Allow launching')"
    fi
  elif [ "$OS" = macos ]; then
    local file="$HOME/Desktop/Vibe2 Studio.command"
    printf '#!/bin/bash\nexec bash "%s/vibe2.sh" start\n' "$HERE" > "$file" && chmod +x "$file"
    ok "added 'Vibe2 Studio' to your Desktop (double-click it; macOS may ask once to allow it)"
  else
    say "On Windows, run vibe2.bat icon (from Windows, not WSL) to add a desktop shortcut."
  fi
}

case "${1:-}" in
  "") detect; if find_python && [ -f "$CONFIG" ]; then start; else setup && start; fi ;;
  setup) setup ;;
  check) check ;;
  start) shift; start "${1:-}" ;;
  icon) icon ;;
  -h|--help|help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) die "unknown command: $1 (try ./vibe2.sh help)" ;;
esac

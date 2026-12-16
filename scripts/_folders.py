"""Choose a folder from the Studio without typing a path.

A web page cannot read a real folder path, so the local Studio server opens the
computer's own folder window (Windows through WSL, macOS, Linux zenity or kdialog,
or Tk as a last try). Where none can open, the Studio shows its own folder
browser, which lists folder names only, never file contents.
"""
import os
import platform
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from _schema import require

PICK_TIMEOUT = 15 * 60  # a person may take a while to choose
LIST_LIMIT = 500
_one_window = threading.Lock()


class Unavailable(Exception):
    """No folder window can be opened here (no display, no dialog tool)."""


def _in_wsl():
    try:
        return 'microsoft' in Path('/proc/version').read_text(encoding='utf-8').lower()
    except OSError:
        return False


def _start(start):
    path = Path(start).expanduser() if start else Path.home()
    while not path.is_dir() and path != path.parent:
        path = path.parent
    return path if path.is_dir() else Path.home()


def _ps_quote(text):
    return "'" + text.replace("'", "''") + "'"


def _commands(title, start):
    """Candidate dialog commands, best first. Each returns (argv, how to read the answer)."""
    found = []
    if _in_wsl() and shutil.which('powershell.exe') and shutil.which('wslpath'):
        try:
            win_start = subprocess.run(['wslpath', '-w', str(start)], capture_output=True, text=True,
                                       timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            win_start = ''
        script = ('Add-Type -AssemblyName System.Windows.Forms;'
                  '$d = New-Object System.Windows.Forms.FolderBrowserDialog;'
                  f'$d.Description = {_ps_quote(title)}; $d.ShowNewFolderButton = $true;'
                  + (f'$d.SelectedPath = {_ps_quote(win_start)};' if win_start else '')
                  + "if ($d.ShowDialog() -eq 'OK') { [Console]::Out.Write($d.SelectedPath) }")
        found.append((['powershell.exe', '-NoProfile', '-STA', '-Command', script], 'windows'))
    if platform.system() == 'Darwin' and shutil.which('osascript'):
        script = (f'POSIX path of (choose folder with prompt "{title}" '
                  f'default location (POSIX file "{start}"))')
        found.append((['osascript', '-e', script], 'posix'))
    has_display = bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
    if has_display and platform.system() != 'Darwin':
        if shutil.which('zenity'):
            found.append((['zenity', '--file-selection', '--directory', f'--title={title}',
                           f'--filename={start}/'], 'posix'))
        if shutil.which('kdialog'):
            found.append((['kdialog', '--title', title, '--getexistingdirectory', str(start)], 'posix'))
        found.append(([sys.executable, '-c',
                       'import sys, tkinter, tkinter.filedialog as f\n'
                       'root = tkinter.Tk(); root.withdraw(); root.attributes("-topmost", True)\n'
                       'print(f.askdirectory(title=sys.argv[1], initialdir=sys.argv[2], mustexist=True) or "", end="")',
                       title, str(start)], 'posix'))
    return found


def pick(title='Choose a folder', start=None):
    """Open the computer's folder window. Returns a path, or None if the person cancelled.
    Raises Unavailable when no folder window can open here."""
    start = _start(start)
    require(_one_window.acquire(blocking=False), 'a folder window is already open; finish choosing there first')
    try:
        for argv, kind in _commands(title, start):
            try:
                result = subprocess.run(argv, capture_output=True, text=True, timeout=PICK_TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                continue
            answer = result.stdout.strip()
            cancelled = (result.returncode == 0 and not answer) or (
                result.returncode == 1 and (not result.stderr.strip() or '-128' in result.stderr))
            if cancelled:
                return None
            if result.returncode != 0 or not answer:
                continue  # this dialog could not open here (no display, no Tk): try the next one
            if kind == 'windows':
                answer = subprocess.run(['wslpath', '-u', answer], capture_output=True, text=True,
                                        timeout=10).stdout.strip()
            path = Path(answer).expanduser()
            return str(path.resolve()) if path.is_dir() else None
        raise Unavailable('no folder window can open on this computer')
    finally:
        _one_window.release()


def is_production(path):
    return (path / 'project.json').is_file() or (path / 'state.json').is_file()


def places(default_folder):
    """Starting points for the Studio's own folder browser."""
    found = []
    for name, path in (('Productions', Path(default_folder)), ('Home', Path.home()),
                       ('Computer', Path('/'))):
        if path.is_dir():
            found.append({'name': name, 'path': str(path)})
    # Windows drives as WSL mounts them (the mount folder is standard, so it is built, not hard-coded).
    windows_c = Path(Path('/').anchor, 'mnt', 'c')
    if _in_wsl() and (windows_c / 'Users').is_dir():
        found.append({'name': 'Windows (C:)', 'path': str(windows_c)})
    return found


def listing(path, default_folder):
    """Folder names inside `path` (never file names or contents)."""
    folder = _start(path or default_folder).resolve()
    dirs = []
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
    except OSError as error:
        require(False, f'cannot read {folder}: {error.strerror}')
    for entry in entries:
        if entry.name.startswith('.'):
            continue
        try:
            if not entry.is_dir():
                continue
        except OSError:
            continue
        child = Path(entry.path)
        dirs.append({'name': entry.name, 'path': str(child), 'production': is_production(child)})
        if len(dirs) >= LIST_LIMIT:
            break
    return {'path': str(folder), 'parent': str(folder.parent) if folder != folder.parent else None,
            'production': is_production(folder), 'dirs': dirs, 'places': places(default_folder),
            'truncated': len(dirs) >= LIST_LIMIT}

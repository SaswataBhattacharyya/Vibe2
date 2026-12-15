"""The one-step launcher (vibe2.sh) and the three rev 6 follow-ups it came with."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _config  # noqa: E402
import approve  # noqa: E402
import check_relocation  # noqa: E402
import new_production  # noqa: E402
import studio  # noqa: E402


def wrapper_bin(folder, tools):
    """A PATH holding only small wrapper scripts (never symlinks, which a test could write through)."""
    folder.mkdir()
    for tool in tools:
        target = shutil.which(tool)
        if target:
            script = folder / tool
            script.write_text(f'#!/bin/sh\nexec "{target}" "$@"\n')
            script.chmod(0o755)
    return folder


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)

    def test_script_parses_and_reports(self):
        subprocess.run(['bash', '-n', str(ROOT / 'vibe2.sh')], check=True)
        result = subprocess.run(['bash', str(ROOT / 'vibe2.sh'), 'check'], capture_output=True, text=True,
                                env={**os.environ, 'HOME': str(self.temp)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Python', result.stdout)
        self.assertIn('not needed: Node/npm', result.stdout)

    def test_setup_without_a_terminal_installs_nothing_and_writes_a_valid_config(self):
        repo = self.temp / 'repo'
        shutil.copytree(ROOT, repo, ignore=shutil.ignore_patterns('.git', '__pycache__', 'local.json'))
        path = wrapper_bin(self.temp / 'bin', ('bash', 'env', 'uname', 'grep', 'cat', 'sed', 'awk', 'head', 'id',
                                               'dirname', 'mkdir', 'python3', 'sh', 'tr'))
        # No package manager on this PATH, no ffmpeg: setup must still finish, and ask nothing.
        result = subprocess.run(['bash', str(repo / 'vibe2.sh'), 'setup'], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, env={'HOME': str(self.temp / 'home'), 'PATH': str(path)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('still missing: ffmpeg', result.stdout)
        config = _config.load_config(path=repo / 'config' / 'local.json')
        self.assertEqual(config['productions_root'], str(self.temp / 'home' / 'Vibe2' / 'productions'))
        self.assertEqual(config['gpu_guard']['max_temp_c'], 90)

    def test_studio_port_zero_serves_on_the_real_port(self):
        production = self.temp / 'film'
        new_production.create('film', production)
        server = studio.serve(production.resolve(), 0, recent_path=self.temp / 'recent.json')
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        self.assertNotEqual(port, 0)
        with urlopen(f'http://127.0.0.1:{port}/') as response:
            self.assertEqual(response.status, 200)
            response.read()

    def test_production_keeps_its_name_when_renamed_before_step_01(self):
        first = self.temp / 'first-name'
        new_production.create('my-film', first)
        renamed = self.temp / 'renamed-folder'
        first.rename(renamed)
        subprocess.run([sys.executable, str(ROOT / 'scripts' / 'approve.py'), str(renamed), 'rebuild'],
                       check=True, capture_output=True)
        self.assertEqual(json.loads((renamed / 'state.json').read_text())['production'], 'my-film')

    def test_relocation_scan_skips_a_git_worktree_pointer_file(self):
        folder = self.temp / 'checkout'
        folder.mkdir()
        (folder / '.git').write_text('gitdir: main-checkout/.git/worktrees/x\n')
        (folder / 'note.md').write_text('plain text\n')
        self.assertEqual([path.name for path in check_relocation.files(folder)], ['note.md'])


if __name__ == '__main__':
    unittest.main()

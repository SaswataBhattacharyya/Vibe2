"""The one-step launcher (vibe2.sh) and the three rev 6 follow-ups it came with."""
import json
import os
from unittest import mock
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
        self.assertEqual(config['productions_root'], str(self.temp / 'Vibe2-productions'))  # next to the vibe2 folder
        self.assertTrue((self.temp / 'Vibe2-productions').is_dir())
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


    # 2026-12-16 owner run: an old trial log, a bad name, a scratch path in the list.
    def test_old_trial_hosts_are_read_not_crashed_on(self):
        from _production import records
        production = self.temp / 'old-trial'
        new_production.create('old-trial', production)
        subprocess.run([sys.executable, str(ROOT / 'scripts' / 'approve.py'), str(production), 'ask', '--step', '01',
                        '--question', 'Which ending?', '--host', 'claude-code', '--model', 'test'],
                       check=True, capture_output=True)
        log = production / 'log' / 'approvals.jsonl'
        line = json.loads(log.read_text().splitlines()[-1])
        log.write_text(json.dumps({**line, 'host': 'Claude Code (desktop)'}) + '\n' + json.dumps({**line, 'host': 'Codex Desktop'}) + '\n')
        self.assertEqual([row['host'] for row in records(production, 'approvals')], ['claude-code', 'codex'])
        log.write_text(json.dumps({**line, 'host': 'Vibe2 Studio'}) + '\n')
        self.assertEqual(records(production, 'approvals')[0]['host'], 'other')  # never the Studio

    def test_studio_reports_a_broken_production_instead_of_a_traceback(self):
        production = self.temp / 'broken'
        new_production.create('broken', production)
        (production / 'log' / 'approvals.jsonl').write_text('{"kind": "approve"}\n')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'studio.py'), str(production), '--port', '0'],
                                capture_output=True, text=True, timeout=60, env={**os.environ, 'HOME': str(self.temp)})
        self.assertEqual(result.returncode, 2)
        self.assertNotIn('Traceback', result.stderr)
        self.assertIn('cannot open broken', result.stderr)

    def test_scratch_copies_are_not_listed_as_recent(self):
        import tempfile as tf
        real = Path.home() / 'not-a-temp-production'
        recent = self.temp / 'recent.json'
        scratch = Path(tf.mkdtemp()) / 'copy'
        self.addCleanup(shutil.rmtree, scratch.parent, ignore_errors=True)
        new_production.create('copy', scratch)
        recent.write_text(json.dumps({'paths': [str(scratch)]}))
        # Never the owner's real productions folder in a test.
        with mock.patch.dict(os.environ, {'VIBE2_PRODUCTIONS_ROOT': str(self.temp / 'productions')}):
            self.assertEqual(studio.load_recent(self.temp / 'elsewhere', recent_path=recent), [])
            self.assertEqual(studio.load_recent(scratch, recent_path=recent), [str(scratch.resolve())])


    def test_media_in_a_folder_called_rev_elsewhere_is_fine(self):
        import _slots_import
        folder = self.temp / 'Videos' / 'rev'
        folder.mkdir(parents=True)
        clip = folder / 'clip.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=24', '-t', '1',
                        '-pix_fmt', 'yuv420p', str(clip)], check=True)
        production = self.temp / 'prod'
        new_production.create('prod', production, start='import')
        self.assertEqual(_slots_import.validate_external_media(str(clip), 'video', production), clip)
        inside = production / 'log' / 'clip.mp4'
        shutil.copy(clip, inside)
        with self.assertRaisesRegex(Exception, 'protected source path'):
            _slots_import.validate_external_media(str(inside), 'video', production)

    def test_damaged_slot_list_is_reported_plainly(self):
        import _slots_import
        from _schema import Refusal
        production = self.temp / 'prod'
        new_production.create('prod', production, start='import')
        (production / '07_clips' / 'slots.json').write_text('{broken')
        with self.assertRaisesRegex(Refusal, 'slots.json is damaged'):
            _slots_import.read_slots(production)


if __name__ == '__main__':
    unittest.main()

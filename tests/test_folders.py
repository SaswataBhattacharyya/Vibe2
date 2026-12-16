"""Choosing folders from the Studio: the computer's folder window, the in-page browser fallback,
and the default productions folder next to vibe2."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _folders  # noqa: E402
import _home  # noqa: E402
import new_production  # noqa: E402
from _schema import Refusal  # noqa: E402


def fake_dialog(folder, name, body):
    """A stand-in for zenity on PATH (a wrapper script, never a symlink)."""
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / name
    script.write_text('#!/bin/sh\n' + body + '\n')
    script.chmod(0o755)
    return folder


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        (self.temp / 'films' / 'lion-mouse').mkdir(parents=True)
        new_production.create('lm', self.temp / 'films' / 'lm')
        (self.temp / 'films' / '.hidden').mkdir()
        (self.temp / 'films' / 'notes.txt').write_text('x')

    def env(self, bin_dir, display=':9'):
        # Only the fake dialog's folder plus the basics; never a real dialog on the owner's screen.
        env = {'PATH': f'{bin_dir}:/usr/bin:/bin', 'HOME': str(self.temp)}
        if display:
            env['DISPLAY'] = display
        return mock.patch.dict(os.environ, env, clear=True)

    def test_listing_shows_folders_only_and_marks_productions(self):
        data = _folders.listing(str(self.temp / 'films'), self.temp)
        self.assertEqual([d['name'] for d in data['dirs']], ['lion-mouse', 'lm'])
        self.assertEqual([d['production'] for d in data['dirs']], [False, True])
        self.assertEqual(data['parent'], str(self.temp))
        self.assertIn({'name': 'Productions', 'path': str(self.temp)}, data['places'])

    def test_listing_of_a_missing_folder_starts_from_the_nearest_existing_one(self):
        data = _folders.listing(str(self.temp / 'films' / 'gone' / 'deeper'), self.temp)
        self.assertEqual(data['path'], str((self.temp / 'films').resolve()))

    def test_pick_returns_the_chosen_folder(self):
        chosen = self.temp / 'films' / 'lm'
        bin_dir = fake_dialog(self.temp / 'bin', 'zenity', f'printf "%s\\n" "{chosen}"')
        with self.env(bin_dir), mock.patch.object(_folders.shutil, 'which',
                                                   side_effect=lambda n: str(bin_dir / n) if n == 'zenity' else None):
            self.assertEqual(_folders.pick('Choose', str(self.temp)), str(chosen.resolve()))

    def test_cancel_returns_none(self):
        bin_dir = fake_dialog(self.temp / 'bin', 'zenity', 'exit 1')
        with self.env(bin_dir), mock.patch.object(_folders.shutil, 'which',
                                                   side_effect=lambda n: str(bin_dir / n) if n == 'zenity' else None):
            self.assertIsNone(_folders.pick('Choose', str(self.temp)))

    def test_no_display_means_the_page_shows_its_own_browser(self):
        with self.env(self.temp / 'empty', display=None), mock.patch.object(_folders, '_in_wsl', return_value=False):
            with self.assertRaises(_folders.Unavailable):
                _folders.pick('Choose', str(self.temp))

    def test_a_broken_dialog_falls_through_to_the_next(self):
        chosen = self.temp / 'films'
        bin_dir = fake_dialog(self.temp / 'bin', 'zenity', 'echo "Gtk-WARNING: cannot open display" >&2; exit 5')
        fake_dialog(bin_dir, 'kdialog', f'printf "%s" "{chosen}"')
        with self.env(bin_dir), mock.patch.object(_folders.shutil, 'which', side_effect=lambda n: str(bin_dir / n)
                                                   if n in ('zenity', 'kdialog') else None):
            self.assertEqual(_folders.pick('Choose', str(self.temp)), str(chosen.resolve()))

    def test_only_one_folder_window_at_a_time(self):
        self.assertTrue(_folders._one_window.acquire(blocking=False))
        try:
            with self.assertRaisesRegex(Refusal, 'already open'):
                _folders.pick('Choose', str(self.temp))
        finally:
            _folders._one_window.release()

    def test_default_productions_folder_is_next_to_vibe2(self):
        self.assertEqual(_home.BESIDE_VIBE2, ROOT.parent / 'Vibe2-productions')
        with mock.patch.object(_home, 'load_config', side_effect=Refusal('no config yet')):
            self.assertEqual(_home.default_folder(), ROOT.parent / 'Vibe2-productions')

    def test_studio_endpoints(self):
        import studio
        server = studio.serve(None, 0, recent_path=self.temp / 'recent.json')
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_address[1]}'
        listing = json.load(urllib.request.urlopen(f'{base}/api/folders?path={self.temp / "films"}'))
        self.assertEqual([d['name'] for d in listing['dirs']], ['lion-mouse', 'lm'])
        with mock.patch.object(studio._folders, 'pick', side_effect=studio._folders.Unavailable('none')):
            request = urllib.request.Request(f'{base}/api/folders/pick', data=b'{"title": "x"}', method='POST',
                                             headers={'Content-Type': 'application/json'})
            self.assertEqual(json.load(urllib.request.urlopen(request)), {'available': False})
        # Any refusal on an API path is JSON, never an HTML error page (the page shows its reason).
        request = urllib.request.Request(f'{base}/api/not-an-action', data=b'{}', method='POST',
                                         headers={'Content-Type': 'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 403)
        self.assertIn('error', json.load(caught.exception))
        chosen = str(self.temp / 'films' / 'lm')
        with mock.patch.object(studio._folders, 'pick', return_value=chosen):
            request = urllib.request.Request(f'{base}/api/folders/pick', data=b'{}', method='POST',
                                             headers={'Content-Type': 'application/json'})
            self.assertEqual(json.load(urllib.request.urlopen(request)),
                             {'available': True, 'path': chosen, 'production': True})


if __name__ == '__main__':
    unittest.main()

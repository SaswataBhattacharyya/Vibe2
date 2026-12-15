"""Exercise the clip route switch, direct-H3 references and Vibe2 Studio."""
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request

import test_step_one as step_one

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _schema  # noqa: E402
import build_studio  # noqa: E402
import route  # noqa: E402
import studio  # noqa: E402


def direct_refs(**changes):
    data = {
        'clip': 'C02', 'route': 'direct_h3', 'fps': 24,
        'shots': [{'id': 'S03', 'clip_local_start': 0, 'frames': 120}],
        'editorial_frames': 120, 'request_frames': 124,
        'references': [
            {'label': '<Picture 1>', 'kind': 'first_frame', 'file': '05_storyboard/P003.png',
             'source': 'P003', 'role': 'first frame of [Shot 1]', 'why': 'panel matches the opening'},
            {'label': '<Picture 2>', 'kind': 'character',
             'file': '04_bible/character/CHR_mouse/candidates/CHR_mouse_01.png',
             'source': 'CHR_mouse', 'role': 'the mouse', 'why': 'enters after frame 0'}],
        'prompt_file': '10_takes/C02/h3.prompt.txt', 'sound': 'birds', 'dialogue': []}
    data.update(changes)
    return data


class RouteTest(unittest.TestCase):
    cli = step_one.ProductionTest.cli
    approve = step_one.ProductionTest.approve
    replay = step_one.ProductionTest.replay

    def setUp(self):
        step_one.ProductionTest.setUp(self)
        self.replay()

    def test_direct_route_skips_blender_and_first_frames(self):
        step_one.ProductionTest.setUp(self)
        for step, *paths in step_one.DECISIONS[:6]:
            self.approve(step, *paths)
        self.run_cli('set', 'direct_h3', '--owner-note', 'all direct', '--host', 'claude-code', '--model', 'test')
        self.cli('rebuild')
        state = json.loads((self.root / 'state.json').read_text())
        self.assertEqual(state['steps']['08']['status'], 'skipped')
        self.assertEqual(state['next_step'], '06')

    def run_cli(self, *args, code=0):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'route.py'), str(self.root), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_default_is_blender_and_overrides_are_logged(self):
        self.assertEqual(self.run_cli('show'), {'default': 'blender', 'clips': {}})
        owner = ('--owner-note', 'try direct', '--host', 'claude-code', '--model', 'test')
        self.run_cli('set', 'direct_h3', '--clip', 'C02', *owner)
        data = route.read(self.root)
        self.assertEqual(route.for_clip(data, 'C02'), 'direct_h3')
        self.assertEqual(route.for_clip(data, 'C01'), 'blender')
        self.assertTrue(route.needs_blender(self.root, ['C01', 'C02']))
        self.run_cli('set', 'direct_h3', *owner)
        self.assertEqual(route.read(self.root)['clips'], {}, 'matching overrides fold into the default')
        self.assertFalse(route.needs_blender(self.root, ['C01', 'C02']))
        self.run_cli('set', 'blender', '--clip', 'C01', *owner)
        self.assertEqual(route.read(self.root)['clips'], {'C01': 'blender'})
        log = (self.root / 'log/route.jsonl').read_text().splitlines()
        self.assertEqual([json.loads(line)['to'] for line in log], ['direct_h3', 'direct_h3', 'blender'])

    def test_refusals(self):
        owner = ('--owner-note', 'x', '--host', 'codex', '--model', 'test')
        self.assertIn('invalid clip', self.run_cli('set', 'blender', '--clip', 'clip1', *owner, code=2)['error'])
        self.assertIn('owner note', self.run_cli('set', 'blender', '--owner-note', ' ', '--host', 'codex',
                                                 '--model', 'test', code=2)['error'])
        (self.root / 'route.json').write_text('{"default": "sideways", "clips": {}}')
        self.assertEqual(self.run_cli('show', code=2)['exit_code'], 2)


class DirectRefsTest(unittest.TestCase):
    def test_valid(self):
        _schema.validate(direct_refs(), 'refs_direct')

    def test_rules(self):
        cases = {
            'request length': direct_refs(request_frames=120),
            'Picture 1': direct_refs(references=list(reversed(direct_refs()['references']))),
            'selected sheets': direct_refs(references=[direct_refs()['references'][0],
                                                       dict(direct_refs()['references'][1], file='05_storyboard/P004.png')]),
            'editorial length': direct_refs(editorial_frames=100),
            'contiguous': direct_refs(shots=[{'id': 'S03', 'clip_local_start': 4, 'frames': 120}]),
        }
        for message, data in cases.items():
            with self.subTest(message), self.assertRaises(_schema.Refusal) as caught:
                _schema.validate(data, 'refs_direct')
            if message != 'Picture 1':
                self.assertIn(message.split()[0], str(caught.exception))
        with self.assertRaises(_schema.Refusal):
            _schema.validate(direct_refs(references=[dict(direct_refs()['references'][0], label='<Video 1>')]),
                             'refs_direct')


class StudioTest(unittest.TestCase):
    setUp = step_one.ProductionTest.setUp
    cli = step_one.ProductionTest.cli
    approve = step_one.ProductionTest.approve
    replay = step_one.ProductionTest.replay

    def page_data(self):
        page = (self.root / 'studio.html').read_text()
        match = re.search(r'<script type="application/json" id="vibe2-data">(.*?)</script>', page, re.S)
        return page, json.loads(match[1])

    def test_rebuilt_with_the_log_and_self_contained(self):
        self.replay()
        page, data = self.page_data()
        self.assertNotIn('__DATA__', page)
        self.assertNotRegex(page, r'(?:src|href)="(?:https?:)?//')
        self.assertIn('S03', data['shotboard']['order'])
        self.assertEqual(data['route']['per_clip']['C02'], 'blender')
        self.assertIsInstance(data['beats'], list)
        self.assertTrue(data['screenplay'])

    def test_direct_refs_are_approved_per_clip(self):
        self.replay()
        folder = self.root / '07_clips/C02'
        folder.mkdir(parents=True, exist_ok=True)
        refs = direct_refs()
        (folder / 'refs_direct.json').write_text(json.dumps(refs))
        self.cli('approve', '--step', '07', '--item', 'C02', '--files', '07_clips/C02/refs_direct.json',
                 *step_one.OWNER)
        build_studio.build(self.root)
        _, data = self.page_data()
        self.assertNotIn('proposal', data['refs']['C02']['direct'])
        (folder / 'refs_direct.json').write_text(json.dumps(direct_refs(request_frames=120)))
        self.assertIn('request length', self.cli('approve', '--step', '07', '--item', 'C02', '--files',
                                                 '07_clips/C02/refs_direct.json', *step_one.OWNER, code=2))

    def test_direct_proposal_is_shown_as_a_proposal(self):
        self.replay()
        (self.root / '07_clips/C02').mkdir(parents=True, exist_ok=True)
        (self.root / '07_clips/C02/refs_direct.json').write_text(json.dumps(direct_refs()))
        build_studio.build(self.root)
        _, data = self.page_data()
        self.assertTrue(data['refs']['C02']['direct']['proposal'])

    def test_server_switches_route_and_refuses_other_sites(self):
        self.replay()
        server = studio.serve(self.root, 0)
        port = server.server_address[1]
        server.RequestHandlerClass = studio.handler_for(self.root, port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{port}'

        def call(path, body=None, headers=None):
            request = urllib.request.Request(base + path, data=body, headers=headers or {},
                                             method='POST' if body is not None else 'GET')
            try:
                with urllib.request.urlopen(request) as response:
                    return response.status, response.read()
            except urllib.error.HTTPError as error:
                return error.code, error.read()

        status, page = call('/')
        self.assertEqual(status, 200)
        self.assertIn(b'vibe2-data', page)
        self.assertEqual(call('/%2e%2e/%2e%2e/etc/passwd')[0], 404)
        self.assertEqual(call('/log/.lock')[0], 404)
        json_header = {'Content-Type': 'application/json'}
        body = json.dumps({'clip': 'C02', 'mode': 'direct_h3'}).encode()
        self.assertEqual(call('/api/route', body, dict(json_header, Origin='http://evil.example'))[0], 403)
        self.assertEqual(call('/api/route', body, {'Content-Type': 'text/plain'})[0], 415)
        status, reply = call('/api/route', body, json_header)
        self.assertEqual(status, 200, reply)
        self.assertEqual(json.loads(reply)['per_clip']['C02'], 'direct_h3')
        self.assertEqual(route.read(self.root)['clips'], {'C02': 'direct_h3'})
        bad = json.dumps({'clip': 'C02', 'mode': 'sideways'}).encode()
        self.assertEqual(call('/api/route', bad, json_header)[0], 400)


if __name__ == '__main__':
    unittest.main()

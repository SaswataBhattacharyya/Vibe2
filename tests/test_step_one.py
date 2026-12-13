"""Exercise the exact example replay and the recovery and validation contracts."""
import argparse
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
approve = importlib.import_module('approve')
check = importlib.import_module('check_relocation')
schema = importlib.import_module('_schema')
config = importlib.import_module('_config')

EXAMPLE = ROOT / 'examples' / 'lion-and-mouse'
OWNER = ('--owner-note', 'yes', '--host', 'codex', '--model', 'test')
DECISIONS = (
    ('01', '00_brief/brief.md', '01_direction/direction.json'),
    ('02', '02_screenplay/screenplay.md'),
    ('03', '03_shotboard/shotboard.json', '03_shotboard/shotboard.md'),
    ('04', '04_bible/character/CHR_lion/prompt.md', '04_bible/character/CHR_mouse/prompt.md',
     '04_bible/location/SET_forest_clearing/prompt.md'),
    ('05', '05_storyboard/P004.prompt.md', '05_storyboard/P005.prompt.md',
     '05_storyboard/P006.prompt.md'),
    ('07', '07_audio/timing.json'),
    ('08', '08_blender/blender_brief.md', '08_blender/cut_list.json'),
    ('09', '09_clips/C02/refs.json', '09_clips/C02/first_frame.prompt.md',
     '09_clips/C02/h3.prompt.txt'),
)


class Page(check.Links):
    def __init__(self):
        super().__init__()
        self.embedded = []
        self.in_data = False
        self.block = False
        self.blocking_rows = 0

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        attrs = dict(attrs)
        if tag == 'table' and attrs.get('class') == 'blocking':
            self.block = True
        if tag == 'tr' and self.block:
            self.blocking_rows += 1
        if tag == 'script' and attrs.get('id') == 'vibe2-data':
            self.in_data = True

    def handle_endtag(self, tag):
        if tag == 'table':
            self.block = False
        if tag == 'script':
            self.in_data = False

    def handle_data(self, data):
        if self.in_data:
            self.embedded.append(data)


class ProductionTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name) / 'lion-and-mouse'
        shutil.copytree(EXAMPLE, self.root)

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'approve.py'),
                                 str(self.root), *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            return result.stderr.strip()
        return json.loads(result.stdout)

    def approve(self, step, *files, options=OWNER, code=0):
        item = ('--item', 'C02') if step == '09' else ()
        return self.cli('approve', '--step', step, *item, '--files', *files, *options, code=code)

    def state(self):
        return json.loads((self.root / 'state.json').read_text())

    def replay(self):
        for step, *paths in DECISIONS:
            self.approve(step, *paths)
        self.cli('job', '--item', 'C02/T001', '--provider', 'h3-local', '--job-id',
                 'EXAMPLE-0001', '--status', 'finished')
        self.cli('reject', '--step', '11', '--item', 'C02/T001', '--reason',
                 '10_takes/C02/discarded/T001/reason.md', *OWNER)
        path = self.root / 'log' / 'approvals.jsonl'
        before = path.read_bytes()
        self.assertTrue(self.approve(*DECISIONS[3])['unchanged'])
        self.assertEqual(path.read_bytes(), before)
        error = self.approve(*DECISIONS[2], options=(*OWNER, '--expect-prior', '000'), code=2)
        self.assertIn('latest revision 001', error)
        self.assertIn('in codex: yes', error)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(before.splitlines()), 9)

    def test_twelve_decision_replay_and_movie_log(self):
        self.replay()
        state = self.state()
        self.assertEqual(state['next_step'], '06')
        self.assertTrue(state['example'])
        for step, *_ in DECISIONS:
            self.assertEqual(state['steps'][step]['status'], 'approved')
        self.assertEqual(state['steps']['06']['status'], 'open')
        self.assertEqual(state['steps']['10']['status'], 'open')
        self.assertEqual(sum(slot['step'] == '06' for slot in state['empty_slots']), 6)
        self.assertEqual([slot['path'] for slot in state['empty_slots'] if slot['step'] == '10'],
                         ['09_clips/C02/first_frame.png'])
        self.assertEqual(state['pending_jobs'], [])
        output = (self.root / 'movie_log.html').read_text()
        parser = Page()
        parser.feed(output)
        self.assertEqual(json.loads(''.join(parser.embedded))['state'], state)
        self.assertEqual(parser.blocking_rows - 1, 6)
        self.assertGreater(check.verify_links(self.root), 12)
        for marker in ('Example data', 'S03', 'P004', 'P005', 'P006', 'T001', 'L001',
                       'Q003', '284', 'Request frames', '124', 'fully_preserved'):
            self.assertIn(marker, output)

    def test_rebuild_determinism_and_json_escape(self):
        self.approve(*DECISIONS[0], options=('--owner-note', '</script><b>example</b>',
                                             '--host', 'codex', '--model', 'test'))
        paths = [self.root / name for name in ('state.json', 'movie_log.html')]
        saved = [path.read_bytes() for path in paths]
        for path in paths:
            path.unlink()
        self.cli('rebuild')
        self.assertEqual([path.read_bytes() for path in paths], saved)
        parser = Page()
        parser.feed(paths[1].read_text())
        self.assertEqual(json.loads(''.join(parser.embedded))['approvals'][0]['owner_note'],
                         '</script><b>example</b>')

    def test_retry_after_freeze_before_log(self):
        namespace = argparse.Namespace(step='01', item=None, command='approve',
                                       files=DECISIONS[0][1:], host='codex', model='test',
                                       owner_note='yes')
        with patch.object(approve, 'append', side_effect=OSError('simulated interrupted append')):
            with self.assertRaisesRegex(OSError, 'simulated'):
                approve.decision(self.root, namespace, [], [], '000')
        frozen = self.root / '01_direction' / 'rev' / '001' / 'direction.json'
        before = frozen.stat().st_ino
        self.assertFalse((self.root / 'log' / 'approvals.jsonl').exists())
        self.assertEqual(self.approve(*DECISIONS[0])['revision'], '001')
        self.assertEqual(frozen.stat().st_ino, before)

    def test_same_name_replacement_and_reopen_invalidate_inputs(self):
        for step, *paths in DECISIONS[:5]:
            self.approve(step, *paths)
        image = '04_bible/character/CHR_lion/candidates/lion.png'
        path = self.root / image
        path.parent.mkdir()
        path.write_bytes(b'first image')
        choose = ('select', '--sheet', 'CHR_lion', '--file', image, *OWNER)
        self.cli(*choose)
        self.approve(*DECISIONS[5])
        self.assertEqual(self.state()['steps']['07']['status'], 'approved')
        path.write_bytes(b'replacement image')
        self.cli(*choose)
        self.assertEqual(self.state()['steps']['07']['status'], 'stale')
        self.assertIn('superseded', self.state()['stale'][0]['reason'])
        self.cli('reopen', '--step', '04', *OWNER)
        self.assertEqual(self.state()['steps']['04']['status'], 'open')
        self.assertEqual(self.state()['steps']['05']['status'], 'stale')

    def test_invalid_input_and_pending_jobs(self):
        source = '09_clips/C02/refs.json'
        data = json.loads((self.root / source).read_text())
        data['pad_tail_frames'] += 1
        (self.root / source).write_text(json.dumps(data))
        self.assertIn('padding', self.approve('09', source, code=2))
        outside = self.root.parent / 'outside.md'
        outside.write_text('never approve')
        (self.root / '00_brief' / 'linked.md').symlink_to(outside)
        self.assertIn('escaping', self.approve('01', '00_brief/linked.md', code=2))
        command = ('job', '--item', 'C02/T002', '--provider', 'h3-local', '--job-id', '123')
        request = '09_clips/C02/h3.prompt.txt'
        self.cli(*command, '--status', 'submitted', '--request', request, '--seed', '1234')
        self.assertEqual(self.state()['pending_jobs'][0]['request'], request)
        result = self.cli(*command, '--status', 'finished')
        self.assertEqual(result['seed'], 1234)
        self.assertEqual(self.state()['pending_jobs'], [])


class SpecTest(unittest.TestCase):
    def test_example_json_files(self):
        for path in sorted(EXAMPLE.rglob('*.json')):
            with self.subTest(path=path.name):
                schema.validate(json.loads(path.read_text()), schema.FILE_SCHEMAS[path.name])

    def test_missing_config_and_optional_tool(self):
        template = json.loads((ROOT / 'config' / 'local.example.json').read_text())
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'local.json'
            with self.assertRaisesRegex(schema.Refusal, 'schema_version, productions_root, tools'):
                config.load_config(path=path)
            path.write_text(json.dumps(template))
            with self.assertRaisesRegex(schema.Refusal, 'tool unavailable'):
                config.load_config('missing', path=path)
            with patch.dict('os.environ', {'OPENAI_API_KEY': 'secret-token'}):
                self.assertEqual(config.load_config('image/gpt-image', path=path)['api_key_env'],
                                 'OPENAI_API_KEY')

    def test_scan_catches_external_dependency_and_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'bad.py'
            path.write_text('import third_party\n' + f'folder = "{"/" + "home"}/name"\n' +
                            f'escape = "{".." + "/"}sibling"\n')
            count, hits = check.scan(Path(temp))
            self.assertEqual(count, 1)
            self.assertEqual({line for _, line, _ in hits}, {1, 2, 3})


if __name__ == '__main__':
    unittest.main()

"""Exercise the exact example replay and the recovery and validation contracts."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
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
    ('07', '07_clips/timing.json', '07_clips/clip_plan.json'),
    ('08', '08_blender/blender_brief.md', '08_blender/cut_list.json'),
    ('09', '09_first_frames/C02/first_frame.prompt.md'),
    ('10', '10_takes/C02/refs.json', '10_takes/C02/h3.prompt.txt'),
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
        item = ('--item', 'C02') if step in ('09', '10') else ()
        return self.cli('approve', '--step', step, *item, '--files', *files, *options, code=code)

    def state(self):
        return json.loads((self.root / 'state.json').read_text())

    def replay(self):
        for step, *paths in DECISIONS:
            self.approve(step, *paths)
        self.cli('job', '--item', 'C02/T001', '--provider', 'h3-local', '--job-id',
                 'EXAMPLE-0001', '--status', 'finished', '--request',
                 '10_takes/C02/discarded/T001/h3.prompt.txt')
        self.cli('reject', '--step', '10', '--item', 'C02/T001', '--reason',
                 '10_takes/C02/discarded/T001/reason.md', *OWNER)
        path = self.root / 'log' / 'approvals.jsonl'
        before = path.read_bytes()
        self.assertTrue(self.approve(*DECISIONS[3])['unchanged'])
        self.assertEqual(path.read_bytes(), before)
        error = self.approve(*DECISIONS[2], options=(*OWNER, '--expect-prior', '000'), code=2)
        self.assertIn('latest revision 001', error)
        self.assertIn('in codex: yes', error)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(before.splitlines()), 10)

    def test_twelve_decision_replay_and_movie_log(self):
        self.replay()
        state = self.state()
        self.assertEqual(state['next_step'], '06')
        self.assertTrue(state['example'])
        for step, *_ in DECISIONS[:7]:
            self.assertEqual(state['steps'][step]['status'], 'approved')
        self.assertEqual(state['steps']['06']['status'], 'open')
        self.assertEqual(state['steps']['09']['status'], 'open')
        self.assertEqual(state['steps']['10']['items']['C02']['status'], 'approved')
        self.assertEqual(sum(slot['step'] == '06' for slot in state['empty_slots']), 6)
        self.assertEqual([slot['path'] for slot in state['empty_slots'] if slot['step'] == '09'],
                         ['09_first_frames/C02/first_frame.png'])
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

    def test_same_outputs_with_changed_inputs_creates_revision(self):
        self.approve(*DECISIONS[0])
        self.approve(*DECISIONS[1])
        (self.root / DECISIONS[0][1]).write_text('Revised brief')
        self.approve(*DECISIONS[0])
        self.assertEqual(self.state()['steps']['02']['status'], 'stale')
        result = self.approve(*DECISIONS[1])
        self.assertEqual(result['revision'], '002')
        self.assertEqual(result['outputs'][0]['sha256'],
                         approve.digest((self.root / DECISIONS[1][1]).read_bytes()))
        self.assertEqual(self.state()['steps']['02']['status'], 'approved')
        self.assertTrue(self.approve(*DECISIONS[1])['unchanged'])

    def test_storyboard_panel_cites_frozen_sheet_selection(self):
        for step, *paths in DECISIONS[:5]:
            self.approve(step, *paths)
        image = '04_bible/character/CHR_lion/candidates/lion.png'
        path = self.root / image
        path.parent.mkdir()
        path.write_bytes(b'first image')
        panel = '05_storyboard/P004.png'
        (self.root / panel).write_bytes(b'panel image')
        command = ('approve', '--step', '06', '--item', 'P004', '--files', panel, *OWNER)
        self.cli(*command)
        choose = ('select', '--sheet', 'CHR_lion', '--file', image, *OWNER)
        chosen = self.cli(*choose)
        first = self.cli(*command)
        self.assertEqual(first['revision'], '002')
        self.assertTrue(all(file in first['inputs'] for file in chosen['outputs']))
        self.assertEqual(self.state()['steps']['06']['items']['P004']['status'], 'approved')
        path.write_bytes(b'replacement at the same name')
        replacement = self.cli(*choose)
        self.assertEqual(self.state()['steps']['06']['items']['P004']['status'], 'stale')
        second = self.cli(*command)
        self.assertEqual(second['revision'], '003')
        self.assertTrue(all(file in second['inputs'] for file in replacement['outputs']))
        self.assertEqual(self.state()['steps']['06']['items']['P004']['status'], 'approved')

    def test_first_frame_and_take_start_at_own_revision_001(self):
        self.replay()
        first_frame = '09_first_frames/C02/first_frame.png'
        (self.root / first_frame).write_bytes(b'first frame')
        decision = ('approve', '--step', '09', '--item', 'C02', '--files', first_frame,
                    '09_first_frames/C02/first_frame.prompt.md', *OWNER)
        result = self.cli(*decision)
        self.assertEqual(result['revision'], '002')
        self.assertIn('09_first_frames/C02/rev/002/first_frame.png', [out['path'] for out in result['outputs']])
        self.assertEqual(self.state()['steps']['09']['status'], 'approved')
        self.assertTrue(self.cli(*decision)['unchanged'])
        take = self.root / '10_takes/C02/T001/rev/001'
        self.assertEqual({path.name for path in take.iterdir()},
                         {'reason.md', 'seed.txt', 'h3.prompt.txt'})
        self.assertTrue((self.root / '10_takes/C02/rev/001/refs.json').is_file())
        page = (self.root / 'movie_log.html').read_text()
        self.assertIn('<td>T001</td><td>discarded</td>', page)

    def test_movie_log_clamps_cues_and_shows_carrying_dialogue(self):
        self.replay()
        page = (self.root / 'movie_log.html').read_text()
        def shot(ident):
            return page.split(f'<article id="{ident}">', 1)[1].split('</article>', 1)[0]

        self.assertIn('<td>0–503</td><td>0–119 (continues)</td>', shot('S03'))
        self.assertIn('<td>0–252</td><td>0–12 (continues)</td>', shot('S03'))
        self.assertIn('<td>284</td><td>44</td>', shot('S03'))
        self.assertIn('<td>384–444</td><td>24–47 (continues)</td>', shot('S04'))
        self.assertIn('<td>384–444</td><td>0–36 (continues)</td>', shot('S05'))

    def test_example_job_refuses_missing_request(self):
        error = self.cli('job', '--item', 'C02/T001', '--provider', 'h3-local', '--job-id',
                         'NO-REQUEST', '--status', 'finished', code=2)
        self.assertIn('first job record requires --request', error)
        self.assertFalse((self.root / 'log/jobs.jsonl').exists())

    def test_invalid_input_and_pending_jobs(self):
        source = '10_takes/C02/refs.json'
        data = json.loads((self.root / source).read_text())
        data['pad_tail_frames'] += 1
        (self.root / source).write_text(json.dumps(data))
        self.assertIn('padding', self.approve('10', source, code=2))
        outside = self.root.parent / 'outside.md'
        outside.write_text('never approve')
        (self.root / '00_brief' / 'linked.md').symlink_to(outside)
        self.assertIn('escaping', self.approve('01', '00_brief/linked.md', code=2))
        command = ('job', '--item', 'C02/T002', '--provider', 'h3-local', '--job-id', '123')
        request = '10_takes/C02/h3.prompt.txt'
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
            template['productions_root'] = str(path.parent / 'productions')
            template['tools'].pop('comfyui')
            template['tools'].pop('h3')
            path.write_text(json.dumps(template))
            with self.assertRaisesRegex(schema.Refusal, 'tool missing is not configured'):
                config.load_config('missing', path=path)
            with patch.dict('os.environ', {'OPENAI_API_KEY': 'secret-token'}):
                self.assertEqual(config.load_config('image/gpt-image', path=path)['api_key_env'],
                                 'OPENAI_API_KEY')

    def test_refuses_bad_tools_and_unedited_path_placeholders(self):
        template = json.loads((ROOT / 'config' / 'local.example.json').read_text())
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'local.json'
            original = json.dumps(template)
            path.write_text(original)
            with self.assertRaisesRegex(schema.Refusal, 'productions_root must be an absolute path'):
                config.load_config(path=path)
            template['productions_root'] = str(path.parent / 'productions')
            path.write_text(json.dumps(template))
            self.assertEqual(config.load_config(path=path), template)
            self.assertTrue(Path(template['productions_root']).is_dir())
            with self.assertRaisesRegex(schema.Refusal, 'tool h3 is not configured'):
                config.load_config('h3', path=path)
            template['tools'] = []
            path.write_text(json.dumps(template))
            with self.assertRaisesRegex(schema.Refusal, 'tools must be an object'):
                config.load_config(path=path)

    def test_relocation_falls_back_and_refuses_if_both_probes_fail(self):
        failure = subprocess.CompletedProcess([], 1, '', 'probe failed')
        success = subprocess.CompletedProcess([], 0, '', '')
        commands = patch.object(check, 'isolation_commands', return_value=[['bwrap'], ['unshare']])
        with tempfile.TemporaryDirectory() as temp, commands:
            root = Path(temp)
            path = root / 'repo/scripts/build_log.py'
            path.parent.mkdir(parents=True)
            path.touch()
            with patch.object(check.subprocess, 'run', side_effect=[failure, success, success]) as run:
                output = StringIO()
                with redirect_stdout(output):
                    self.assertTrue(check.isolated(root, None))
                self.assertIn('PASS unshare isolation probe', output.getvalue())
                self.assertEqual([call.args[0][0] for call in run.call_args_list],
                                 ['bwrap', 'unshare', 'unshare'])
            tests = root / 'repo/tests'
            tests.mkdir()
            (tests / 'test_replay.py').touch()
            with patch.object(check.subprocess, 'run', side_effect=[success, failure, success]) as run:
                with redirect_stdout(StringIO()):
                    self.assertFalse(check.isolated(root, None))
                self.assertEqual([call.kwargs['timeout'] for call in run.call_args_list], [10, 300, 120])
            with patch.object(check.subprocess, 'run', side_effect=[failure, failure]):
                output = StringIO()
                with redirect_stdout(output):
                    self.assertFalse(check.isolated(root, None))
                self.assertIn('FAIL isolation unavailable', output.getvalue())

    def test_dialogue_continues_only_into_the_next_shot(self):
        path = EXAMPLE / '07_clips/timing.json'
        timing = json.loads(path.read_text())
        schema.validate(timing, 'timing')
        line = next(line for line in timing['lines'] if line['id'] == 'L002')
        line['continues_into'] = 'S03'
        with self.assertRaisesRegex(schema.Refusal, 'continuation must be the next shot'):
            schema.validate(timing, 'timing')
        line['continues_into'] = 'S05'
        line['master_end'] = 407
        with self.assertRaisesRegex(schema.Refusal, 'line ends outside'):
            schema.validate(timing, 'timing')
        line['master_end'] = 444
        line['master_start'] = 408
        with self.assertRaisesRegex(schema.Refusal, 'line starts outside'):
            schema.validate(timing, 'timing')

    def test_merged_frame_counts_and_tail_renders(self):
        board = json.loads((EXAMPLE / '03_shotboard/shotboard.json').read_text())
        cuts = json.loads((EXAMPLE / '08_blender/cut_list.json').read_text())
        frame_counts = {shot['id']: shot['intended_frames'] for shot in board['shots']}
        clip_frames = {clip['clip']: sum(frame_counts[shot] for shot in clip['shots'])
                       for clip in board['clip_plan']}
        tail = {shot['id']: shot['tail_render_frames'] for shot in cuts['shots']
                if 'tail_render_frames' in shot}
        self.assertEqual((clip_frames['C03'], clip_frames['C03'] + tail['S05'], tail['S05']),
                         (144, 158, 14))
        self.assertEqual((clip_frames['C02'], clip_frames['C02'] + tail['S03'], tail['S03']),
                         (120, 124, 4))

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

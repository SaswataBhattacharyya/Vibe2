"""Verify production setup, profile resolution, beat coverage and image slots."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_step_one as step_one
from _profiles import read_profile
import new_production
import profile as profiles

ROOT = step_one.ROOT
SCHEMA = step_one.schema


class ProductionSetupTest(unittest.TestCase):
    def test_seed_step_one_and_two_as_new_production(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'my-film'
            result = subprocess.run(
                [sys.executable, 'scripts/new_production.py', 'my-film', '--path', str(folder),
                 '--from-example', 'lion-and-mouse', '--steps', '01,02'],
                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {
                'production': str(folder), 'seeded_steps': ['01', '02']})
            state = json.loads((folder / 'state.json').read_text())
            self.assertEqual(state['next_step'], '01')
            self.assertNotIn('example', state)
            self.assertNotIn('Example data', (folder / 'movie_log.html').read_text())
            self.assertFalse((folder / 'log/approvals.jsonl').exists())
            self.assertFalse((folder / '03_shotboard').exists())
            self.assertFalse(list(folder.rglob('rev')))
            for file in folder.glob('0*/*'):
                if file.suffix == '.md':
                    self.assertNotIn('EXAMPLE DATA', file.read_text())
                else:
                    self.assertNotIn('example', json.loads(file.read_text()))
            with self.assertRaisesRegex(SCHEMA.Refusal, 'not an empty folder'):
                new_production.create('my-film', folder)

    def test_default_root_from_config(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(new_production, 'load_config', return_value={'productions_root': temp}):
                result = new_production.create('my-film')
            folder = root / 'my-film'
            self.assertEqual(result, {'production': str(folder), 'seeded_steps': []})
            self.assertTrue((folder / 'movie_log.html').is_file())

    def test_config_accepts_unused_tools_and_refuses_bad_root(self):
        template = json.loads((ROOT / 'config' / 'local.example.json').read_text())
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'config.json'
            template['productions_root'] = 'relative'
            path.write_text(json.dumps(template))
            with self.assertRaisesRegex(SCHEMA.Refusal, 'absolute path'):
                step_one.config.load_config(path=path)
            template['productions_root'] = str(path.parent / 'productions')
            template['tools']['h3'] = None
            template['tools']['comfyui']['input_dir'] = None
            template['tools']['comfyui'].pop('output_dir')
            path.write_text(json.dumps(template))
            self.assertEqual(step_one.config.load_config(path=path), template)
            self.assertTrue(Path(template['productions_root']).is_dir())
            self.assertIsNone(step_one.config.load_config('comfyui', path=path)['input_dir'])
            with self.assertRaisesRegex(SCHEMA.Refusal, 'tool h3 is not configured'):
                step_one.config.load_config('h3', path=path)


class ProfileSchemaTest(unittest.TestCase):
    def test_all_profiles_validate_and_style_parents_exist(self):
        items = list(profiles.catalog())
        types = {item['id'] for item in items if item['layer'] == 'type'}
        self.assertEqual({item['layer'] for item in items}, {'type', 'style', 'look'})
        for item in items:
            if item['layer'] == 'style':
                style = read_profile(
                    ROOT / 'profiles' / 'styles' / item['id'] / 'style.json', 'style', item['id'])
                self.assertIn(style['parent_type'], types)
        self.assertEqual({item['version'] for item in items}, {'0.2.0'})
        archives = list((ROOT / 'profiles').glob('**/versions/0.1.0/*.json'))
        self.assertEqual(len(archives), len(items))
        for path in archives:
            data = json.loads(path.read_text())
            SCHEMA.validate(data, 'profile_' + data['layer'])
            self.assertEqual(data['version'], '0.1.0')

    def test_schemas_reject_mixed_layers_and_invalid_ranges(self):
        style = json.loads((ROOT / 'profiles/styles/movie/suspense/style.json').read_text())
        with self.assertRaisesRegex(SCHEMA.Refusal, 'unexpected field image_prompt'):
            SCHEMA.validate({**style, 'image_prompt': {}}, 'profile_style')
        look = json.loads((ROOT / 'profiles/looks/anime/look.json').read_text())
        with self.assertRaisesRegex(SCHEMA.Refusal, 'unexpected field camera'):
            SCHEMA.validate({**look, 'camera': {}}, 'profile_look')
        for invalid in ([144, 48], [48, 144, 160], [48, 120.5]):
            with self.subTest(invalid=invalid), self.assertRaises(SCHEMA.Refusal):
                SCHEMA.validate({**style, 'shot_length_frames': {'typical': invalid}}, 'profile_style')

    def test_type_schema_rejects_reversed_growth_and_music_ducking_ranges(self):
        path = ROOT / 'profiles/types/movie/profile.json'
        for field in ('slow push.growth_pct', 'music_ducking_db_under_dialogue'):
            with self.subTest(field=field):
                data = json.loads(path.read_text())
                if field.endswith('growth_pct'):
                    data['camera']['movement_scale']['slow push']['growth_pct'] = [20.5, 8]
                else:
                    data['sound'][field] = [-8, -20]
                with self.assertRaisesRegex(SCHEMA.Refusal, field + ' minimum exceeds maximum'):
                    SCHEMA.validate(data, 'profile_type')


class StepThreeTest(unittest.TestCase):
    setUp = step_one.ProductionTest.setUp
    cli = step_one.ProductionTest.cli
    state = step_one.ProductionTest.state
    approve = step_one.ProductionTest.approve

    def snapshots(self):
        return {path.relative_to(self.root): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()}

    def run_script(self, script, *args, code=0):
        before = self.snapshots()
        result = subprocess.run([sys.executable, f'scripts/{script}.py', *map(str, args)],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(self.snapshots(), before)
        return json.loads(result.stdout)

    def test_resolve_merges_layers_and_limits_overrides_to_shot_and_scene(self):
        direction_path = self.root / '01_direction/direction.json'
        direction = json.loads(direction_path.read_text())
        direction['overrides'].append({
            'id': 'OV02', 'rule': 'Use this scene rule', 'reason': 'Scene override',
            'applies_to': ['SC01'],
        })
        direction_path.write_text(json.dumps(direction))
        for decision in step_one.DECISIONS[:3]:
            self.approve(*decision)
        direction_path.write_text('{}')
        result = self.run_script('profile', 'resolve', self.root, '--shot', 'S03', '--json')
        movie = json.loads((ROOT / 'profiles/types/movie/versions/0.1.0/profile.json').read_text())
        suspense = json.loads((ROOT / 'profiles/styles/movie/suspense/versions/0.1.0/style.json').read_text())
        look = json.loads((ROOT / 'profiles/looks/realistic/versions/0.1.0/look.json').read_text())
        self.assertEqual(result['shot_length_frames'], {**movie['shot_length_frames'], 'typical': [48, 144]})
        self.assertEqual(result['cut_motivation_rules'],
                         movie['cut_motivation_rules'] + suspense['cut_motivation_rules'])
        self.assertEqual(result['story'], movie['story'])
        self.assertEqual(result['image_prompt'], look['image_prompt'])
        self.assertEqual(result['_sources']['shot_length_frames'], 'movie/suspense@0.1.0')
        self.assertEqual(result['_sources']['image_prompt'], 'realistic@0.1.0')
        self.assertEqual(result['_sources']['anti_patterns'],
                         ['movie@0.1.0', 'movie/suspense@0.1.0', 'realistic@0.1.0'])
        self.assertEqual(result['_sources']['cut_motivation_rules'], ['movie@0.1.0', 'movie/suspense@0.1.0'])
        self.assertEqual(result['layers']['type']['id'], 'movie')
        self.assertEqual(result['layers']['style']['id'], 'movie/suspense')
        self.assertEqual(result['layers']['look']['id'], 'realistic')
        self.assertNotIn('track', result['camera']['movement_scale'])
        self.assertNotIn('action_timing_floor_frames', result)
        self.assertTrue({'id', 'version', 'layer', 'summary'}.isdisjoint(result))
        self.assertEqual([item['id'] for item in result['overrides']], ['OV01', 'OV02'])
        unrelated = self.run_script('profile', 'resolve', self.root, '--shot', 'S99', '--json')
        self.assertEqual(unrelated['overrides'], [])

    def test_resolve_refuses_a_version_mismatch(self):
        path = self.root / '01_direction/direction.json'
        data = json.loads(path.read_text())
        data['style']['version'] = '0.3.0'
        path.write_text(json.dumps(data))
        self.approve(*step_one.DECISIONS[0])
        result = self.run_script('profile', 'resolve', self.root, '--json', code=2)
        self.assertIn('version mismatch for movie/suspense', result['error'])

    def test_resolve_020_fields_and_independent_version_pins(self):
        path = self.root / '01_direction/direction.json'
        direction = json.loads(path.read_text())
        for layer in ('type', 'style', 'look'):
            direction[layer]['version'] = '0.2.0'
        path.write_text(json.dumps(direction))
        self.approve(*step_one.DECISIONS[0])
        result = self.run_script('profile', 'resolve', self.root, '--json')
        self.assertEqual(result['holds']['eye_line_to_reaction_frames'], [12, 36])
        self.assertEqual(result['camera']['movement_scale']['track']['growth_pct'], 0)
        self.assertIn('track', result['camera']['movement_vocabulary'])
        self.assertIn('setup_rule', result['coverage'])
        self.assertIn('dialogue_reaction_rule', result['coverage'])
        self.assertIn('cue_legend', result['sound'])
        self.assertEqual(result['action_timing_floor_frames']['paw_strike_lift_to_contact'], 10)
        direction['type']['version'] = '0.1.0'
        path.write_text(json.dumps(direction))
        self.approve(*step_one.DECISIONS[0])
        result = self.run_script('profile', 'resolve', self.root, '--json')
        self.assertNotIn('track', result['camera']['movement_scale'])
        self.assertEqual(result['layers']['style']['version'], '0.2.0')

    def current_board(self):
        path = self.root / '03_shotboard/shotboard.json'
        board = json.loads(path.read_text())
        board.pop('example')
        detailed = next(shot for shot in board['shots'] if 'framing' in shot)
        for shot in board['shots']:
            shot['framing'] = {**detailed['framing'], 'setup': 'A'}
        detailed['camera']['move'] = 'push'
        detailed['cues'] = ['Q001', 'Q002']
        board['sound_cues'] = {'Q001': {'kind': 'hard', 'shot': detailed['id'], 'frame': 12},
                               'Q002': {'kind': 'soft'}}
        return path, board

    def test_beat_validation_reads_approved_brief_and_checks_both_directions(self):
        brief = self.root / '00_brief/brief.md'
        brief.write_text('| B01 | First beat |\n| B02 | Second beat |\n')
        for decision in step_one.DECISIONS[:2]:
            self.approve(*decision)
        brief.write_text('| B03 | Unapproved change |\n')
        path, board = self.current_board()
        path.write_text(json.dumps(board))
        result = self.cli('approve', '--step', '03', '--files', '03_shotboard/shotboard.json',
                          *step_one.OWNER, code=2)
        self.assertIn('missing brief beats B01, B02', result)
        shot = board['shots'][0]
        shot['beats'] = ['B01', 'B02']
        shot_id = shot['id']
        for beats, error in ((['B01', 'B02'], 'missing beat_exception'),
                             (['B01', 'B01'], 'duplicate beats')):
            shot['beats'] = beats
            path.write_text(json.dumps(board))
            result = self.cli('approve', '--step', '03', '--files', '03_shotboard/shotboard.json',
                              *step_one.OWNER, code=2)
            self.assertIn(error, result)

        shot['beats'] = ['B01', 'B02']
        shot['beat_exception'] = 'A single action carries both beats.'
        for beat_map, error in (({'B01': [shot_id]}, 'missing brief beats B02'),
                                ({'B01': [shot_id], 'B02': ['S99']}, 'beats disagree with beat_map')):
            board['beat_map'] = beat_map
            path.write_text(json.dumps(board))
            result = self.cli('approve', '--step', '03', '--files', '03_shotboard/shotboard.json',
                              *step_one.OWNER, code=2)
            self.assertIn(error, result)
        board['beat_map']['B02'] = [shot_id]
        path.write_text(json.dumps(board))
        self.approve(*step_one.DECISIONS[2])
        self.assertEqual(self.state()['steps']['03']['status'], 'approved')

    def test_partial_brief_requires_exactly_the_approved_scope(self):
        direction_path = self.root / '01_direction/direction.json'
        direction = json.loads(direction_path.read_text())
        direction['scope_beats'] = ['B02', 'B02']
        with self.assertRaisesRegex(SCHEMA.Refusal, 'duplicate scope_beats'):
            SCHEMA.validate(direction, 'direction')
        direction['scope_beats'] = ['bad']
        with self.assertRaises(SCHEMA.Refusal):
            SCHEMA.validate(direction, 'direction')
        direction['scope_beats'] = ['B02']
        direction_path.write_text(json.dumps(direction))
        (self.root / '00_brief/brief.md').write_text('| B01 | One |\n| B02 | Two |\n| B03 | Three |\n')
        for decision in step_one.DECISIONS[:2]:
            self.approve(*decision)
        direction['scope_beats'] = ['B03']
        direction_path.write_text(json.dumps(direction))
        path, board = self.current_board()
        board['shots'][0]['beats'] = ['B02']
        shot_id = board['shots'][0]['id']
        for beat_map, error in (({}, 'missing scoped beats B02'),
                                ({'B02': [shot_id], 'B03': [shot_id]}, 'out-of-scope beats B03')):
            board['beat_map'] = beat_map
            path.write_text(json.dumps(board))
            result = self.cli('approve', '--step', '03', '--files', '03_shotboard/shotboard.json',
                              *step_one.OWNER, code=2)
            self.assertIn(error, result)
        board['beat_map'] = {'B02': [shot_id]}
        path.write_text(json.dumps(board))
        self.approve(*step_one.DECISIONS[2])
        with self.assertRaisesRegex(SCHEMA.Refusal, 'unknown brief beats B99'):
            SCHEMA.shotboard_beats(board, '| B02 | Two |', ['B99'])

    def test_shotboard_setup_budget_and_move_follow_frozen_type(self):
        for decision in step_one.DECISIONS[:2]:
            self.approve(*decision)
        path, board = self.current_board()
        detailed = next(shot for shot in board['shots'] if 'camera' in shot)
        for key, value, error in (('setup', None, 'missing framing.setup'),
                                  ('setup', 'AB', 'framing.setup: invalid format'),
                                  ('move', 'dolly', 'outside the resolved vocabulary'),
                                  ('move', 'track', 'outside the resolved vocabulary')):
            with self.subTest(key=key, value=value):
                container = detailed['framing' if key == 'setup' else 'camera']
                original = container.pop(key)
                if value is not None:
                    container[key] = value
                if key == 'setup':
                    with self.assertRaisesRegex(SCHEMA.Refusal, error):
                        SCHEMA.validate(board, 'shotboard')
                else:
                    path.write_text(json.dumps(board))
                    result = self.cli('approve', '--step', '03', '--files', '03_shotboard/shotboard.json',
                                      *step_one.OWNER, code=2)
                    self.assertIn(error, result)
                container[key] = original
        detailed['camera'].update(move='pull', growth_pct=-20)
        for number in (6, 7):
            shot_id = f'S{number:02}'
            board['shots'].append({**board['shots'][0], 'id': shot_id})
            board['order'].append(shot_id)
            board['clip_plan'][-1]['shots'].append(shot_id)
        for shot, letter in zip(board['shots'], 'ABCDEFG'):
            shot['framing'] = {**shot['framing'], 'setup': letter}
        path.write_text(json.dumps(board))
        result = self.cli('approve', '--step', '03', '--files', '03_shotboard/shotboard.json',
                          *step_one.OWNER, code=2)
        self.assertIn('SC01: 7 setups exceeds the limit of 6', result)
        board['scenes'].append({**board['scenes'][0], 'id': 'SC02'})
        board['shots'][-1]['scene'] = 'SC02'
        path.write_text(json.dumps(board))
        self.approve(*step_one.DECISIONS[2])
        direction_path = self.root / '01_direction/direction.json'
        direction = json.loads(direction_path.read_text())
        direction['type']['version'] = '0.2.0'
        direction_path.write_text(json.dumps(direction))
        self.approve(*step_one.DECISIONS[0])
        self.approve(*step_one.DECISIONS[1])
        detailed['camera'].update(move='track', growth_pct=0)
        path.write_text(json.dumps(board))
        self.approve(*step_one.DECISIONS[2])

    def test_camera_growth_requires_the_sign_in_the_approved_movement_scale(self):
        direction_path = self.root / '01_direction/direction.json'
        direction = json.loads(direction_path.read_text())
        direction['type']['version'] = '0.2.0'
        direction_path.write_text(json.dumps(direction))
        for decision in step_one.DECISIONS[:2]:
            self.approve(*decision)
        path, board = self.current_board()
        camera = next(shot['camera'] for shot in board['shots'] if 'camera' in shot)
        camera.pop('growth_pct')
        for move, valid, wrong in (('push', 1, (-1, 0)), ('pull', -1, (0, 1)),
                                   ('locked', 0, (-1, 1)), ('track', 0, (-1, 1))):
            camera['move'] = move
            for growth in (None, *wrong, valid):
                with self.subTest(move=move, growth=growth):
                    camera.pop('growth_pct', None)
                    if growth is not None:
                        camera['growth_pct'] = growth
                    path.write_text(json.dumps(board))
                    if growth == valid:
                        self.approve(*step_one.DECISIONS[2])
                    else:
                        result = self.approve(*step_one.DECISIONS[2], code=2)
                        error = 'needs growth_pct' if growth is None else 'growth_pct sign conflicts'
                        self.assertIn(error, result)

    def test_shotboard_sound_cues_require_legend_and_valid_hard_positions(self):
        _, board = self.current_board()
        legend = board.pop('sound_cues')
        with self.assertRaisesRegex(SCHEMA.Refusal, 'missing sound_cues legend'):
            SCHEMA.validate(board, 'shotboard')
        board['sound_cues'] = legend
        original = legend.pop('Q001')
        with self.assertRaisesRegex(SCHEMA.Refusal, 'Q001 is missing from sound_cues'):
            SCHEMA.validate(board, 'shotboard')
        for cue, error in (({'kind': 'hard', 'shot': 'S03'}, 'needs a shot and frame'),
                           ({'kind': 'hard', 'frame': 0}, 'needs a shot and frame'),
                           ({**original, 'frame': 120}, 'frame is outside'),
                           ({**original, 'shot': 'S99'}, 'frame is outside')):
            legend['Q001'] = cue
            with self.subTest(cue=cue), self.assertRaisesRegex(SCHEMA.Refusal, error):
                SCHEMA.validate(board, 'shotboard')
        legend['Q001'] = original
        SCHEMA.validate(board, 'shotboard')
        board['shots'][0]['cues'] = ['Q001']
        with self.assertRaisesRegex(SCHEMA.Refusal, 'S01: Q001 belongs to S03'):
            SCHEMA.validate(board, 'shotboard')

    def test_hard_cue_must_be_listed_on_its_own_shot(self):
        _, board = self.current_board()
        shot = next(shot for shot in board['shots'] if shot['id'] == board['sound_cues']['Q001']['shot'])
        shot['cues'].remove('Q001')
        with self.assertRaisesRegex(SCHEMA.Refusal, 'S03: hard cue Q001 is missing from cues'):
            SCHEMA.validate(board, 'shotboard')
        shot['cues'].append('Q001')
        SCHEMA.validate(board, 'shotboard')

    def test_slots_and_state_share_empty_results_and_report_other_issues(self):
        for decision in step_one.DECISIONS[:5]:
            self.approve(*decision)
        folder = '04_bible/character/CHR_mouse'
        candidate = f'{folder}/candidates/mouse.png'
        path = self.root / candidate
        path.parent.mkdir()
        path.write_bytes(b'candidate')
        orphan = '05_storyboard/P999.png'
        (self.root / orphan).write_bytes(b'orphan')
        report = self.run_script('check_slots', self.root, '--json', code=3)
        self.assertEqual(report['06']['unselected'], [f'{folder}/selected.json'])
        self.assertEqual(report['06']['orphan'], [orphan])
        self.assertIn('05_storyboard/P004.png', report['06']['empty'])
        self.cli('rebuild')
        self.assertEqual(self.state()['empty_slots'],
                         [{'step': '06', 'path': path} for path in report['06']['empty']])
        self.cli('select', '--sheet', 'CHR_mouse', '--file', candidate, *step_one.OWNER)
        path.write_bytes(b'changed')
        report = self.run_script('check_slots', self.root, '--json', code=3)
        self.assertEqual(report['06']['changed'], [f'{folder}/selected.json'])
        self.assertEqual(report['06']['unselected'], [])
        path.write_bytes(b'candidate')
        for empty in report['06']['empty']:
            target = self.root / empty
            if target.name == 'candidates':
                target.mkdir(exist_ok=True)
                name = target.relative_to(self.root) / 'sheet.png'
                (self.root / name).write_bytes(b'candidate')
                self.cli('select', '--sheet', target.parent.name, '--file', str(name), *step_one.OWNER)
            else:
                target.write_bytes(b'panel')
        self.assertEqual(self.run_script('check_slots', self.root, '--json')['06']['orphan'], [orphan])

    def test_slot_report_flags_overwritten_approved_panel_and_first_frame(self):
        for decision in step_one.DECISIONS:
            self.approve(*decision)
        panel = '05_storyboard/P004.png'
        first_frame = '09_first_frames/C02/first_frame.png'
        for path in (panel, first_frame):
            (self.root / path).write_bytes(b'approved image')
        self.cli('approve', '--step', '06', '--item', 'P004', '--files', panel, *step_one.OWNER)
        self.cli('approve', '--step', '09', '--item', 'C02', '--files', first_frame,
                 '09_first_frames/C02/first_frame.prompt.md', *step_one.OWNER)
        report = self.run_script('check_slots', self.root, '--json', code=3)
        self.assertEqual(report['06']['changed'], [])
        self.assertNotIn('09', report)
        for path in (panel, first_frame):
            (self.root / path).write_bytes(b'replacement image')
        report = self.run_script('check_slots', self.root, '--json', code=3)
        self.assertEqual(report['06']['changed'], [panel])
        self.assertEqual(report['09']['changed'], [first_frame])

    def test_read_only_scripts_do_not_create_bytecode_in_fresh_checkout(self):
        copy = self.root.parent / 'clean-vibe2'
        for folder in ('scripts', 'core', 'profiles'):
            shutil.copytree(ROOT / folder, copy / folder, ignore=shutil.ignore_patterns('__pycache__'))
        for args in (('profile.py', 'list'), ('check_slots.py', str(self.root), '--json')):
            result = subprocess.run([sys.executable, *args], cwd=copy / 'scripts',
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(list(copy.rglob('__pycache__')))

    def test_rejects_unknown_host_and_empty_model_without_writing(self):
        before = self.snapshots()
        result = self.cli('ask', '--step', '01', '--question', 'Which look?',
                          '--host', 'Codex Desktop', '--model', 'test', code=2)
        for allowed in ('claude-code', 'claude-desktop', 'codex', 'antigravity', 'other'):
            self.assertIn(allowed, result)
        result = self.cli('ask', '--step', '01', '--question', 'Which look?',
                          '--host', 'codex', '--model', ' ', code=2)
        self.assertIn('model must not be empty', result)
        self.assertEqual(self.snapshots(), before)

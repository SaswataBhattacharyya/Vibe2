"""Acceptance: a production made through the rev 6 entry points, approved from step 01 to step 12.

The legacy example replay (test_step_one) predates the library and accepts an older shot board; this
test uses a fresh library-1 production, so every approval goes through the new settings, the prompt
traces and the approved-only assembly, the way a real production will.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_step_one as step_one
from test_clips_edit import video

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _schema  # noqa: E402
import audio_post  # noqa: E402
import clips  # noqa: E402
import cue_sheet  # noqa: E402
import edit  # noqa: E402
import new_production  # noqa: E402
import takes  # noqa: E402
import timing  # noqa: E402
import trace  # noqa: E402

H3_SOURCE = '''⟦rule h3@1.0.0#A1⟧
subject_definitions: <Picture 1> the lion and the mouse as in the first frame. ⟦style.normal@1.0.0#camera.movement_rule⟧
[Shot 1] [00:00-00:05] medium two-shot; slow push toward the lion's head as its eye opens. ⟦S03.camera; S03.framing⟧
SOUND: the paw lands exactly on the thump at 1.83 s. ⟦S03.cues⟧
'''


def modern_board(board):
    """The example board with what a non-example board needs: setups, the move vocabulary, the cue legend."""
    board.pop('example', None)
    full = next(shot for shot in board['shots'] if 'framing' in shot)
    for shot in board['shots']:
        shot['framing'] = dict(shot.get('framing') or full['framing'], setup='B' if shot is full else 'A')
        if shot.get('camera', {}).get('move') == 'push-in':
            shot['camera']['move'] = 'push'
    board['sound_cues'] = {
        'Q001': {'kind': 'soft', 'start': ['S01', 0], 'end': ['S05', 95], 'description': 'Forest ambience'},
        'Q002': {'kind': 'soft', 'start': ['S01', 0], 'end': ['S03', 12], 'description': 'Low string pad'},
        'Q003': {'kind': 'hard', 'shot': 'S03', 'frame': 44, 'description': 'Paw thump'}}
    board['profile_versions'] = {layer: 'normal@1.0.0' for layer in ('type', 'style', 'look')}
    return board


class FreshProductionTest(unittest.TestCase):
    def setUp(self):
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
            self.skipTest('ffmpeg and ffprobe are needed')
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name) / 'fresh'
        new_production.create('fresh', self.root, 'lion-and-mouse',
                              ['01', '02', '03', '04', '05', '07', '08', '09', '10'])
        tools = {'path': shutil.which('ffmpeg'), 'ffprobe': shutil.which('ffprobe')}
        patcher = patch.object(timing, 'load_config', return_value=tools)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'approve.py'), str(self.root), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout) if not code else result.stdout + result.stderr

    def approve(self, step, *files, item=None, code=0):
        extra = ('--item', item) if item else ()
        return self.cli('approve', '--step', step, *extra, '--files', *files, *step_one.OWNER, code=code)

    def early_steps(self, board_change=None):
        """Steps 01-05, with the shot board made modern (and changed by board_change)."""
        self.approve('01', '00_brief/brief.md', '01_direction/direction.json', 'project.json')
        self.approve('02', '02_screenplay/screenplay.md')
        path = self.root / '03_shotboard/shotboard.json'
        board = modern_board(json.loads(path.read_text()))
        if board_change:
            board_change(board)
        path.write_text(json.dumps(board))
        result = self.approve('03', '03_shotboard/shotboard.json', '03_shotboard/shotboard.md',
                              code=2 if board_change else 0)
        if board_change:
            return result
        self.approve('04', '04_bible/character/CHR_lion/prompt.md', '04_bible/character/CHR_mouse/prompt.md',
                     '04_bible/location/SET_forest_clearing/prompt.md')
        self.approve('05', '05_storyboard/P004.prompt.md', '05_storyboard/P005.prompt.md',
                     '05_storyboard/P006.prompt.md')
        return None

    def fill_step_06(self):
        """A sheet picked for each bible entry, an image for each panel."""
        for kind, sheet in (('character', 'CHR_lion'), ('character', 'CHR_mouse'),
                            ('location', 'SET_forest_clearing')):
            image = self.root / f'04_bible/{kind}/{sheet}/candidates/{sheet}_01.png'
            image.parent.mkdir(parents=True, exist_ok=True)
            image.write_bytes(f'{sheet} sheet fixture'.encode())
            self.cli('select', '--sheet', sheet, '--file', str(image.relative_to(self.root)), *step_one.OWNER)
        for panel in ('P004', 'P005', 'P006'):
            (self.root / f'05_storyboard/{panel}.png').write_bytes(f'{panel} fixture'.encode())
            self.approve('06', f'05_storyboard/{panel}.png', item=panel)

    def timing_and_plan(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(timing.main(['draft', str(self.root), '--json']), 0)
        clips.write_plan(self.root)
        self.approve('07', '07_clips/timing.json', '07_clips/clip_plan.json')

    def blender_and_first_frame(self):
        cut_list = self.root / '08_blender/cut_list.json'
        data = json.loads(cut_list.read_text())
        data['timing_revision'] = '07_clips/rev/001'
        cut_list.write_text(json.dumps(data))
        self.approve('08', '08_blender/blender_brief.md', '08_blender/cut_list.json')
        self.approve('09', '09_first_frames/C02/first_frame.prompt.md', item='C02')
        (self.root / '09_first_frames/C02/first_frame.png').write_bytes(b'first frame fixture')
        self.approve('09', '09_first_frames/C02/first_frame.png', '09_first_frames/C02/first_frame.prompt.md',
                     item='C02')

    def traced_prompt(self):
        (self.root / '10_takes/C02/h3.src.md').write_text(H3_SOURCE, encoding='utf-8')
        trace.build(self.root, '10_takes/C02/h3.src.md', '10_takes/C02/h3.prompt.txt', 'h3')
        return ('10_takes/C02/refs.json', '10_takes/C02/h3.prompt.txt')

    def approve_takes(self):
        plan = clips.plan(self.root)['clips']
        for entry in plan:
            source = video(self.root.parent / f"{entry['clip']}.mp4", entry['request_frames'])
            take = takes.file_take(self.root, entry['clip'], source, seed=1, job_id='J' + entry['clip'])
            clip, number = take['take'].split('/')
            decided = takes.decide(self.root, clip, number, 'approve')
            self.assertTrue(any(name.endswith('/request.json') for name in decided['files']))
            self.approve('10', *decided['files'], item=take['take'])
        return plan

    def through_step_11(self):
        """A complete Blender-route production up to the approved locked cut; returns the clip plan."""
        self.early_steps()
        self.fill_step_06()
        self.timing_and_plan()
        self.blender_and_first_frame()
        prompt = self.traced_prompt()
        self.approve('10', *prompt, '10_takes/C02/h3.prompt.txt.trace.json', '10_takes/C02/h3.src.md', item='C02')
        plan = self.approve_takes()
        edit.assemble(self.root)
        cue_sheet.export(self.root)
        self.approve('11', edit.LOCKED_CUT, cue_sheet.CUE_SHEET)
        return plan

    def test_new_production_reaches_the_final_film(self):
        project = json.loads((self.root / 'project.json').read_text())
        self.assertEqual(project['preset_format'], 'library-1')
        self.early_steps()
        self.assertTrue((self.root / 'rev/001/project.json').is_file())
        self.fill_step_06()
        self.timing_and_plan()
        self.blender_and_first_frame()
        prompt = self.traced_prompt()
        self.assertIn('has a trace', self.approve('10', *prompt, item='C02', code=2))
        self.approve('10', *prompt, '10_takes/C02/h3.prompt.txt.trace.json', '10_takes/C02/h3.src.md', item='C02')
        plan = self.approve_takes()
        cut = edit.assemble(self.root)
        expected = sum(entry['editorial_frames'] for entry in plan)
        self.assertEqual(cut['frames'], expected)
        cue_sheet.export(self.root)
        self.assertIn('11 not_started', self.approve('12', edit.LOCKED_CUT, code=2))
        self.approve('11', edit.LOCKED_CUT, cue_sheet.CUE_SHEET)
        (self.root / audio_post.SETTINGS).parent.mkdir(parents=True, exist_ok=True)
        (self.root / audio_post.SETTINGS).write_text(json.dumps(
            {'locked_cut': edit.LOCKED_CUT, 'h3_audio': [], 'tracks': []}))
        final = audio_post.mix(self.root)
        self.assertEqual(final['frames'], expected)
        self.approve('12', audio_post.FINAL, audio_post.MIX, audio_post.SETTINGS)
        state = json.loads((self.root / 'state.json').read_text())
        self.assertEqual({step: entry['status'] for step, entry in state['steps'].items()},
                         {f'{number:02d}': 'approved' for number in range(1, 13)})
        self.assertIsNone(state['next_step'])
        self.assertEqual(state['empty_slots'], [])

    def test_interrupted_settings_change_blocks_approvals(self):
        (self.root / 'settings/transaction.json').write_text('{}')
        self.assertIn('settings.py recover', self.approve('01', '00_brief/brief.md', code=2))


if __name__ == '__main__':
    unittest.main()

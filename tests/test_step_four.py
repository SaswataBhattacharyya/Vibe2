"""Exercise timing drafts, audio rendering and the Step 07/08 approval checks."""
from array import array
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch
import wave

import test_step_one as step_one
import timing


def write_json(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def samples_wav(path, samples, *, tone=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = array('h', (round(4000 * math.sin(2 * math.pi * 317 * sample / 48000)) if tone else 0
                      for sample in range(samples)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        audio.writeframes(pcm.tobytes())


class StepFourTest(unittest.TestCase):
    setUp = step_one.ProductionTest.setUp
    cli = step_one.ProductionTest.cli
    approve = step_one.ProductionTest.approve

    def prepare(self):
        direction_path = self.root / timing.DIRECTION
        direction = json.loads(direction_path.read_text())
        direction.pop('example')
        for layer in ('type', 'style', 'look'):
            direction[layer]['version'] = '0.2.0'
        write_json(direction_path, direction)
        (self.root / timing.SCREENPLAY).write_text(
            '> **LION (S1)** · `L001` *(softly)*\n> Have you seen it?\n\n'
            '> **MOUSE (S2)** · `L002` *(quickly)*\n> I was right there.\n', encoding='utf-8')
        path = self.root / timing.BOARD
        board = json.loads(path.read_text())
        board.pop('example')
        board['profile_versions'] = {layer: f'{direction[layer]["id"]}@0.2.0'
                                     for layer in ('type', 'style', 'look')}
        full = next(shot for shot in board['shots'] if 'camera' in shot)
        order = ['S01', 'S02', 'S03']
        board['order'] = order
        board['clip_plan'] = [{'clip': 'C01', 'shots': order, 'note': 'Fixture'}]
        board['shots'] = [
            {**full, 'id': shot_id, 'intended_frames': 36,
             'framing': {**full['framing'], 'setup': 'A'}, 'camera': {'move': 'locked', 'growth_pct': 0},
             'blocking': [{'frame': start, 'actor': 'speaker', 'action': f'Say {line_id}'}] if line_id else [],
             'dialogue': [line_id] if line_id else [], 'cues': ['Q001', 'Q002'] if line_id == 'L001' else ['Q002']}
            for shot_id, line_id, start in zip(order, ('L001', 'L002', None), (10, 28, 0))
        ]
        board['sound_cues'] = {
            'Q001': {'kind': 'hard', 'shot': 'S01', 'frame': 5, 'description': 'Tick'},
            'Q002': {'kind': 'soft', 'start': ['S01', 0], 'end': ['S03', 35], 'description': 'Tone'},
        }
        write_json(path, board)
        for decision in step_one.DECISIONS[:3]:
            self.approve(*decision)
        samples_wav(self.root / '07_clips/scratch/dialogue/L001.wav', 10 * 2000 + 1)
        samples_wav(self.root / '07_clips/scratch/dialogue/L002.wav', 14 * 2000)
        samples_wav(self.root / '07_clips/scratch/sfx/Q001.wav', 2 * 2000)
        samples_wav(self.root / '07_clips/scratch/music/Q002.wav', 120 * 2000, tone=True)
        self.placement = self.root / '07_clips/placement.json'
        self.tools = {'path': shutil.which('ffmpeg'), 'ffprobe': shutil.which('ffprobe')}
        if not all(self.tools.values()):
            self.skipTest('ffmpeg and ffprobe are needed for the audio fixture')
        patcher = patch.object(timing, 'load_config', return_value=self.tools)
        patcher.start()
        self.addCleanup(patcher.stop)

    def draft(self, **placement):
        write_json(self.placement, placement)
        output = StringIO()
        with redirect_stdout(output):
            code = timing.main(['draft', str(self.root), '--json'])
        issues = json.loads(output.getvalue())['issues']
        return code, issues, timing.read_json(self.root / timing.TIMING)

    def check(self, *options, code=0):
        result = subprocess.run(
            [sys.executable, 'scripts/timing.py', 'check', str(self.root), '--json', *options],
            cwd=step_one.ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout)['issues']

    def test_draft_places_stems_and_reports_overrun_and_nonadjacent_continuation(self):
        self.prepare()
        code, issues, result = self.draft()
        self.assertEqual(code, 3)
        self.assertEqual(issues, ['L002: line overruns S02 by 6 frames'])
        timing.validate_shape(result, 'timing')
        self.assertEqual([shot['board_frames'] for shot in result['shots']], [36, 36, 36])
        first, second = result['lines']
        self.assertEqual((first['master_start'], first['master_end']), (10, 20))
        self.assertEqual((first['speaker'], first['speaker_tag'], first['text'], first['delivery']),
                         ('CHR_lion', 'S1', 'Have you seen it?', 'softly'))
        self.assertEqual((second['master_start'], second['master_end']), (64, 77))
        hard, soft = result['cues']
        self.assertEqual((hard['master_frame'], hard['duration_frames']), (5, 2))
        self.assertEqual((soft['master_start'], soft['master_end']), (0, 107))
        self.assertIn('line ends outside', self.check(code=3)[0])
        code, issues, _ = self.draft(L002={'continues_into': 'S01'})
        self.assertEqual(code, 3)
        self.assertIn('continues_into must be the next shot', issues[0])
        code, issues, result = self.draft(L002={'continues_into': 'S03'})
        self.assertEqual((code, issues, result['lines'][1]['continues_into']), (0, [], 'S03'))
        self.assertEqual(self.check(), [])

    def test_cue_tolerance_and_step07_uses_check_before_freezing(self):
        self.prepare()
        for frame, expected in ((7, 3), (6, 0)):
            with self.subTest(frame=frame):
                code, issues, _ = self.draft(L002={'continues_into': 'S03'}, Q001={'local_frame': frame})
                self.assertEqual(code, 3)
                self.assertIn('hard cue is off its legend frame', issues[0])
                before = (self.root / timing.TIMING).read_bytes()
                self.check(code=expected)
                self.assertEqual((self.root / timing.TIMING).read_bytes(), before)
                stem = '07_clips/scratch/dialogue/L001.wav'
                if expected:
                    error = self.approve('07', timing.TIMING, stem, code=2)
                    self.assertIn('within one frame', error)
                    self.assertFalse((self.root / '07_clips/rev').exists())
                else:
                    self.approve('07', timing.TIMING, stem)
                    self.assertEqual((self.root / '07_clips/rev/001/scratch/dialogue/L001.wav').read_bytes(),
                                     (self.root / stem).read_bytes())

    def test_draft_reports_moved_cut_and_missing_or_unused_stems(self):
        self.prepare()
        (self.root / '07_clips/scratch/dialogue/L001.wav').unlink()
        (self.root / '07_clips/scratch/sfx/Q001.wav').unlink()
        samples_wav(self.root / '07_clips/scratch/sfx/Q999.wav', 2000)
        code, issues, result = self.draft(S01={'frames': 40, 'reason': 'Hold for the reaction'},
                                          L002={'shot': 'S02', 'local_frame': 28, 'continues_into': 'S03'})
        self.assertEqual(code, 3)
        self.assertIn('S01: moved cut (36 to 40 frames): Hold for the reaction', issues)
        lines = {row['id']: row for row in result['lines']}
        cues = {row['id']: row for row in result['cues']}
        # No stem means H3 makes the sound: an estimated slot, no file.
        self.assertEqual((lines['L001']['source'], lines['L001'].get('estimated')), ('h3', True))
        self.assertNotIn('file', lines['L001'])
        self.assertEqual((cues['Q001']['source'], cues['Q001']['kind']), ('h3', 'sfx'))
        self.assertIn('07_clips/scratch/sfx/Q999.wav: stem ID is absent from the shot board', issues)
        self.assertEqual(result['shots'][0]['reason'], 'Hold for the reaction')
        self.assertEqual(result['shots'][1]['master_start'], 40)

    def test_timing_without_any_stems_can_be_approved(self):
        # H3 speaks the lines and makes the effects; step 07 only locks the frames.
        self.prepare()
        for path in (self.root / '07_clips/scratch').rglob('*.wav'):
            path.unlink()
        code, issues, result = self.draft(L001={'local_frame': 0, 'continues_into': 'S02'},
                                          L002={'shot': 'S02', 'local_frame': 0, 'continues_into': 'S03'})
        self.assertTrue(all(row['source'] == 'h3' for row in result['lines']), result['lines'])
        self.assertFalse(any('file' in row for row in result['lines'] + result['cues']))
        self.assertEqual((code, issues), (0, []))
        self.approve('07', timing.TIMING)
        self.assertTrue((self.root / '07_clips/rev/001/timing.json').is_file())
        code, issues, _ = self.draft()
        self.assertEqual(code, 3)
        self.assertIn('L001: line overruns S01 by 21 frames', issues)

    def test_check_refuses_wrong_shot_order_and_profile_maximum(self):
        self.prepare()
        _, _, result = self.draft(L002={'continues_into': 'S03'}, S03={'frames': 999})
        self.assertIn('absolute_max', self.check(code=3)[0])
        for row, shot_id in zip(result['shots'], ('S02', 'S01', 'S03')):
            row['id'] = shot_id
        result['lines'] = []
        write_json(self.root / timing.TIMING, result)
        self.assertIn('approved board in order', self.check(code=3)[0])

    def test_mix_is_byte_identical_with_frame_aligned_ducking_and_fade(self):
        self.prepare()
        code, _, data = self.draft(L002={'continues_into': 'S03'})
        self.assertEqual(code, 0)
        active = timing.approvals(timing.records(self.root, 'approvals'))
        timing.mix(self.root, active, data)
        target = self.root / timing.RADIO_PLAY
        first = target.read_bytes()
        timing.mix(self.root, active, data)
        self.assertEqual(target.read_bytes(), first)
        with wave.open(str(target), 'rb') as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getnframes()),
                             (48000, 2, 108 * 2000))
            pcm = array('h')
            pcm.frombytes(audio.readframes(audio.getnframes()))
        if sys.byteorder != 'little':
            pcm.byteswap()

        def peak(frame):
            return max(abs(value) for value in pcm[frame * 4000:(frame + 1) * 4000])

        baseline = peak(9)
        self.assertGreater(baseline, 1000)
        self.assertAlmostEqual(peak(10) / baseline, 10 ** (-10 / 20), delta=0.02)
        self.assertAlmostEqual(peak(20) / baseline, 10 ** (-10 / 20), delta=0.02)
        self.assertAlmostEqual(peak(21) / baseline, 1, delta=0.02)
        self.assertAlmostEqual(peak(73) / baseline, 10 ** (-10 / 20), delta=0.02)
        self.assertLess(peak(107), baseline / 8)

    def test_cut_list_requires_exact_moved_ranges_and_step08_checks_frozen_timing(self):
        self.prepare()
        code, _, data = self.draft(L002={'continues_into': 'S03'})
        self.assertEqual(code, 0)
        self.approve('07', timing.TIMING)
        (self.root / timing.TIMING).write_text('{}', encoding='utf-8')
        cuts = {'fps': 24, 'timing_revision': '07_clips/rev/001', 'blend': '08_blender/master.blend',
                'shots': [{**shot, 'camera': f'CAM_{shot["id"]}'} for shot in data['shots']],
                'moved_cuts': []}
        path = self.root / timing.CUT_LIST
        cuts['shots'][0]['master_end'] = 36
        cuts['shots'][1]['master_start'] = 37
        write_json(path, cuts)
        self.assertIn('missing from moved_cuts', self.check('--against', '08', code=3)[0])
        self.assertIn('missing from moved_cuts', self.approve('08', timing.CUT_LIST, code=2))
        self.assertFalse((self.root / '08_blender/rev').exists())
        for original, changed in zip(data['shots'][:2], cuts['shots'][:2]):
            cuts['moved_cuts'].append({'shot': original['id'], 'from_start': original['master_start'],
                                       'from_end': original['master_end'], 'to_start': changed['master_start'],
                                       'to_end': changed['master_end'], 'reason': 'Hold the opening'})
        write_json(path, cuts)
        self.assertEqual(self.check('--against', '08'), [])
        self.approve('08', timing.CUT_LIST)
        cuts['moved_cuts'][0]['from_end'] -= 1
        write_json(path, cuts)
        self.assertIn('exact old and new ranges', self.check('--against', '08', code=3)[0])


if __name__ == '__main__':
    unittest.main()

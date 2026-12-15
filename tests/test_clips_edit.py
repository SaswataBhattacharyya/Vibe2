"""Exercise clip planning, take filing and the edit assembly on the replayed example."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_step_one as step_one

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _schema  # noqa: E402
import clips  # noqa: E402
import edit  # noqa: E402
import route  # noqa: E402
import takes  # noqa: E402
import timing  # noqa: E402


def video(path, frames, *, sound=True, size='320x180'):
    path.parent.mkdir(parents=True, exist_ok=True)
    command = ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc=size={size}:rate=24']
    if sound:
        command += ['-f', 'lavfi', '-i', f'sine=f=440:r=48000:d={frames / 24}']
    subprocess.run(command + ['-frames:v', str(frames), '-pix_fmt', 'yuv420p', str(path)], check=True)
    return path


class ClipsEditTest(unittest.TestCase):
    cli = step_one.ProductionTest.cli
    approve = step_one.ProductionTest.approve
    replay = step_one.ProductionTest.replay

    def setUp(self):
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
            self.skipTest('ffmpeg and ffprobe are needed')
        step_one.ProductionTest.setUp(self)
        self.replay()
        tools = {'path': shutil.which('ffmpeg'), 'ffprobe': shutil.which('ffprobe')}
        patcher = patch.object(timing, 'load_config', return_value=tools)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.plan = {entry['clip']: entry for entry in clips.plan(self.root)['clips']}

    def test_plan_lengths_follow_the_h3_rule(self):
        for entry in self.plan.values():
            self.assertEqual(entry['editorial_frames'], sum(shot['frames'] for shot in entry['shots']))
            self.assertEqual(entry['request_frames'], _schema.request_length(entry['editorial_frames']))
            self.assertEqual((entry['request_frames'] - 5) % 17, 0)
            self.assertGreaterEqual(entry['request_frames'], 120)

    def test_direct_draft_needs_the_route_and_validates(self):
        with self.assertRaises(_schema.Refusal):
            clips.draft_direct(self.root, 'C02')
        route.set_route(self.root, 'direct_h3', clip='C02', owner_note='test', host='other', model='t')
        try:
            data = clips.draft_direct(self.root, 'C02')
        except _schema.Refusal as error:
            self.assertIn('no approved panel', str(error))
            return
        _schema.validate(data, 'refs_direct')

    def test_takes_are_filed_checked_and_decided(self):
        entry = self.plan['C02']
        good = video(self.root.parent / 'good.mp4', entry['request_frames'])
        report = takes.file_take(self.root, 'C02', good, seed=7, job_id='J1')
        self.assertEqual(report['decoded_frames'], entry['request_frames'])
        self.assertNotIn('problem', report)
        short = video(self.root.parent / 'short.mp4', entry['editorial_frames'] - 5)
        self.assertIn('problem', takes.file_take(self.root, 'C02', short))
        taken = sorted(takes.take_folders(self.root, 'C02'))
        with self.assertRaises(_schema.Refusal):
            takes.decide(self.root, 'C02', taken[-1], 'discard')
        moved = takes.decide(self.root, 'C02', taken[-1], 'discard', 'too short')
        self.assertEqual(moved['now'], 'discarded')
        self.assertIn('reject --step 11', moved['record_with'])
        approved = takes.decide(self.root, 'C02', taken[-2], 'approve')
        self.assertTrue((self.root / f'10_takes/C02/approved/{taken[-2]}/take.mp4').is_file())
        self.assertIn(f'--item C02/{taken[-2]}', approved['record_with'])

    def test_edit_trims_to_editorial_length_and_lays_music(self):
        files = {clip: video(self.root.parent / f'{clip}.mp4', entry['request_frames'], sound=clip != 'C02')
                 for clip, entry in self.plan.items()}
        music = self.root / '11_edit/music.wav'
        music.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=110:d=30', '-ar', '48000',
                        str(music)], check=True)
        (self.root / '11_edit/edit.json').write_text(json.dumps(
            {'music': [{'file': '11_edit/music.wav', 'master_start': 10, 'gain_db': -10, 'fade_out_frames': 12}]}))
        result = edit.assemble(self.root, {clip: str(path) for clip, path in files.items()})
        expected = sum(entry['editorial_frames'] for entry in self.plan.values())
        self.assertEqual((result['frames'], result['expected_frames']), (expected, expected))
        self.assertEqual(result['music_cues'], 1)
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root, {'C02': str(files['C02'])})
        partial = edit.assemble(self.root, {'C02': str(files['C02'])}, partial=True, out='11_edit/c02.mp4')
        self.assertEqual(partial['frames'], self.plan['C02']['editorial_frames'])
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root, {'C01': str(files['C01']), 'C03': str(files['C03'])}, partial=True)


if __name__ == '__main__':
    unittest.main()

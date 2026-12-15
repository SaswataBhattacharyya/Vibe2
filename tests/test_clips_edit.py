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
import audio_post  # noqa: E402
import clips  # noqa: E402
import cue_sheet  # noqa: E402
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
        self.assertIn('reject --step 10', moved['record_with'])
        approved = takes.decide(self.root, 'C02', taken[-2], 'approve')
        self.assertTrue((self.root / f'10_takes/C02/approved/{taken[-2]}/take.mp4').is_file())
        self.assertIn(f'--item C02/{taken[-2]}', approved['record_with'])

    def test_plan_is_written_and_validated(self):
        data = clips.write_plan(self.root)
        self.assertTrue((self.root / clips.CLIP_PLAN).is_file())
        self.assertEqual(data['default_route'], 'blender')
        _schema.validate(json.loads((self.root / clips.CLIP_PLAN).read_text()), 'clip_plan')

    def test_blender_guide_check_and_clip_record(self):
        entry = self.plan['C02']
        video(self.root / '08_blender/clips/C02_guide.mp4', entry['request_frames'], sound=False)
        self.assertNotIn('problem', clips.check_guide(self.root, 'C02'))
        video(self.root / '08_blender/clips/C02_guide.mp4', entry['request_frames'] - 1, sound=False)
        self.assertIn('problem', clips.check_guide(self.root, 'C02'))
        refs = clips.draft_refs(self.root, 'C02')
        self.assertEqual(refs['cut_list_revision'], '08_blender/rev/001')
        self.assertEqual([ref['label'] for ref in refs['references']], ['<Video 1>', '<Picture 1>'])
        self.assertTrue((self.root / '10_takes/C02/refs.json').is_file())
        route.set_route(self.root, 'direct_h3', clip='C02', owner_note='test', host='other', model='t')
        with self.assertRaises(_schema.Refusal):
            clips.draft_refs(self.root, 'C02')

    def approve_takes(self, files):
        """File, decide and record one take per clip, as an owner would."""
        for clip, path in files.items():
            filed = takes.file_take(self.root, clip, path, seed=7, job_id=f'JOB-{clip}')
            take = filed['take'].split('/')[1]
            decided = takes.decide(self.root, clip, take, 'approve')
            self.cli('approve', '--step', '10', '--item', f'{clip}/{take}', '--files', *decided['files'],
                     *step_one.OWNER)

    def test_locked_cut_cue_sheet_and_audio_post(self):
        files = {clip: video(self.root.parent / f'{clip}.mp4', entry['request_frames'], sound=clip != 'C02')
                 for clip, entry in self.plan.items()}
        expected = sum(entry['editorial_frames'] for entry in self.plan.values())
        given = {clip: str(path) for clip, path in files.items()}
        # Unapproved videos only ever make a preview.
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root, given)
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root, given, preview=True, out=edit.LOCKED_CUT)
        preview = edit.assemble(self.root, given, preview=True)
        self.assertEqual((preview['out'], preview['frames']), (edit.PREVIEW, expected))
        partial = edit.assemble(self.root, {'C02': given['C02']}, partial=True, preview=True,
                                out='11_edit/c02.mp4')
        self.assertEqual(partial['frames'], self.plan['C02']['editorial_frames'])
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root, {'C01': given['C01'], 'C03': given['C03']}, partial=True, preview=True)
        with self.assertRaisesRegex(_schema.Refusal, 'no take'):
            edit.assemble(self.root)

        self.approve_takes(files)
        result = edit.assemble(self.root)
        self.assertEqual((result['frames'], result['expected_frames']), (expected, expected))
        self.assertEqual(result['out'], '11_edit/locked_cut.mp4')
        self.assertRegex(result['takes']['C02'], r'^10_takes/C02/T002/rev/001/take\.mp4$')

        sheet = cue_sheet.export(self.root)
        self.assertNotIn('problem', sheet)
        self.assertEqual(sheet['total_frames'], expected)
        events = {(event['kind'], event['id']): event for event in sheet['events']}
        self.assertEqual(events[('sfx', 'Q003')]['master_start'], 284)
        self.assertEqual(events[('line', 'L001')]['master_start'], 303)
        self.assertEqual(events[('cut', 'S03')]['master_start'], 240)
        self.assertFalse(events[('line', 'L001')]['confirmed'])
        # A measured correction survives a later export.
        data = json.loads((self.root / cue_sheet.CUE_SHEET).read_text())
        for event in data['events']:
            if event['id'] == 'L001':
                event.update(master_start=306, source='measured', confirmed=True)
        (self.root / cue_sheet.CUE_SHEET).write_text(json.dumps(data))
        again = cue_sheet.export(self.root)
        line = next(event for event in again['events'] if event['id'] == 'L001')
        self.assertEqual((line['master_start'], line['source']), (306, 'measured'))

        music = self.root / '12_audio/music/M01.wav'
        music.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=110:d=30', '-ar', '48000',
                        str(music)], check=True)
        (self.root / '12_audio/audio_post.json').write_text(json.dumps({
            'locked_cut': '11_edit/locked_cut.mp4',
            'h3_audio': [{'master_start': 280, 'master_end': 290, 'action': 'mute', 'reason': 'replace thump'}],
            'tracks': [{'kind': 'music', 'file': '12_audio/music/M01.wav', 'master_start': 0, 'master_end': 252,
                        'fade_out_frames': 24}]}))
        with self.assertRaisesRegex(_schema.Refusal, 'approve step 11'):
            audio_post.mix(self.root)
        draft = audio_post.mix(self.root, preview=True)
        self.assertEqual(draft['final'], audio_post.PREVIEW_FINAL)
        self.cli('approve', '--step', '11', '--files', edit.LOCKED_CUT, cue_sheet.CUE_SHEET, *step_one.OWNER)
        final = audio_post.mix(self.root)
        self.assertNotIn('problem', final)
        self.assertEqual((final['frames'], final['tracks'], final['ducked_lines']), (expected, 1, 2))
        self.assertTrue((self.root / '12_audio/mix.wav').is_file())
        self.cli('approve', '--step', '12', '--files', audio_post.FINAL, audio_post.MIX, audio_post.SETTINGS,
                 str(music.relative_to(self.root)), *step_one.OWNER)
        self.assertEqual(json.loads((self.root / 'state.json').read_text())['steps']['12']['status'], 'approved')
        # Changing an approved take's frozen bytes blocks the locked cut.
        frozen = self.root / result['takes']['C01']
        frozen.write_bytes(frozen.read_bytes() + b'x')
        with self.assertRaisesRegex(_schema.Refusal, 'changed after it was approved'):
            edit.assemble(self.root)
        (self.root / '11_edit/edit.json').write_text(json.dumps({'music': []}))
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root)

if __name__ == '__main__':
    unittest.main()

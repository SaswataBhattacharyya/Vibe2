"""Regression tests for Astra's third review (G-N), on a fresh library-1 production."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_step_one as step_one
from test_rev6_full_replay import FreshProductionTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _schema  # noqa: E402
import audio_post  # noqa: E402
import clips  # noqa: E402
import cue_sheet  # noqa: E402
import edit  # noqa: E402
import route  # noqa: E402


class RoundThreeTest(FreshProductionTest):
    test_new_production_reaches_the_final_film = None
    test_interrupted_settings_change_blocks_approvals = None

    def state(self):
        return json.loads((self.root / 'state.json').read_text())

    def test_g_previews_never_overwrite_frozen_or_official_media(self):
        self.through_step_11()
        frozen = next(self.root.glob('10_takes/C02/T*/rev/001/take.mp4')).relative_to(self.root).as_posix()
        for out in (edit.LOCKED_CUT, './11_edit//locked_cut.mp4', audio_post.FINAL, frozen,
                    '11_edit/rev/001/locked_cut.mp4'):
            with self.assertRaises(_schema.Refusal, msg=out):
                edit.assemble(self.root, preview=True, out=out)
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.root, out=edit.PREVIEW)  # the locked cut has one path
        (self.root / audio_post.SETTINGS).parent.mkdir(parents=True, exist_ok=True)
        (self.root / audio_post.SETTINGS).write_text(json.dumps(
            {'locked_cut': edit.LOCKED_CUT, 'h3_audio': [], 'tracks': []}))
        for out in (audio_post.FINAL, './12_audio/final.mp4', frozen):
            with self.assertRaises(_schema.Refusal, msg=out):
                audio_post.mix(self.root, out=out, preview=True)
        # A frozen approved file changed on disk makes its approval stale at the next rebuild.
        (self.root / frozen).write_bytes((self.root / frozen).read_bytes() + b'x')
        self.cli('rebuild')
        state = self.state()
        self.assertIn(frozen, [entry['path'] for entry in state['stale']])
        self.assertEqual(state['steps']['10']['status'], 'stale')
        self.assertIn('10 stale', self.approve('12', audio_post.FINAL, code=2))

    def test_h_route_change_refreshes_state_and_gates(self):
        self.early_steps()
        self.timing_and_plan()
        route.set_route(self.root, 'direct_h3', owner_note='all direct', host='claude-code', model='test')
        self.assertEqual(self.state()['steps']['08']['status'], 'skipped')
        route.set_route(self.root, 'blender', owner_note='back to Blender', host='claude-code', model='test')
        self.assertEqual(self.state()['steps']['08']['status'], 'not_started')

    def test_i_fabricated_trace_citation_is_refused(self):
        self.early_steps()
        self.fill_step_06()
        self.timing_and_plan()
        self.blender_and_first_frame()
        prompt = self.traced_prompt()
        path = self.root / '10_takes/C02/h3.prompt.txt.trace.json'
        data = json.loads(path.read_text())
        data['lines'][0]['sources'].append('genre.invented@9.9.9#unknown')
        path.write_text(json.dumps(data))
        files = (*prompt, '10_takes/C02/h3.prompt.txt.trace.json', '10_takes/C02/h3.src.md')
        self.assertIn('unpinned preset', self.approve('10', *files, item='C02', code=2))
        data['lines'][0]['sources'].pop()
        data['lines'][1]['text_sha256'] = '0' * 64
        path.write_text(json.dumps(data))
        self.assertIn('does not match the prompt', self.approve('10', *files, item='C02', code=2))

    def direct_production(self, with_first_frame):
        self.early_steps()
        self.fill_step_06()
        route.set_route(self.root, 'direct_h3', owner_note='all direct', host='claude-code', model='test')
        self.timing_and_plan()
        refs = clips.draft_direct(self.root, 'C02')
        data = json.loads((self.root / '07_clips/C02/refs_direct.json').read_text())
        if with_first_frame:
            data['references'][0]['file'] = '09_first_frames/C02/first_frame.png'
            (self.root / '09_first_frames/C02/first_frame.png').write_bytes(b'first frame')
        else:
            data['references'] = [ref for ref in data['references'] if ref['kind'] != 'first_frame'] or \
                data['references']
            for number, ref in enumerate(data['references'], 1):
                ref['label'] = f'<Picture {number}>'
                self.assertFalse(ref['file'].startswith('09_first_frames/'))
        for ref in data['references']:
            ref['why'] = ref['why'].replace('CHECK:', '').strip() or 'confirmed'
            ref['role'] = ref['role'].replace('CHECK:', '').strip() or 'confirmed'
        (self.root / '07_clips/C02/refs_direct.json').write_text(json.dumps(data))
        self.approve('07', '07_clips/C02/refs_direct.json', item='C02')
        return refs

    def test_j_direct_clip_without_generated_first_frame_skips_step_09(self):
        self.direct_production(with_first_frame=False)
        state = self.state()
        self.assertEqual((state['steps']['08']['status'], state['steps']['09']['status']), ('skipped', 'skipped'))

    def test_j_direct_clip_using_a_first_frame_needs_step_09(self):
        self.direct_production(with_first_frame=True)
        self.assertEqual(self.state()['steps']['09']['status'], 'not_started')

    def test_k_command_lines_cannot_claim_the_studio(self):
        self.early_steps()
        studio = ('--owner-note', 'x', '--host', 'studio', '--model', 'test')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/approve.py'), str(self.root), 'reopen',
                                 '--step', '02', *studio], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/route.py'), str(self.root), 'set',
                                 'direct_h3', *studio], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/learn.py'), 'decide', 'PRP-001',
                                 'reject', '--owner-note', 'x', '--host', 'studio', '--model', 'test'],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Studio identity is internal only', result.stderr)

    def test_l_measured_correction_recomputes_seconds(self):
        self.through_step_11()
        data = json.loads((self.root / cue_sheet.CUE_SHEET).read_text())
        line = next(event for event in data['events'] if event['kind'] == 'line')
        line.update(master_start=line['master_start'] + 24, source='measured', confirmed=True)
        (self.root / cue_sheet.CUE_SHEET).write_text(json.dumps(data))
        again = cue_sheet.export(self.root)
        moved = next(event for event in again['events'] if event['id'] == line['id'])
        origin = again['clips'][0]['master_start']
        self.assertEqual(moved['seconds'], round((moved['master_start'] - origin) / again['fps'], 3))

    def test_m_only_strong_models_run_blender(self):
        for name in ('AGENTS.md', 'stages/08-blender/SKILL.md'):
            text = (ROOT / name).read_text()
            self.assertNotIn('may run a finished', text, name)
            self.assertIn('not even a finished script', text, name)

    def test_n_beat_genres_must_be_in_the_scene_mix(self):
        import approve
        self.early_steps()
        board = json.loads((self.root / '03_shotboard/shotboard.json').read_text())
        board['beat_map'] = {'B01': [board['order'][0]]}
        board['beat_genres'] = {'B01': 'comedy'}
        with self.assertRaisesRegex(_schema.Refusal, 'B01 is comedy, which is not in the SC01 mix'):
            approve.check_beat_genres(self.root, board)
        board['beat_genres'] = {'B01': 'normal'}
        approve.check_beat_genres(self.root, board)

    # Astra's fourth review: O, P and R.
    def test_o_only_an_approved_first_frame_image_covers_step_09(self):
        self.direct_production(with_first_frame=True)
        notes = self.root / '09_first_frames/C02/notes.md'
        notes.write_text('the first frame will follow')
        self.approve('09', '09_first_frames/C02/notes.md', item='C02')
        self.assertEqual(self.state()['steps']['09']['status'], 'open')
        self.approve('09', '09_first_frames/C02/notes.md', '09_first_frames/C02/first_frame.png', item='C02')
        self.assertEqual(self.state()['steps']['09']['status'], 'approved')

    def test_p_route_change_makes_takes_for_the_old_route_stale(self):
        self.through_step_11()
        route.set_route(self.root, 'direct_h3', clip='C02', owner_note='try direct', host='claude-code',
                        model='test')
        state = self.state()
        self.assertEqual(state['steps']['10']['status'], 'stale')
        self.assertTrue(any('made for the blender route' in entry['reason'] for entry in state['stale']))
        with self.assertRaisesRegex(_schema.Refusal, 'made for the blender route'):
            edit.assemble(self.root)
        self.assertIn('10 stale', self.approve('11', edit.LOCKED_CUT, cue_sheet.CUE_SHEET, code=2))

    def test_r_missing_frozen_files_still_rebuild_an_honest_state(self):
        self.through_step_11()
        for name in ('03_shotboard/rev/001/shotboard.json',
                     '04_bible/rev/001/character/CHR_lion/prompt.md'):
            (self.root / name).unlink()
        self.cli('rebuild')
        state = self.state()
        self.assertEqual((state['steps']['03']['status'], state['steps']['04']['status']), ('stale', 'stale'))
        self.assertEqual(state['next_step'], '03')
        self.assertIn('03_shotboard/rev/001/shotboard.json', [entry['path'] for entry in state['stale']])

    def take(self, number, mode, clip='C02'):
        folder = f'10_takes/{clip}/approved/{number}'
        path = self.root / folder
        path.mkdir(parents=True)
        request = dict(clip=clip, take=number, route=mode, request_frames=124,
                       editorial_frames=120, decoded_frames=124, source_name='fixture.mp4')
        (path / 'request.json').write_text(json.dumps(request))
        (path / 'take.mp4').write_bytes(b'fixture')
        return f'{folder}/take.mp4', f'{folder}/request.json'

    def test_direct_refs_must_belong_to_approved_clip(self):
        self.direct_production(with_first_frame=True)
        path = '07_clips/C02/refs_direct.json'
        data = json.loads((self.root / path).read_text())
        data['clip'] = 'C01'
        data['references'][0]['file'] = '09_first_frames/C01/first_frame.png'
        (self.root / path).write_text(json.dumps(data))
        self.assertIn('refs_direct', self.approve('07', path, item='C02', code=2))
        self.assertIn('refs_direct', self.approve('07', '07_clips/timing.json', path, code=2))

    def test_take_needs_matching_request_and_video(self):
        video, request = self.take('T002', 'blender')
        for part in (video, request):
            self.assertIn('take.mp4', self.approve('10', part, item='C02/T002', code=2))
        data = json.loads((self.root / request).read_text())
        data['take'] = 'T003'
        (self.root / request).write_text(json.dumps(data))
        self.assertIn('T002', self.approve('10', video, request, item='C02/T002', code=2))

    def test_replacement_take_unblocks_new_cut_but_not_old_cut(self):
        self.early_steps()
        self.fill_step_06()
        self.timing_and_plan()
        self.blender_and_first_frame()
        self.approve('10', *self.take('T002', 'blender'), item='C02/T002')
        for clip in ('C01', 'C03'):
            self.approve('10', *self.take('T001', 'blender', clip), item=f'{clip}/T001')
        cue_sheet.export(self.root)
        cut = edit.LOCKED_CUT
        (self.root / cut).parent.mkdir(exist_ok=True)
        (self.root / cut).write_bytes(b'old cut')
        self.approve('11', cut, cue_sheet.CUE_SHEET)
        route.set_route(self.root, 'direct_h3', clip='C02', owner_note='direct',
                        host='claude-code', model='test')
        self.assertEqual(self.state()['steps']['10']['status'], 'stale')
        self.approve('10', *self.take('T003', 'direct_h3'), item='C02/T003')
        steps = self.state()['steps']
        self.assertEqual(steps['10']['status'], 'approved')
        self.assertEqual(steps['11']['status'], 'stale')
        self.assertIn('cue_sheet', self.approve('11', cut, cue_sheet.CUE_SHEET, code=2))
        (self.root / audio_post.SETTINGS).parent.mkdir(exist_ok=True)
        (self.root / audio_post.SETTINGS).write_text(json.dumps(
            {'locked_cut': cut, 'h3_audio': [], 'tracks': []}))
        with self.assertRaisesRegex(_schema.Refusal, 'cue_sheet'):
            audio_post.mix(self.root)
        (self.root / cut).unlink()
        cue_sheet.export(self.root)
        (self.root / cut).write_bytes(b'new cut')
        self.approve('11', cut, cue_sheet.CUE_SHEET)
        self.assertEqual(self.state()['steps']['11']['status'], 'approved')
        (self.root / '11_edit/edit.json').write_text(json.dumps({'takes': {'C02': 'T002'}}))
        self.cli('rebuild')
        self.assertEqual(self.state()['steps']['10']['status'], 'stale')
        (self.root / edit.EDIT).write_text('{')
        self.cli('rebuild')
        self.assertEqual(self.state()['steps']['10']['status'], 'stale')

    def test_notes_cannot_lock_a_cut_or_finish_a_film(self):
        self.through_step_11()
        for step, folder, required in [('12', '12_audio', 'final.mp4'), ('11', '11_edit', 'locked_cut.mp4')]:
            notes = f'{folder}/notes.md'
            (self.root / folder).mkdir(exist_ok=True)
            (self.root / notes).write_text('work in progress')
            with self.subTest(step=step):
                self.assertIn(required, self.approve(step, notes, code=2))


if __name__ == '__main__':
    unittest.main()

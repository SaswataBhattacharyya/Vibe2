"""Exercise the impact preview and reproducible production handoff."""
import json
import subprocess
import sys
import unittest

import test_step_one as step_one


class StepTwoTest(unittest.TestCase):
    setUp = step_one.ProductionTest.setUp
    cli = step_one.ProductionTest.cli
    approve = step_one.ProductionTest.approve
    state = step_one.ProductionTest.state
    replay = step_one.ProductionTest.replay

    def preview(self, *args, as_json=True, code=0):
        snapshots = self.snapshot()
        result = subprocess.run(
            [sys.executable, str(step_one.ROOT / 'scripts' / 'impact.py'),
             str(self.root), *args, *(['--json'] if as_json else [])],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(self.snapshot(), snapshots)
        if code:
            return result.stderr.strip()
        return json.loads(result.stdout) if as_json else result.stdout

    def snapshot(self):
        return {path.relative_to(self.root): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()}

    def ask(self, step, question, *, host='claude-code', code=0):
        return self.cli('ask', '--step', step, '--question', question,
                        '--host', host, '--model', 'test', code=code)

    def test_line_impact_uses_approved_files(self):
        self.replay()
        working = self.root / '09_clips/C02/refs.json'
        working.write_text('intentionally invalid unapproved text')
        (self.root / '04_bible/scratch.md').write_text('L001')
        output = self.preview('--id', 'L001', '--kind', 'line')
        affected = {(entry['step'], entry['path'], entry['record'], entry['action'])
                    for entry in output['affected']}
        self.assertTrue({
            ('02', '02_screenplay/screenplay.md', 'L001', 'review'),
            ('03', '03_shotboard/shotboard.json', 'S03.dialogue', 'review'),
            ('07', '07_audio/timing.json', 'L001', 'redo'),
            ('07', '07_audio/dialogue/L001.wav', 'L001', 'redo'),
            ('08', '08_blender/blender_brief.md', 'L001', 'review'),
            ('08', '08_blender/cut_list.json', 'S03', 'redo'),
            ('09', '09_clips/C02/refs.json', '<Audio 1>', 'redo'),
            ('11', '10_takes/C02/discarded/T001', 'T001', 'none (discarded)'),
        } <= affected, affected)
        self.assertEqual({row['step'] for row in output['affected']}, {'02', '03', '07', '08', '09', '11'})
        self.assertEqual(output['unaffected_steps'], ['01', '04', '05'])
        self.assertTrue(all(row['revision'] == '001' for row in output['affected']))

    def test_camera_impact(self):
        self.replay()
        output = self.preview('--id', 'S03', '--kind', 'camera')
        affected = {(row['step'], row['record']) for row in output['affected']}
        self.assertTrue({('05', 'P004'), ('05', 'P005'), ('05', 'P006'),
                         ('08', 'CAM_S03'), ('09', 'C02')} <= affected, affected)
        self.assertEqual({row['record']: row['action'] for row in output['affected']
                          if row['step'] == '05'},
                         {panel: 'redo' for panel in ('P004', 'P005', 'P006')})
        self.assertNotIn('07', {row['step'] for row in output['affected']})
        self.assertIn('07', output['unaffected_steps'])
        human = self.preview('--id', 'S03', '--kind', 'camera', as_json=False)
        self.assertIn('CAM_S03', human)
        self.assertIn('Unaffected approved steps:', human)

    def test_image_impact_and_selected_sheet_hash(self):
        self.replay()
        args = ('--id', 'CHR_mouse', '--kind', 'image')
        before = self.preview(*args)
        affected = {(row['step'], row['path'], row['record'], row['action'])
                    for row in before['affected']}
        self.assertTrue({('05', f'05_storyboard/{panel}.prompt.md', panel, 'review')
                         for panel in ('P004', 'P005', 'P006')} <= affected)
        self.assertIn(('09', '09_clips/C02/first_frame.prompt.md', 'first frame', 'review'), affected)
        self.assertFalse({'06', '07', '08', '10'} & {row['step'] for row in before['affected']})

        sheet = '04_bible/character/CHR_mouse/candidates/mouse.png'
        (self.root / sheet).parent.mkdir()
        (self.root / sheet).write_bytes(b'mouse sheet fixture')
        self.cli('select', '--sheet', 'CHR_mouse', '--file', sheet, *step_one.OWNER)
        panel = '05_storyboard/P004.png'
        (self.root / panel).write_bytes(b'panel P004 fixture')
        self.cli('approve', '--step', '06', '--item', 'P004', '--files', panel, *step_one.OWNER)
        first_frame = '09_clips/C02/first_frame.png'
        (self.root / first_frame).write_bytes(b'first frame fixture')
        self.cli('approve', '--step', '10', '--item', 'C02', '--files', first_frame, *step_one.OWNER)
        after = self.preview(*args)
        self.assertTrue({('06', panel), ('10', first_frame)} <=
                        {(row['step'], row['path']) for row in after['affected'] if row['action'] == 'redo'})

    def test_changed_line_traces_cross_shot_dialogue_only(self):
        self.replay()
        screenplay = '02_screenplay/screenplay.md'
        path = self.root / screenplay
        path.write_text(path.read_text().replace('One day I could help you.', 'Maybe I can help.'))
        output = self.preview('--changed', screenplay)
        self.assertEqual(output['ids'], ['L002'])
        self.assertEqual(output['kind'], 'unknown')
        affected = {(row['step'], row['record']) for row in output['affected']}
        self.assertTrue({('02', 'L002'), ('07', 'L002')} <= affected, affected)
        self.assertTrue(all(not row['record'].startswith(('S04.', 'S05.', 'C02')) and
                            '/C02/' not in row['path'] for row in output['affected']))
        self.assertNotIn('L001', json.dumps(output))

    def test_changed_line_id_takes_precedence_over_shared_speaker_tag(self):
        name = '02_screenplay/screenplay.md'
        screenplay = self.root / name
        screenplay.write_text(screenplay.read_text().replace('MOUSE (S2)', 'LION (S1)'))
        timing = self.root / '07_audio/timing.json'
        data = json.loads(timing.read_text())
        data['lines'][1].update(speaker='CHR_lion', speaker_tag='S1')
        timing.write_text(json.dumps(data))
        self.replay()

        screenplay.write_text(screenplay.read_text().replace('One day I could help you.', 'I can help.'))
        report = self.preview('--changed', name, '--kind', 'line')
        self.assertEqual(report['ids'], ['L002'])
        timing_path = '07_audio/timing.json'
        self.assertEqual({row['record'] for row in report['affected'] if row['path'] == timing_path},
                         {'L002'})
        self.assertNotIn('L001', json.dumps(report))
        fallback = self.preview('--id', '(S1)', '--kind', 'line')
        self.assertEqual({row['record'] for row in fallback['affected'] if row['path'] == timing_path},
                         {'L001', 'L002'})

    def test_reopened_step_uses_latest_approved_snapshot(self):
        self.replay()
        step, name = step_one.DECISIONS[1]
        path = self.root / name
        path.write_text(path.read_text().replace('L002', 'L003'))
        approved = self.approve(step, name)
        self.assertEqual(approved['revision'], '002')
        self.cli('reopen', '--step', step, *step_one.OWNER)
        self.assertEqual(self.state()['steps'][step]['status'], 'open')
        path.write_text(path.read_text().replace('One day I could help you.', 'Maybe I can help.'))

        output = self.preview('--changed', name)
        self.assertEqual(output['ids'], ['L003'])
        self.assertIn((name, 'L003', '002'),
                      {(row['path'], row['record'], row['revision']) for row in output['affected']})
        unrelated = self.preview('--id', 'L999')
        self.assertIn(step, unrelated['unaffected_steps'])
        self.assertFalse({'06', '10'} & set(unrelated['unaffected_steps']))

    def test_changed_without_traced_record_reports_real_line_numbers(self):
        self.replay()
        screenplay = '02_screenplay/screenplay.md'
        path = self.root / screenplay
        lines = path.read_text().splitlines()
        lines[2] = '# The Lion and the Mouse, revised title'
        path.write_text('\n'.join(lines) + '\n')
        output = self.preview('--changed', screenplay)
        self.assertEqual(output['ids'], [])
        self.assertEqual(output['affected'], [])
        self.assertEqual(output['message'], 'no traced records')
        self.assertEqual(output['changed_lines'], {'before': [3], 'after': [3]})
        self.assertIn('no latest approved snapshot', self.preview('--changed', 'README.md', code=2))

    def test_hard_cue_traces_the_shot_and_soft_cue_does_not(self):
        self.replay()
        hard = self.preview('--id', 'Q003', '--kind', 'line')
        self.assertTrue({('03', 'S03.cues'), ('08', 'S03'), ('09', '<Audio 1>')}
                        <= {(row['step'], row['record']) for row in hard['affected']})
        soft = self.preview('--id', 'Q001', '--kind', 'line')
        self.assertIn(('07', 'Q001'), {(row['step'], row['record']) for row in soft['affected']})
        self.assertFalse(any(row['record'] == 'S03.cues' or row['action'] == 'redo'
                             and row['step'] != '07' for row in soft['affected']))

    def test_multiple_ids_and_length_or_unknown(self):
        self.replay()
        length = self.preview('--id', 'S03', '--id', 'S04', '--id', 'S03', '--kind', 'length')
        self.assertEqual(length['ids'], ['S03', 'S04'])
        self.assertTrue({('07', 'S03'), ('07', 'S04'), ('08', 'S03'), ('08', 'S04'),
                         ('09', 'C02')} <= {(row['step'], row['record']) for row in length['affected']})
        self.assertFalse(any('P004' == row['record'] and row['action'] == 'redo'
                             for row in length['affected']))
        unknown = self.preview('--id', 'P005', '--id', 'C02/T001')
        self.assertEqual(unknown['kind'], 'unknown')
        self.assertTrue({('05', 'P005'), ('08', 'CAM_S03'), ('11', 'T001')}
                        <= {(row['step'], row['record']) for row in unknown['affected']})

    def test_question_survives_other_decisions_and_clears_on_same_step(self):
        self.replay()
        _, *files = step_one.DECISIONS[1]
        question = self.ask('02', 'Which line should the lion say?')
        self.assertEqual(set(question), {'kind', 'step', 'question', 'host', 'model', 'time', 'example'})
        self.assertIs(question['example'], True)
        self.assertEqual(question['kind'], 'question')
        rows = (self.root / 'log/approvals.jsonl').read_text().splitlines()
        self.assertEqual(json.loads(rows[-1]), question)
        self.assertEqual(self.state()['open_question'], question['question'])
        self.assertIn(question['question'], (self.root / 'movie_log.html').read_text())
        self.approve(*step_one.DECISIONS[3])
        self.assertEqual(self.state()['open_question'], question['question'])
        new = self.ask('03', 'Which lens?', host='codex')
        self.assertEqual(self.state()['open_question'], new['question'])
        self.cli('reopen', '--step', '03', *step_one.OWNER)
        self.assertEqual(self.state()['open_question'], question['question'])
        self.assertTrue(self.approve('02', *files)['unchanged'])
        self.assertEqual(self.state()['open_question'], question['question'])
        screenplay = self.root / files[0]
        screenplay.write_text(screenplay.read_text().replace('Where are you going?', 'Where to?'))
        self.assertEqual(self.approve('02', *files)['kind'], 'approve')
        self.assertIsNone(self.state()['open_question'])
        last = self.ask('11', 'Which take should we discard?')
        self.assertEqual(self.state()['open_question'], last['question'])
        self.cli('reject', '--step', '11', '--item', 'C02/T001', '--reason',
                 '10_takes/C02/discarded/T001/reason.md', *step_one.OWNER)
        self.assertIsNone(self.state()['open_question'])
        self.assertIn('invalid format', self.ask('03', ' ', code=2))

        other = self.ask('05', 'Do these panels still work?')
        self.ask('06', 'Which mouse sheet should we use?')
        name = '04_bible/character/CHR_mouse/mouse.png'
        (self.root / name).write_bytes(b'mouse sheet fixture')
        self.cli('select', '--sheet', 'CHR_mouse', '--file', name, *step_one.OWNER)
        self.assertEqual(self.state()['open_question'], other['question'])

    def test_rebuild_after_move_is_byte_identical(self):
        self.replay()
        self.ask('06', 'Which storyboard sheet is approved?')
        names = ('state.json', 'movie_log.html')
        before = {name: (self.root / name).read_bytes() for name in names}
        new_path = self.root.parent / 'on the other host' / 'renamed production'
        new_path.parent.mkdir()
        self.root.rename(new_path)
        self.root = new_path
        self.cli('rebuild')
        self.assertEqual({name: (self.root / name).read_bytes() for name in names}, before)
        self.assertGreater(step_one.check.verify_links(self.root), 12)


if __name__ == '__main__':
    unittest.main()

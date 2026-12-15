from rev6_fixture import Rev6Case
from _production import atomic, json_bytes
from _library import directory, project, read
from _schema import Refusal
import settings

WHO = {'host': 'codex', 'model': 'test', 'owner_note': 'Use only from now on'}


class SettingsTests(Rev6Case):
    def setup_style(self):
        library = self.separate_library()
        self.replay_steps(5)
        self.library_production(library_dir=library)
        settings.fork('style', 'normal@1.0.0', 'Riki Classic', library=library)
        base = directory('style', 'riki-classic', '1.0.0', library=library)
        dest = directory('style', 'riki-classic', '1.1.0', library=library)
        doc = read(base / 'preset.json')
        doc['version'] = '1.1.0'
        doc['fields'] = {'shot_length_frames': {'typical': [48, 120]}}
        atomic(dest / 'preset.json', json_bytes(doc))
        return library

    def test_change_affects_step_three_and_later_from_now_keeps_approvals(self):
        library = self.setup_style()
        log = self.root / 'log/approvals.jsonl'
        before = log.read_bytes()
        change = {'kind': 'style', 'to': 'riki-classic@1.1.0', 'library': library}
        preview = settings.impact(self.root, **change)
        self.assertEqual(preview['earliest_step'], '03')
        self.assertEqual([item['step'] for item in preview['stale']], ['03', '04', '05'])
        self.assertFalse(directory('style', 'riki-classic', '1.1.0', root=self.root).exists())
        self.assertEqual(settings.apply(self.root, choice='cancel', **WHO, **change), {'cancelled': True})
        settings.apply(self.root, choice='from-now', **WHO, **change)
        self.assertEqual(log.read_bytes(), before)
        self.assertEqual(project(self.root)['pinned']['style']['since'], {'applies_from_step': '06'})
        stale = read(self.root / settings.STALE)['items']
        self.assertTrue(all(item['choice'] == 'keep' for item in stale))
        settings.stale_dismiss(self.root, '04', **WHO)
        self.assertEqual([item['step'] for item in read(self.root / settings.STALE)['items']], ['03', '05'])
        self.assertTrue(self.approve('03', '03_shotboard/shotboard.json',
                                     '03_shotboard/shotboard.md')['unchanged'])
        self.assertEqual([item['step'] for item in read(self.root / settings.STALE)['items']], ['05'])

    def test_redo_reopens_and_preserves_the_frozen_board(self):
        library = self.setup_style()
        path = self.root / '03_shotboard/rev/001/shotboard.json'
        before = path.read_bytes()
        result = settings.apply(self.root, kind='style', to='riki-classic@1.1.0',
                                choice='redo-from-03', library=library, **WHO)
        self.assertEqual(result['earliest_step'], '03')
        self.assertEqual(self.state()['next_step'], '03')
        self.assertEqual(path.read_bytes(), before)

    def test_genre_change_scopes_shared_fields_and_exact_trace_to_scene(self):
        from unittest.mock import patch

        library = self.separate_library()
        self.replay_steps(5)
        old = self.library_production(library_dir=library, choices={'genre': 'suspense'})
        old['scenes'] = {'SC01': {'genre_mix': {'suspense': 100}},
                         'SC02': {'genre_mix': {'comedy': 100}}}
        atomic(self.root / settings.PROJECT, json_bytes(old))
        old_folder = directory('genre', 'suspense', '1.0.0', library=library)
        new_folder = directory('genre', 'suspense', '1.1.0', library=library)
        preset = read(old_folder / 'preset.json')
        preset['version'] = '1.1.0'
        preset['fields']['review_questions'].append('Does the paw stay in frame?')
        atomic(new_folder / 'preset.json', json_bytes(preset))
        atomic(new_folder / 'changelog.md', b'New review question')
        shots = [{'id': 'S01', 'scene': 'SC01', 'panels': ['P001', 'P003']},
                 {'id': 'S02', 'scene': 'SC02', 'panels': ['P002']}]
        approvals = {('05', None): {'step': '05', 'item': None, 'outputs': [
            {'path': f'05_storyboard/rev/001/{panel}.prompt.md'}
            for panel in ('P001', 'P002', 'P003')]}}
        traces = [({'step': '05', 'item': None, 'prompt': f'05_storyboard/rev/001/{panel}.prompt.md'},
                   {'lines': [{'sources': [source]}], 'applied_rules': []})
                  for panel, source in [('P001', 'genre.suspense@1.0.0#review_questions'),
                                        ('P002', 'genre.suspense@1.0.0#review_questions'),
                                        ('P003', 'S01.camera')]]
        with patch.object(settings.lib, 'board', return_value={'shots': shots}), \
             patch.object(settings.lib, 'approved', return_value=approvals), \
             patch.object(settings, 'approved_traces', return_value=traces):
            preview = settings.impact(self.root, kind='genre', to='suspense@1.1.0', library=library)
            unchanged = settings.impact(self.root, kind='genre', to='suspense@1.0.0', library=library)
        self.assertEqual(preview['changed_fields'], ['review_questions'])
        self.assertEqual([(row['step'], row['item']) for row in preview['stale']], [('05', 'P001')])
        self.assertEqual(unchanged['no_impact'], 'no resolved settings changed')

    def test_preflight_refusal_writes_nothing_and_interrupted_apply_recovers(self):
        from unittest.mock import patch
        from _changes import TRANSACTION, current_hash, rows, write_file

        library = self.setup_style()
        change = {'kind': 'style', 'to': 'riki-classic@1.1.0', 'library': library}
        project_path = self.root / settings.PROJECT
        before = project_path.read_bytes()
        with self.assertRaises(Refusal):
            settings.apply(self.root, choice='redo-from-05', **WHO, **change)
        self.assertEqual(project_path.read_bytes(), before)
        self.assertFalse((self.root / TRANSACTION).exists())
        self.assertFalse(directory('style', 'riki-classic', '1.1.0', root=self.root).exists())
        append = settings.append

        def lose_log_after_write(root, row):
            if row['file'] == settings.DIRECTION:
                raise OSError('simulated interruption before log append')
            append(root, row)

        with patch.object(settings, 'append', side_effect=lose_log_after_write):
            with self.assertRaisesRegex(OSError, 'interruption'):
                settings.apply(self.root, choice='redo-from-03', **WHO, **change)
        self.assertTrue((self.root / TRANSACTION).exists())
        with self.assertRaisesRegex(Refusal, 'recover'):
            write_file(self.root, settings.PROJECT, before,
                       base_hash=current_hash(self.root, settings.PROJECT), who=WHO, reason='parallel edit')
        self.assertTrue(settings.recover(self.root)['recovered'])
        self.assertFalse(settings.recover(self.root)['recovered'])
        self.assertEqual(self.state()['next_step'], '03')
        self.assertEqual(project(self.root)['pinned']['style']['id'], 'riki-classic')
        self.assertEqual([row['file'] for row in rows(self.root)],
                         [settings.PROJECT, settings.DIRECTION, settings.STALE])

    def test_mix_fallback_only_applies_to_scenes_and_steps_without_traces(self):
        from unittest.mock import patch

        self.library_production()
        shots = [{'id': 'S01', 'scene': 'SC01', 'panels': ['P001', 'P002', 'P004']},
                 {'id': 'S02', 'scene': 'SC02', 'panels': ['P003']}]
        entries = [('05', panel) for panel in ('P001', 'P002', 'P003', 'P004')]
        entries += [('10', 'C01'), ('10', 'C02'), ('12', None)]
        approvals = {(step, item): {'step': step, 'item': item, 'outputs': []}
                     for step, item in entries}
        traces = [({'step': '05', 'item': panel, 'prompt': f'05_storyboard/{panel}.prompt.md'},
                   {'lines': [{'sources': [source]}], 'applied_rules': []})
                  for panel, source in [('P001', 'style.normal@1.0.0#shot_length_frames.typical'),
                                        ('P002', 'S01.camera'),
                                        ('P003', 'style.normal@1.0.0#shot_length_frames.typical')]]
        traces.append(({'step': '12', 'item': None, 'prompt': '12_audio/bgm.prompt.md'},
                       {'lines': [{'sources': ['bgm@1.0.0#no_voice']}], 'applied_rules': []}))
        board = {'shots': shots, 'clip_plan': [{'clip': 'C01', 'shots': ['S01']},
                                                {'clip': 'C02', 'shots': ['S02']}]}
        with patch.object(settings.lib, 'board', return_value=board), \
             patch.object(settings.lib, 'approved', return_value=approvals), \
             patch.object(settings, 'approved_traces', return_value=traces):
            preview = settings.impact(self.root, scene='SC01', mix={'normal': 90, 'suspense': 10})
        self.assertEqual([(row['step'], row['item']) for row in preview['stale']],
                         [('05', 'P001'), ('10', 'C01')])

    def test_settings_cli_reserves_studio_identity(self):
        import subprocess
        import sys
        from test_step_one import ROOT

        self.library_production()
        for cmd, options in [(('apply',), ('--choice', 'cancel', '--model', 'test')),
                             (('stale', 'dismiss'), ('--step', '03'))]:
            with self.subTest(command=cmd):
                result = subprocess.run([sys.executable, str(ROOT / 'scripts/settings.py'), *cmd,
                                         str(self.root), *options, '--host', 'studio',
                                         '--owner-note', 'claim'], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn('Studio identity is internal only', result.stderr)

    def test_interrupted_redo_blocks_approval_and_recognizes_reopen_after_crash(self):
        from unittest.mock import patch
        from _production import records
        import approve

        library = self.setup_style()
        decision = approve.decision

        def interrupt_after_reopen(*args, **kwargs):
            decision(*args, **kwargs)
            raise OSError('interrupted after reopening')

        with patch.object(approve, 'decision', side_effect=interrupt_after_reopen):
            with self.assertRaisesRegex(OSError, 'interrupted after reopening'):
                settings.apply(self.root, kind='style', to='riki-classic@1.1.0',
                               choice='redo-from-03', library=library, **WHO)
        journal = self.root / settings.TRANSACTION
        before = records(self.root, 'approvals')
        self.assertIn('settings.py recover', self.approve('03', '03_shotboard/shotboard.json', code=2))
        self.assertIn(read(journal)['id'], before[-1]['owner_note'])
        self.assertTrue(settings.recover(self.root)['recovered'])
        self.assertEqual(records(self.root, 'approvals'), before)
        self.assertEqual(self.state()['next_step'], '03')
        self.assertFalse(journal.exists())

    def test_recovery_refuses_a_reopen_with_the_same_prior_but_another_note(self):
        from unittest.mock import patch
        from _production import records
        import approve

        library = self.setup_style()
        decision = approve.decision

        def record_unrelated_reopen(root, args, approvals, jobs, prior, **kwargs):
            args.owner_note = 'Independent owner reopen'
            decision(root, args, approvals, jobs, prior, **kwargs)
            raise OSError('interrupted after reopening')

        with patch.object(approve, 'decision', side_effect=record_unrelated_reopen):
            with self.assertRaises(OSError):
                settings.apply(self.root, kind='style', to='riki-classic@1.1.0',
                               choice='redo-from-03', library=library, **WHO)
        before = records(self.root, 'approvals')
        with self.assertRaisesRegex(Refusal, 'approval differs'):
            settings.recover(self.root)
        self.assertEqual(records(self.root, 'approvals'), before)
        self.assertTrue((self.root / settings.TRANSACTION).exists())

    def test_invalid_frozen_traces_do_not_narrow_staleness(self):
        from unittest.mock import patch
        from _production import digest
        import trace as provenance

        library = self.setup_style()
        prompt = '05_storyboard/P001.prompt.md'
        source = '05_storyboard/P001.src.md'
        (self.root / source).write_text(
            'Cut. ⟦style.normal@1.0.0#shot_length_frames.typical⟧\n')
        trace = provenance.build(self.root, source, prompt, 'image')
        change = {'kind': 'style', 'to': 'riki-classic@1.1.0', 'library': library}
        valid_line = dict(trace['lines'][0])
        for mode in ('valid', 'fabricated citation', 'corrupt line hash'):
            with self.subTest(mode=mode):
                line = dict(valid_line)
                if mode == 'fabricated citation':
                    line['sources'] = ['genre.invented@9.9.9#unknown', *line['sources']]
                elif mode == 'corrupt line hash':
                    line['text_sha256'] = digest(b'Forged text.')
                trace['lines'] = [line]
                body = json_bytes(trace)
                frozen = '05_storyboard/rev/001/P001.prompt.md'
                atomic(self.root / frozen, (self.root / prompt).read_bytes())
                atomic(self.root / (frozen + '.trace.json'), body)
                row = {'outputs': [{'path': rel, 'sha256': digest((self.root / rel).read_bytes())}
                                   for rel in (frozen, frozen + '.trace.json')]}
                with patch.object(provenance, 'approved', return_value={('05', None): row}):
                    preview = settings.impact(self.root, **change)
                stale, = [entry for entry in preview['stale'] if entry['step'] == '05']
                if mode == 'valid':
                    self.assertEqual(stale['item'], 'P001')
                    self.assertEqual(preview['untraced'], [])
                else:
                    self.assertIsNone(stale['item'])
                    self.assertEqual(stale['reason'], 'resolved setting changed')
                    untraced, = preview['untraced']
                    self.assertTrue(untraced['untraced'])
                    self.assertIn('unpinned preset' if mode == 'fabricated citation' else 'trace line 1',
                                  untraced['reason'])

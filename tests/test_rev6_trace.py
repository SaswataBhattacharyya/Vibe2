from unittest.mock import patch

from rev6_fixture import Rev6Case
from _production import atomic, digest, json_bytes
from _library import read, flatten
from _schema import Refusal
import trace as provenance

PROMPT = '10_takes/C02/h3.prompt.txt'
SOURCE = '10_takes/C02/h3.src.md'


class TraceTests(Rev6Case):
    def test_build_validates_sources_and_registers_prompt_history(self):
        self.replay_steps()
        self.library_production()
        rules, _, _ = flatten('model', 'h3', '1.0.0', root=self.root)
        rule = next(rule['id'] for rule in rules['rules'])
        (self.root / SOURCE).write_text(
            'Photoreal foliage. ⟦look.normal@1.0.0#h3_visual_words; S03.light⟧  \n'
            'Low camera. [[src: S03.camera]]\n'
            f'⟦rule h3@1.0.0#{rule}⟧\n', encoding='utf-8')
        trace = provenance.build(self.root, SOURCE, PROMPT, 'h3')
        self.assertEqual((self.root / PROMPT).read_text(), 'Photoreal foliage.\nLow camera.\n')
        self.assertEqual(trace['sha256'], digest((self.root / PROMPT).read_bytes()))
        self.assertEqual(trace['applied_rules'], [f'h3@1.0.0#{rule}'])
        self.assertEqual(provenance.explain(self.root / PROMPT, 2)['sources'], ['S03.camera'])
        index = read(self.root / 'prompts/index.json')
        self.assertEqual(index['items'][0]['prompt'], PROMPT)
        self.assertEqual(len(list((self.root / 'prompts/history/h3/C02').glob('*.txt'))), 1)
        self.assertFalse(provenance.cites(self.root, 'S03.'))
        # The approval integration will freeze both files with this output metadata.
        files = [PROMPT, PROMPT + '.trace.json']
        row = {'outputs': [{'path': rel, 'sha256': digest((self.root / rel).read_bytes())}
                           for rel in files]}
        with patch.object(provenance, 'approved', return_value={('10', 'C02'): row}):
            self.assertEqual(provenance.cites(self.root, 'S03.')[0]['sources'],
                             ['S03.camera', 'S03.light'])
            (self.root / PROMPT).write_text('changed after this approval')
            miss, = provenance.cites(self.root, 'S03.')
            self.assertTrue(miss['untraced'])
            self.assertEqual(miss['sources'], [])
            self.assertIn('approved output hashes', miss['reason'])

    def test_unknown_references_fail_and_untraced_prompt_stays_verbatim(self):
        self.replay_steps()
        self.library_production()
        before = (self.root / PROMPT).read_bytes()
        (self.root / SOURCE).write_text('Unknown ⟦S99.camera⟧\n', encoding='utf-8')
        with self.assertRaisesRegex(Refusal, 'unknown approved'):
            provenance.build(self.root, SOURCE, PROMPT, 'h3')
        self.assertEqual((self.root / PROMPT).read_bytes(), before)
        self.assertTrue(provenance.untraced(self.root, PROMPT)['untraced'])
        self.assertEqual((self.root / PROMPT).read_bytes(), before)

    def test_edit_invalidates_working_provenance_and_records_changed_ranges(self):
        from _changes import current_hash, write_file
        from feedback import signal_rows

        self.replay_steps()
        self.library_production()
        old = 'Foliage.\nLow camera.\nPause.\n'
        new = 'Foliage.\nHigh camera.\nPause.\nMouse looks up.\n'
        (self.root / SOURCE).write_text('Foliage.\nLow camera. ⟦S03.camera⟧\nPause.\n')
        original = provenance.build(self.root, SOURCE, PROMPT, 'h3')
        who = {'host': 'studio'}
        row = write_file(self.root, PROMPT, new, base_hash=current_hash(self.root, PROMPT),
                         who=who, reason='owner edit in Studio')
        self.assertEqual(provenance.explain(self.root / PROMPT, 2)['sources'], [])
        self.assertTrue(provenance.prompt_index(self.root)['items'][0]['untraced'])
        self.assertEqual(provenance.record_prompt_edit(self.root, PROMPT, old, new,
                         change_seq=row['seq'], who=who), [
                             {'old': [2, 2], 'new': [2, 2], 'sources': ['S03.camera']},
                             {'old': None, 'new': [4, 4], 'sources': []}])
        signal, = signal_rows(self.root)
        self.assertEqual((signal['kind'], signal['change_seq'], signal['trace']),
                         ('edit', row['seq'], ['S03.camera']))
        (self.root / SOURCE).write_text('High camera. ⟦S03.camera⟧\n')
        rebuilt = provenance.build(self.root, SOURCE, PROMPT, 'h3')
        self.assertNotEqual(rebuilt['sha256'], original['sha256'])
        self.assertFalse(provenance.prompt_index(self.root)['items'][0]['untraced'])

    def test_fabricated_and_unpinned_presets_cannot_be_published(self):
        self.replay_steps()
        self.library_production()
        from _library import pin

        # This is a real snapshot in the project, but not a version its project.json pins.
        pin(self.root, 'look', 'anime', '1.0.0')
        before = (self.root / PROMPT).read_bytes()
        for ref in ('genre.invented@9.9.9#unknown', 'look.anime@1.0.0#h3_visual_words'):
            with self.subTest(ref=ref):
                (self.root / SOURCE).write_text(f'Foliage. ⟦{ref}⟧\n')
                with self.assertRaisesRegex(Refusal, 'unpinned preset'):
                    provenance.check_reference(self.root, ref)
                with self.assertRaisesRegex(Refusal, 'unpinned preset'):
                    provenance.build(self.root, SOURCE, PROMPT, 'h3')
                self.assertEqual((self.root / PROMPT).read_bytes(), before)
                self.assertFalse((self.root / (PROMPT + '.trace.json')).exists())
                self.assertFalse((self.root / 'prompts/index.json').exists())

    def test_pasted_prompt_has_verified_line_hashes_without_sources(self):
        self.library_production()
        pasted = b'First.\r\n\r\nLast.'
        (self.root / PROMPT).write_bytes(pasted)
        original = provenance.check_trace
        with patch.object(provenance, 'check_trace', wraps=original) as validator:
            trace = provenance.untraced(self.root, PROMPT)
        validator.assert_called_once_with(self.root, PROMPT, pasted, trace)
        self.assertTrue(trace['untraced'])
        self.assertEqual([row['sources'] for row in trace['lines']], [[], [], []])
        self.assertEqual((self.root / PROMPT).read_bytes(), pasted)
        self.assertIn('registered without sources', provenance.explain(self.root / PROMPT, 1)['reason'])

    def test_invalid_citation_and_line_hash_are_untraced_in_all_readers(self):
        import feedback
        import learn

        self.replay_steps()
        self.library_production()
        (self.root / SOURCE).write_text('Low camera. ⟦S03.camera⟧\n')
        provenance.build(self.root, SOURCE, PROMPT, 'h3')
        trace_path = self.root / (PROMPT + '.trace.json')
        for corruption, reason in [('reference', 'unpinned preset'), ('line hash', 'trace line 1')]:
            with self.subTest(corruption=corruption):
                broken = read(trace_path)
                broken['lines'][0] = {'n': 1, 'text_sha256': digest(b'Low camera.'),
                                      'sources': ['S03.camera']}
                if corruption == 'reference':
                    broken['lines'][0]['sources'] = ['genre.invented@9.9.9#unknown']
                else:
                    broken['lines'][0]['text_sha256'] = digest(b'Wrong line.')
                atomic(trace_path, json_bytes(broken))
                frozen = self.root / '10_takes/C02/rev/001/h3.prompt.txt'
                atomic(frozen, (self.root / PROMPT).read_bytes())
                atomic(frozen.with_name(frozen.name + '.trace.json'), trace_path.read_bytes())
                files = (frozen, frozen.with_name(frozen.name + '.trace.json'))
                row = {'outputs': [{'path': path.relative_to(self.root).as_posix(),
                                    'sha256': digest(path.read_bytes())} for path in files]}
                ref, = broken['lines'][0]['sources']
                with patch.object(provenance, 'approved', return_value={('10', 'C02'): row}):
                    for result in (provenance.explain(self.root / PROMPT, 1),
                                   provenance.explain(frozen, 1),
                                   provenance.cites(self.root, ref)[0],
                                   list(provenance.approved_traces(self.root))[0][0],
                                   provenance.prompt_index(self.root)['items'][0]):
                        self.assertTrue(result['untraced'])
                        self.assertIn(reason, result['reason'])
                        self.assertFalse(result.get('sources'))
                        self.assertIsNone(result.get('provenance'))
                    who = {'host': 'studio'}
                    selection = {'kind': 'genre', 'id': 'suspense'}
                    signal = feedback.add(self.root, {
                        'who': who, 'item': {'type': 'prompt', 'id': PROMPT, 'step': '10'},
                        'trace': [ref], 'what': ['camera'], 'verdict': 'wrong',
                        'teach': {'on': True, 'target': selection}}, trusted_studio=True)
                    self.assertFalse(learn.pending(self.root))
                    with self.assertRaisesRegex(Refusal, reason):
                        learn.draft(self.root, selection, [signal['id']], 'minor',
                                    [{'op': 'add', 'path': '/fields/cut_motivation_rules/-',
                                      'value': 'Hold.'}], who=who)
                    self.assertEqual(provenance.record_prompt_edit(
                        self.root, PROMPT, b'Low camera.\n', b'High camera.\n',
                        change_seq=1, who=who), [])

    def test_learning_keeps_verified_pre_edit_history_as_evidence(self):
        from _changes import current_hash, write_file
        import feedback
        import learn

        self.replay_steps()
        self.library_production()
        (self.root / SOURCE).write_text('Low camera. ⟦S03.camera⟧\n')
        provenance.build(self.root, SOURCE, PROMPT, 'h3')
        who = {'host': 'studio'}
        write_file(self.root, PROMPT, 'High camera.\n',
                   base_hash=current_hash(self.root, PROMPT), who=who, reason='owner edit')
        signal, = feedback.signal_rows(self.root)
        selection = {'kind': 'genre', 'id': 'suspense'}
        feedback.teach(self.root, signal['id'], selection, who=who, trusted_studio=True)
        self.assertEqual(learn.pending(self.root)['genre:suspense'][0]['id'], signal['id'])

        history, = (self.root / 'prompts/history/h3/C02').glob('*.trace.json')
        trace = read(history)
        trace['lines'][0]['text_sha256'] = digest(b'Wrong line.')
        atomic(history, json_bytes(trace))
        self.assertFalse(learn.pending(self.root))

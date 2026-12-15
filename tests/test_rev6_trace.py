from unittest.mock import patch

from rev6_fixture import Rev6Case
from _production import digest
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
            self.assertFalse(provenance.cites(self.root, 'S03.'))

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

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

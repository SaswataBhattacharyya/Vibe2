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

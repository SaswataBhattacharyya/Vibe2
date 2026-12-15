from rev6_fixture import Rev6Case
import _library as lib
from _production import atomic, json_bytes
from _schema import Refusal
from migrate_rev6 import migrate


class LibraryTests(Rev6Case):
    def test_catalog_is_owned_and_numeric_mix_has_largest_remainder(self):
        self.replay_steps()
        doc = self.library_production()
        doc['scenes']['SC01'] = {'genre_mix': {'suspense': 60, 'comedy': 40}}
        atomic(self.root / 'project.json', json_bytes(doc))
        resolved, sources, info = lib.resolve(self.root, 'SC01', n_beats=5)
        self.assertEqual(resolved['shot_length_frames']['typical'], [38, 125])
        self.assertEqual(info['lead'], 'suspense')
        self.assertEqual(info['beat_targets'], {'suspense': 3, 'comedy': 2})
        # Normal style gives every genre-tuned hold a fallback, so a mix never lacks a value to blend.
        self.assertFalse([clash for clash in info['conflicts'] if clash.get('reason') == 'missing numeric style fallback'])
        self.assertEqual(resolved['holds']['pre_payoff_pause_frames'], [4, 9])
        self.assertEqual(set(sources['shot_length_frames.typical']),
                         {'genre.suspense@1.0.0', 'genre.comedy@1.0.0'})
        for preset in lib.catalog():
            lib.validate_preset(preset)
        self.assertEqual(lib.bump('1.9.4', 'minor'), '1.10.0')
        self.assertEqual(lib.beat_targets({'normal': 10, 'suspense': 90}, 5), {'normal': 0, 'suspense': 5})
        doc['scenes']['SC01']['genre_mix'] = {'suspense': 50, 'comedy': 50}
        with self.assertRaisesRegex(Refusal, 'genre tie in SC01'):
            lib.resolve(self.root, 'SC01', document=doc)
        doc['scenes']['SC01']['lead_tie_break'] = 'comedy'
        self.assertEqual(lib.resolve(self.root, 'SC01', document=doc)[2]['lead'], 'comedy')
        doc['scenes']['SC01']['genre_mix'] = {'suspense': 90, 'comedy': 10}
        doc['scenes']['SC01'].pop('lead_tie_break')
        values, _, info = lib.resolve(self.root, 'SC01', document=doc, n_beats=5)
        self.assertEqual(values['shot_length_frames']['typical'], [46, 139])
        self.assertEqual(info['beat_targets']['comedy'], 0)

    def test_parent_ownership_versions_and_snapshot_integrity(self):
        from settings import fork, show
        library = self.separate_library()
        parent = 'normal@1.0.0'
        child = fork('style', parent, 'My Style', library=library)
        self.assertEqual(show('style', 'my-style', resolved=True, library=library)['fields']
                         ['shot_length_frames.typical']['change'], 'inherited')
        with self.assertRaisesRegex(Refusal, 'not allowed'):
            lib.validate_preset({**child, 'fields': {'palette': []}})
        lib.pin(self.root, 'style', 'my-style', '1.0.0', library=library)
        parent_pin = lib.directory('style', 'normal', '1.0.0', root=self.root)
        self.assertTrue(parent_pin.is_dir())
        (parent_pin / 'changelog.md').write_text('different', encoding='utf-8')
        with self.assertRaisesRegex(Refusal, 'snapshot differs'):
            lib.pin(self.root, 'style', 'my-style', '1.0.0', library=library)

    def test_migrate_is_idempotent_and_resolution_survives_move(self):
        self.replay_steps()
        frozen = {path.relative_to(self.root): path.read_bytes() for path in self.root.rglob('*')
                  if path.is_file() and ('rev' in path.parts or path.name in ('approvals.jsonl', 'state.json'))}
        old = self.root / 'route.json'
        old.write_text('{}')
        project = migrate(self.root)
        self.assertEqual(project['preset_format'], 'profiles-0')
        self.assertTrue((self.root / '07_clips/route.json').is_file())
        self.assertEqual(migrate(self.root), {'unchanged': True})
        self.assertTrue(all((self.root / path).read_bytes() == contents for path, contents in frozen.items()))
        first = lib.resolve(self.root)
        moved = self.root.rename(self.root.with_name('another-folder'))
        self.assertEqual(lib.resolve(moved), first)
        self.assertTrue(any((moved / 'settings/pinned/legacy').rglob('profile.json')))

    def test_new_production_creates_default_library_pins(self):
        import new_production
        target = self.root.with_name('fresh')
        new_production.create('fresh', target)
        doc = lib.project(target)
        self.assertEqual(doc['preset_format'], 'library-1')
        self.assertEqual({pin['id'] for pin in doc['pinned'].values()}, {'normal'})
        self.assertEqual(lib.resolve(target)[2]['lead'], 'normal')

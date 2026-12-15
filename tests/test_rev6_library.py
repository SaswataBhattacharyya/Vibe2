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

    def test_project_lessons_follow_the_target_genre_and_respect_field_ownership(self):
        import _library as lib
        from _production import atomic, json_bytes

        doc = self.library_production(choices={'genre': 'comedy'})
        doc['scenes'] = {'SC01': {'genre_mix': {'comedy': 100}},
                         'SC02': {'genre_mix': {'comedy': 70, 'suspense': 30}},
                         'SC03': {'genre_mix': {'comedy': 100, 'suspense': 0}}}
        rule = {'scope': 'preset', 'target': {'kind': 'genre', 'id': 'suspense'},
                'fields': {'audience_knowledge': {'default': 'behind'}}}
        overrides = self.root / 'settings/overrides.json'
        baseline = lib.resolve(self.root, 'SC01', document=doc)[0]
        atomic(overrides, json_bytes({'rules': [rule]}))
        for scene in ('SC01', 'SC03'):
            self.assertEqual(lib.resolve(self.root, scene, document=doc)[0], baseline)
        fields, sources, _ = lib.resolve(self.root, 'SC02', document=doc)
        self.assertEqual(fields['audience_knowledge'], baseline['audience_knowledge'])
        self.assertNotEqual(sources['audience_knowledge.default'], 'override#0')
        doc['scenes']['SC02']['genre_mix'] = {'comedy': 30, 'suspense': 70}
        fields, sources, _ = lib.resolve(self.root, 'SC02', document=doc)
        self.assertEqual(fields['audience_knowledge']['default'], 'behind')
        self.assertEqual(sources['audience_knowledge.default'], 'override#0')
        rule['fields'] = {'format': {'aspect': '9:16'}}
        atomic(overrides, json_bytes({'rules': [rule]}))
        with self.assertRaisesRegex(Refusal, 'not allowed'):
            lib.resolve(self.root, 'SC02', document=doc)
        atomic(overrides, json_bytes({'rules': [{'fields': rule['fields']}]}))
        with self.assertRaisesRegex(Refusal, 'scope'):
            lib.resolve(self.root, 'SC02', document=doc)

    def test_minority_genre_patch_only_changes_its_contribution(self):
        doc = self.library_production(choices={'genre': 'comedy'})
        doc['scenes'] = {'SC01': {'genre_mix': {'comedy': 70, 'suspense': 30}},
                         'SC02': {'genre_mix': {'comedy': 30, 'suspense': 70}},
                         'SC03': {'genre_mix': {'comedy': 100}}}
        lesson = {'scope': 'preset', 'target': {'kind': 'genre', 'id': 'suspense'},
                  'changes': [{'op': 'replace', 'path': '/fields/pacing/before_payoff',
                               'value': 'Hold until the mouse glances back.'},
                              {'op': 'replace', 'path': '/fields/shot_length_frames/typical',
                               'value': [80, 160]}]}
        atomic(self.root / 'settings/overrides.json', json_bytes({'rules': [lesson]}))
        minority, sources, _ = lib.resolve(self.root, 'SC01', document=doc)
        majority, _, _ = lib.resolve(self.root, 'SC02', document=doc)
        comedy, _, _ = lib.resolve(self.root, 'SC03', document=doc)
        self.assertEqual(minority['pacing'], comedy['pacing'])
        self.assertEqual(majority['pacing']['before_payoff'], 'Hold until the mouse glances back.')
        comedy_length = comedy['shot_length_frames']['typical']
        self.assertEqual(minority['shot_length_frames']['typical'],
                         lib.blend([(70, comedy_length), (30, [80, 160])]))
        self.assertIn('override#0', sources['shot_length_frames.typical'])

    def test_override_numbers_use_limits_from_the_pinned_style(self):
        from settings import fork

        library = self.separate_library()
        fork('style', 'normal@1.0.0', 'Tighter Holds', library=library)
        folder = lib.directory('style', 'tighter-holds', '1.0.0', library=library)
        preset = lib.read(folder / 'preset.json')
        preset['fields']['limits'] = {'holds.reaction_frames': [12, 48]}
        atomic(folder / 'preset.json', json_bytes(preset))
        doc = self.library_production(library_dir=library, choices={'style': 'tighter-holds'})
        doc['default_genre_mix'] = {'normal': 90, 'suspense': 10}
        changes = [{'op': 'replace', 'path': '/fields/holds/reaction_frames', 'value': [24, 60]}]
        for scope in ({'scope': 'global'},
                      {'scope': 'preset', 'target': {'kind': 'genre', 'id': 'suspense'}}):
            with self.subTest(scope=scope):
                rule = {**scope, 'changes': changes}
                atomic(self.root / 'settings/overrides.json', json_bytes({'rules': [rule]}))
                with self.assertRaisesRegex(Refusal, r'holds.reaction_frames.*\[12, 48\]'):
                    lib.resolve(self.root, document=doc)
        changes[0]['value'] = [24, 48]
        atomic(self.root / 'settings/overrides.json', json_bytes({'rules': [rule]}))
        lib.resolve(self.root, document=doc)

    def test_modulating_fields_cannot_exceed_primary_limits_or_remove_added_rules(self):
        import _library as lib

        preset = lib.load('genre', 'suspense', '1.0.0')
        with self.assertRaisesRegex(Refusal, 'primary owner'):
            lib.validate_preset({**preset, 'fields': {'shot_length_frames': {'typical': [24, 193]}}})
        with self.assertRaisesRegex(Refusal, 'only append'):
            lib.validate_preset({**preset, 'fields': {'cut_motivation_rules__remove': ['Keep this rule.']}})
        with self.assertRaisesRegex(Refusal, 'only append'):
            lib.validate_preset({**preset, 'fields': {'review_questions': 'Replace existing questions.'}})

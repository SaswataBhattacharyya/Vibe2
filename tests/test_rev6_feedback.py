from rev6_fixture import Rev6Case
from _schema import Refusal
from _library import project
import feedback
import learn
import settings

WHO = {'host': 'codex', 'model': 'test', 'owner_note': 'Teach this to Suspense'}
SUSPENSE = {'kind': 'genre', 'id': 'suspense'}


class FeedbackTests(Rev6Case):
    def test_teach_proposal_requires_fixtures_and_keeps_the_old_pin(self):
        library = self.separate_library()
        self.replay_steps()
        self.library_production(library_dir=library, choices={'genre': 'suspense'})
        signal = feedback.add(self.root, {'who': WHO, 'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
                             'what': ['timing'], 'verdict': 'needs_change', 'note': 'Hold the reaction.'})
        ids = [signal['id']]
        changes = [{'op': 'add', 'path': '/fields/cut_motivation_rules/-',
                    'value': 'Hold long enough for the mouse to register the paw.'}]
        with self.assertRaisesRegex(Refusal, 'Teach-on'):
            learn.draft(self.root, SUSPENSE, ids, 'minor', changes, who=WHO, library=library)
        feedback.teach(self.root, signal['id'], SUSPENSE, who=WHO)
        with self.assertRaisesRegex(Refusal, 'fork first'):
            learn.draft(self.root, {'kind': 'genre', 'id': 'normal'}, ids,
                        'minor', changes, who=WHO, library=library)
        self.assertIn('genre:suspense', learn.pending(self.root))
        row = learn.draft(self.root, SUSPENSE, ids, 'minor', changes, who=WHO, library=library)
        path = self.root / 'feedback/proposals' / row['id']
        with self.assertRaisesRegex(Refusal, 'fixtures'):
            learn.decide(path, 'approve', library=library, **WHO)
        for name in ('old', 'new'):
            folder = self.root / 'feedback/fixtures' / name
            folder.mkdir(parents=True)
            (folder / 'screenplay.md').write_text(name)
        learn.fixture(path, self.root / 'feedback/fixtures/old', 'feedback/fixtures/new')
        self.assertEqual(learn.decide(path, 'approve', library=library, **WHO)['status'], 'approved')
        entry = library / 'genres/suspense/1.1.0/changelog.md'
        self.assertIn('## 1.1.0', entry.read_text())
        self.assertEqual(project(self.root)['pinned']['genre']['version'], '1.0.0')
        card = next(row for row in settings.list_presets(self.root, library=library)
                    if row['kind'] == 'genre' and row['id'] == 'suspense')
        self.assertTrue(card['update_available'])

    def test_teach_requires_owner_quote_and_import_is_idempotent(self):
        who = {'host': 'codex', 'model': 'test'}
        row = feedback.add(self.root, {'who': who, 'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
                                       'what': ['timing'], 'verdict': 'wrong'})
        with self.assertRaisesRegex(Refusal, 'owner'):
            feedback.teach(self.root, row['id'], SUSPENSE, who=who)
        self.assertEqual(len(feedback.import_retakes(self.root, who=who)), 1)
        self.assertEqual(feedback.import_retakes(self.root, who=who), [])

    def test_cli_teach_requires_explicit_quote_and_refuses_studio_identity(self):
        import json

        data = {'who': WHO, 'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
                'what': ['timing'], 'verdict': 'wrong', 'teach': {'on': True, 'target': SUSPENSE}}
        self.commands('feedback', 'add', self.root, '--signal', json.dumps(data), code=2)
        data['who'] = {'host': 'studio'}
        self.commands('feedback', 'add', self.root, '--signal', json.dumps(data), code=2)
        data['who'] = {'host': 'codex', 'model': 'test'}
        data.pop('teach')
        self.commands('feedback', 'add', self.root, '--signal', json.dumps(data),
                      '--teach', 'genre:suspense', code=2)
        row = json.loads(self.commands('feedback', 'add', self.root, '--signal', json.dumps(data),
                                      '--teach', 'genre:suspense', '--owner-words', 'Teach this exact note.'))
        self.assertEqual(row['who']['owner_note'], 'Teach this exact note.')
        self.commands('feedback', 'teach', self.root, row['id'], '--target', 'off',
                      '--host', 'studio', '--owner-words', 'Turn Teach off.', code=2)
        self.commands('feedback', 'teach', self.root, row['id'], '--target', 'off',
                      '--owner-note', 'Turn Teach off.', code=2)
        feedback.teach(self.root, row['id'], None, who={'host': 'studio'}, trusted_studio=True)
        self.assertFalse(feedback.effective(self.root)[0]['teach']['on'])

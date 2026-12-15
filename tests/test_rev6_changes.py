import subprocess
import sys

from rev6_fixture import Rev6Case
from test_step_one import ROOT
from _changes import Conflict, current_hash, record, rows, set_json, since, write_file
from _schema import Refusal

WHO = {'host': 'studio'}
BOARD = '03_shotboard/shotboard.json'


class ChangesTests(Rev6Case):
    def test_owner_edit_shows_on_next_turn_and_old_reader_conflicts(self):
        self.replay_steps()
        base = current_hash(self.root, BOARD)
        request = {'base_hash': base, 'who': WHO, 'reason': 'owner edit in Studio'}
        row = set_json(self.root, BOARD, '/shots/2/intended_frames', 110, **request)
        self.assertEqual(row['summary'], 'S03 intended_frames 120 → 110')
        with self.assertRaises(Conflict) as caught:
            set_json(self.root, BOARD, '/shots/2/intended_frames', 90, **request)
        self.assertEqual(caught.exception.current_hash, row['after'])
        self.assertEqual(rows(self.root), [row])
        self.assertIn('S03 intended_frames 120 → 110', self.commands('changes', 'since', self.root,
                                                          '--reader', 'claude-code', '--peek'))
        self.assertEqual(since(self.root, 'claude-code'), [row])
        self.assertEqual(since(self.root, 'claude-code'), [])
        self.assertEqual(since(self.root, 'codex', peek=True), [row])

    def test_parallel_cli_writers_have_only_one_winner(self):
        request = [sys.executable, str(ROOT / 'scripts/changes.py'), 'write', str(self.root),
                   '--file', 'draft.txt', '--base-hash', 'null', '--who-host', 'codex',
                   '--reason', 'simultaneous edit', '--content']
        writers = [subprocess.Popen(request + [value], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True) for value in ('a', 'b')]
        for writer in writers:
            writer.communicate(timeout=10)
        self.assertEqual(sorted(writer.returncode for writer in writers), [0, 2])
        self.assertEqual(len(rows(self.root)), 1)

    def test_refuses_protected_paths_and_records_external_edits(self):
        for path in ('..' + '/elsewhere', 'state.json', 'log/approvals.jsonl',
                     '01_direction/rev/001/a', 'settings/pinned/type/a'):
            with self.subTest(path=path), self.assertRaises(Refusal):
                write_file(self.root, path, 'x', base_hash=None, who=WHO, reason='test')
        draft = self.root / 'my.txt'
        draft.write_text('a')
        initial = record(self.root, 'my.txt', who=WHO, reason='owner edit')
        draft.write_text('b')
        changed = record(self.root, 'my.txt', who=WHO, reason='owner edit')
        self.assertEqual(changed['before'], initial['after'])
        self.assertEqual(changed['after'], current_hash(self.root, 'my.txt'))

    def test_changes_cli_reserves_studio_identity(self):
        (self.root / 'draft.txt').write_text('owner draft')
        requests = {'since': ('--reader', 'studio'), 'peek': ('--reader', 'studio'),
                    'record': ('--file', 'draft.txt', '--who-host', 'studio', '--reason', 'test'),
                    'write': ('--file', 'other.txt', '--who-host', 'studio', '--reason', 'test',
                              '--content', 'change', '--base-hash', 'null')}
        for command, args in requests.items():
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(ROOT / 'scripts/changes.py'), command,
                                         str(self.root), *args], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn('Studio identity is internal only', result.stderr)
        self.assertEqual(rows(self.root), [])
        self.assertFalse((self.root / 'other.txt').exists())

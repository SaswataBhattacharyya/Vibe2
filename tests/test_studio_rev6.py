"""Comprehensive tests for Vibe2 Rev 6 Studio server API (§8.1), SSE, and UI payload."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

import test_step_one as step_one

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _changes as changes  # noqa: E402
import _library as lib  # noqa: E402
import build_studio  # noqa: E402
import feedback as feedbacks  # noqa: E402
import learn as learning  # noqa: E402
import migrate_rev6  # noqa: E402
import settings as preset_settings  # noqa: E402
import studio  # noqa: E402
import trace as tracing  # noqa: E402


class StudioRev6Test(unittest.TestCase):
    setUp_step1 = step_one.ProductionTest.setUp
    cli = step_one.ProductionTest.cli
    approve = step_one.ProductionTest.approve
    replay = step_one.ProductionTest.replay

    def setUp(self):
        self.setUp_step1()
        self.replay()
        self.temp_env = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_env.cleanup)
        self.env_dir = Path(self.temp_env.name)
        # Isolated library copy so fork / learn tests never touch repo library/
        self.lib_copy = self.env_dir / 'library'
        shutil.copytree(ROOT / 'library', self.lib_copy)
        self.recent_file = self.env_dir / 'recent.json'

        # Migrate to rev6 + upgrade to library-1 so all §8 features are active
        migrate_rev6.migrate(self.root)
        preset_settings.apply(
            self.root, upgrade=True, choice='from-now',
            owner_note='test upgrade', host='codex', model='test', library=self.lib_copy,
        )

        self.server = studio.serve(
            self.root, 0, recent_path=self.recent_file, library=self.lib_copy, poll_interval=0.05,
        )
        self.port = self.server.server_address[1]
        self.server.RequestHandlerClass = studio.handler_for(
            self.root, self.port, recent_path=self.recent_file, library=self.lib_copy,
            poll_interval=0.05, stop_event=self.server._vibe2_stop,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.port}'
        self.prod_token = build_studio.production_identity(self.root)['token']

    def call(self, path, body=None, headers=None, production=...):
        hdrs = dict(headers or {})
        tok = self.prod_token if production is ... else production
        if tok is not None:
            hdrs.setdefault('X-Vibe2-Production', tok)
        data = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data = json.dumps(body).encode('utf-8')
                hdrs.setdefault('Content-Type', 'application/json')
            else:
                data = body
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs,
                                     method='POST' if body is not None else 'GET')
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read()
                try:
                    return resp.status, json.loads(raw)
                except ValueError:
                    return resp.status, raw
        except urllib.error.HTTPError as err:
            raw = err.read()
            try:
                return err.code, json.loads(raw)
            except ValueError:
                return err.code, raw

    def test_security_host_origin_content_type_and_unknown_post(self):
        self.assertEqual(self.call('/api/state', headers={'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.call('/api/file', b'plain', {'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.call('/api/nope', {'x': 1})[0], 403)

    def test_file_and_json_writes_hash_checked_and_409_conflict(self):
        # GET /api/file
        status, info = self.call('/api/file?path=03_shotboard/shotboard.json')
        self.assertEqual(status, 200)
        base_hash = info['hash']
        self.assertTrue(base_hash.startswith('sha256:'))

        # Refusal on forbidden paths
        self.assertEqual(self.call('/api/file?path=state.json')[0], 400)
        self.assertEqual(self.call('/api/file?path=log/approvals.jsonl')[0], 400)
        self.assertEqual(self.call('/api/file?path=03_shotboard/rev/001/shotboard.json')[0], 400)
        self.assertEqual(self.call('/api/file?path=03_shotboard/missing.json')[0], 404)

        # POST /api/json edits S03 intended_frames (S03 is index 2)
        status, res = self.call('/api/json', {
            'path': '03_shotboard/shotboard.json',
            'pointer': '/shots/2/intended_frames',
            'value': 96,
            'base_hash': base_hash,
            'reason': 'Studio edit S03 frames',
        })
        self.assertEqual(status, 200, res)
        new_hash = res['hash']
        self.assertNotEqual(new_hash, base_hash)
        self.assertEqual(res['change']['who'], {'host': 'studio'})

        # Agent sees the change via changes.since
        seen = changes.since(self.root, 'claude-code')
        self.assertTrue(any('96' in row['summary'] for row in seen))

        # Second tab with stale base_hash gets 409 Conflict with current_hash
        status, conflict = self.call('/api/json', {
            'path': '03_shotboard/shotboard.json',
            'pointer': '/shots/2/intended_frames',
            'value': 84,
            'base_hash': base_hash,
            'reason': 'stale second tab',
        })
        self.assertEqual(status, 409, conflict)
        self.assertEqual(conflict['current_hash'], new_hash)

        # POST /api/file write + 409 conflict
        st, f_info = self.call('/api/file?path=02_screenplay/screenplay.md')
        self.assertEqual(st, 200)
        st, wres = self.call('/api/file', {
            'path': '02_screenplay/screenplay.md',
            'content': f_info['content'] + '\n',
            'base_hash': f_info['hash'],
            'reason': 'add trailing newline',
        })
        self.assertEqual(st, 200, wres)
        st, wconf = self.call('/api/file', {
            'path': '02_screenplay/screenplay.md',
            'content': 'stale overwrite',
            'base_hash': f_info['hash'],
            'reason': 'stale',
        })
        self.assertEqual(st, 409, wconf)
        self.assertEqual(wconf['current_hash'], wres['hash'])

        # State reports step 03 as edited since approval
        st, state_body = self.call('/api/state')
        self.assertEqual(st, 200)
        self.assertIn('03', state_body['edited_steps'])

    def test_projects_list_new_duplicate_and_open(self):
        st, listing = self.call('/api/projects')
        self.assertEqual(st, 200)
        self.assertEqual(listing['current'], str(self.root))

        # Duplicate current production
        st, dup = self.call('/api/projects/duplicate', {'to_slug': 'lm-copy', 'name': 'LM Copy'})
        self.assertEqual(st, 200, dup)
        dup_path = Path(dup['current'])
        self.assertTrue((dup_path / 'project.json').is_file())
        dup_token = dup['production']['token']
        # Duplicate again to same slug fails
        self.assertEqual(self.call('/api/projects/duplicate', {'to_slug': 'lm-copy'}, production=dup_token)[0], 400)

        # Create new production
        parent = self.env_dir / 'prods'
        parent.mkdir()
        st, created = self.call('/api/projects/new', {
            'parent_dir': str(parent), 'slug': 'fresh-film', 'name': 'Fresh Film',
        })
        self.assertEqual(st, 200, created)
        self.assertTrue((parent / 'fresh-film' / 'project.json').is_file())

        # Open original back
        st, reopened = self.call('/api/projects/open', {'path': str(self.root)})
        self.assertEqual(st, 200, reopened)
        self.assertEqual(reopened['current'], str(self.root))

        # Open non-production fails
        not_prod = self.env_dir / 'empty-dir'
        not_prod.mkdir()
        self.assertEqual(self.call('/api/projects/open', {'path': str(not_prod)})[0], 400)

    def test_library_fork_settings_impact_apply_and_stale_dismiss(self):
        st, lib_body = self.call('/api/library')
        self.assertEqual(st, 200)
        self.assertTrue(any(p['id'] == 'suspense' for p in lib_body['presets']))

        # Fork style normal -> riki-classic
        st, forked = self.call('/api/library/fork', {
            'kind': 'style', 'from': 'normal@1.0.0', 'name': 'Riki Classic', 'intent': 'Tighter cuts',
        })
        self.assertEqual(st, 200, forked)
        self.assertEqual(forked['preset']['id'], 'riki-classic')

        # Forking as Normal is refused
        self.assertEqual(self.call('/api/library/fork', {
            'kind': 'style', 'from': 'normal@1.0.0', 'name': 'Normal', 'intent': 'bad',
        })[0], 400)

        # Give riki-classic a different shot_length_frames.typical in isolated library so impact fires
        pfile = self.lib_copy / 'styles/riki-classic/1.0.0/preset.json'
        pdoc = json.loads(pfile.read_text())
        pdoc['fields'] = {'shot_length_frames': {'typical': [24, 72]}}
        pfile.write_text(json.dumps(pdoc, indent=2))

        st, imp = self.call('/api/settings/impact', {'kind': 'style', 'to': 'riki-classic@1.0.0'})
        self.assertEqual(st, 200, imp)
        self.assertTrue(imp['requires_choice'])
        self.assertTrue(any(item['step'] == '03' for item in imp['stale']))

        # Apply with from-now
        st, applied = self.call('/api/settings/apply', {
            'kind': 'style', 'to': 'riki-classic@1.0.0', 'choice': 'from-now',
        })
        self.assertEqual(st, 200, applied)

        # Dismiss a stale item
        st, dismissed = self.call('/api/stale/dismiss', {'step': '03', 'item': None})
        self.assertEqual(st, 200, dismissed)
        self.assertFalse(any(i['step'] == '03' for i in dismissed['items']))

        # Scene mix: 50/50 tie without tie-break refused; 60/40 succeeds
        self.assertEqual(self.call('/api/settings/impact', {
            'scene': 'SC01', 'mix': {'suspense': 50, 'comedy': 50},
        })[0], 400)
        st, mix_imp = self.call('/api/settings/impact', {
            'scene': 'SC01', 'mix': {'suspense': 60, 'comedy': 40},
        })
        self.assertEqual(st, 200, mix_imp)
        self.assertEqual(mix_imp['info']['lead'], 'suspense')

    def test_prompts_feedback_teach_learning_and_approve(self):
        # Build a traced prompt and verify /api/prompts returns it
        src = self.root / '10_takes/C02/h3.src.md'
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(
            'Low camera on the forest floor. [[src: look.normal@1.0.0#palette.rule; S03.camera]]\n',
            encoding='utf-8',
        )
        tracing.build(self.root, '10_takes/C02/h3.src.md', '10_takes/C02/h3.prompt.txt', 'h3')
        st, prompts = self.call('/api/prompts')
        self.assertEqual(st, 200, prompts)
        self.assertTrue(any(p['item'] == 'C02' and not p['untraced'] for p in prompts['items']))

        # Feedback defaults Teach off; missing what is refused
        self.assertEqual(self.call('/api/feedback', {
            'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
            'verdict': 'needs_change', 'what': [], 'note': 'missing category',
        })[0], 400)

        st, sig = self.call('/api/feedback', {
            'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
            'verdict': 'needs_change', 'what': ['timing'], 'note': 'Hold longer after contact',
        })
        self.assertEqual(st, 200, sig)
        self.assertFalse(sig['teach']['on'])

        # Owner explicitly turns Teach on for genre:suspense
        st, t_row = self.call('/api/feedback/teach', {'signal': sig['id'], 'target': 'genre:suspense'})
        self.assertEqual(st, 200, t_row)
        self.assertTrue(t_row['teach']['on'])

        # Unknown signal refused
        self.assertEqual(self.call('/api/feedback/teach', {'signal': 'F9999', 'target': 'genre:suspense'})[0], 400)

        # Learning pending shows signal
        st, lrn = self.call('/api/learning')
        self.assertEqual(st, 200, lrn)
        self.assertEqual(lrn['pending_count'], 1)
        self.assertIn('genre:suspense', lrn['pending'])

        # Draft proposal + decide reject/approve refusal when not fixture_ready
        prop = learning.draft(
            self.root, {'kind': 'genre', 'id': 'suspense'}, [sig['id']], 'minor',
            [{'op': 'add', 'path': '/fields/cut_motivation_rules/-', 'value': 'Hold 12 frames after contact.'}],
            who={'host': 'codex', 'model': 'test'}, library=self.lib_copy,
        )
        # Approving before fixture_ready is refused
        self.assertEqual(self.call('/api/learning/decide', {
            'proposal': prop['id'], 'decision': 'approve',
        })[0], 400)

        # Attach fixtures then approve via Studio API
        old_fix = self.root / 'feedback/proposals/PRP-001/old_out'
        new_fix = self.root / 'feedback/proposals/PRP-001/new_out'
        old_fix.mkdir(parents=True)
        new_fix.mkdir(parents=True)
        (old_fix / 'shot.txt').write_text('old timing\n')
        (new_fix / 'shot.txt').write_text('new timing\n')
        learning.fixture(self.root / 'feedback/proposals/PRP-001/proposal.json', old_fix, new_fix, notes='ok')

        st, decided = self.call('/api/learning/decide', {'proposal': prop['id'], 'decision': 'approve'})
        self.assertEqual(st, 200, decided)
        self.assertEqual(decided['status'], 'approved')
        self.assertTrue((self.lib_copy / 'genres/suspense/1.1.0/preset.json').is_file())

        # Approve endpoint with optional feedback_line creates approve_note (Teach off)
        sfile = self.root / '02_screenplay/screenplay.md'
        sfile.write_text(sfile.read_text() + '\n<!-- studio tweak -->\n')
        st, ap = self.call('/api/approve', {
            'step': '02', 'files': ['02_screenplay/screenplay.md'],
            'owner_note': 'Approved in Studio test',
            'feedback_line': 'Keep dialogue tighter next time',
        })
        self.assertEqual(st, 200, ap)
        self.assertEqual(ap['approval']['revision'], '002')
        self.assertEqual(ap['feedback']['kind'], 'approve_note')
        self.assertFalse(ap['feedback']['teach']['on'])

    def test_sse_events_stream_reports_file_change(self):
        received = []

        def reader():
            req = urllib.request.Request(
                self.base + '/api/events',
                headers={'X-Vibe2-Production': self.prod_token},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.headers.get('Content-Type'), 'text/event-stream')
                for raw in resp:
                    line = raw.decode('utf-8').strip()
                    if line.startswith('data: '):
                        received.append(json.loads(line[6:]))
                        break

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        time.sleep(0.15)
        (self.root / '02_screenplay/screenplay.md').write_text('# Changed externally\n')
        t.join(timeout=3)
        self.assertTrue(received, 'SSE stream did not emit a changed event')
        self.assertEqual(received[0]['type'], 'changed')
        self.assertIn('02_screenplay/screenplay.md', received[0]['files'])

    def test_finding3_read_once_hash_once(self):
        # Verify GET /api/file and collect() derive content and hash from a single bytes read.
        st, f = self.call('/api/file?path=02_screenplay/screenplay.md')
        self.assertEqual(st, 200)
        import hashlib
        expected = 'sha256:' + hashlib.sha256(f['content'].encode('utf-8')).hexdigest()
        self.assertEqual(f['hash'], expected)
        st, state_body = self.call('/api/state')
        self.assertEqual(st, 200)
        self.assertEqual(
            state_body['file_hashes']['02_screenplay/screenplay.md'],
            'sha256:' + hashlib.sha256(state_body['screenplay'].encode('utf-8')).hexdigest(),
        )

    def test_finding5_traced_prompt_edit_records_signal_and_hides_stale_trace(self):
        src = self.root / '10_takes/C02/h3.src.md'
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(
            'Low camera on the forest floor. [[src: look.normal@1.0.0#palette.rule; S03.camera]]\n'
            'Mouse runs right across leaves. [[src: genre.normal@1.0.0#audience_knowledge.rule]]\n',
            encoding='utf-8',
        )
        tracing.build(self.root, '10_takes/C02/h3.src.md', '10_takes/C02/h3.prompt.txt', 'h3')
        st, before = self.call('/api/prompts')
        self.assertEqual(st, 200)
        p_before = next(p for p in before['items'] if p['item'] == 'C02')
        self.assertFalse(p_before['untraced'])
        self.assertIsNotNone(p_before['trace'])

        # Edit line 1 through POST /api/file -> must create edit feedback signal and hide stale trace
        st, saved = self.call('/api/file', {
            'path': '10_takes/C02/h3.prompt.txt',
            'content': 'Tighter low camera on the forest floor.\nMouse runs right across leaves.\n',
            'base_hash': p_before['hash'],
            'reason': 'Studio prompt tweak',
        })
        self.assertEqual(st, 200, saved)

        # Edit signal captured with line 1's traced sources
        edits = [s for s in feedbacks.effective(self.root) if s['kind'] == 'edit']
        self.assertTrue(edits, 'Expected an edit feedback signal when saving a traced prompt')
        self.assertIn('look.normal@1.0.0#palette.rule', edits[-1]['trace'])

        # Subsequent /api/prompts marks prompt untraced + trace_stale and does not return stale citations
        st, after = self.call('/api/prompts')
        self.assertEqual(st, 200)
        p_after = next(p for p in after['items'] if p['item'] == 'C02')
        self.assertTrue(p_after['untraced'])
        self.assertTrue(p_after['trace_stale'])
        self.assertIsNone(p_after['trace'])

    def test_finding10_production_boundary_refuses_symlinks(self):
        outside = self.env_dir / 'secret_outside.txt'
        outside.write_text('top secret outside production\n', encoding='utf-8')
        # Symlink inside prompt history and blender clips must be ignored by collectors
        hist_dir = self.root / 'prompts/history/image/P004'
        hist_dir.mkdir(parents=True, exist_ok=True)
        (hist_dir / '2026-12-15-leak.txt').symlink_to(outside)
        clips_dir = self.root / '08_blender/clips'
        clips_dir.mkdir(parents=True, exist_ok=True)
        (clips_dir / 'C02_leak.png').symlink_to(outside)

        self.assertEqual(build_studio._prompt_history(self.root, 'image', 'P004'), [])
        self.assertFalse(any('C02_leak.png' in m['file'] for m in build_studio.clip_media(self.root, 'C02')))

        # Project duplication must refuse any symlink inside the production
        st, dup_err = self.call('/api/projects/duplicate', {'to_slug': 'bad-dup'})
        self.assertEqual(st, 400, dup_err)
        self.assertIn('symlink', dup_err['error'])
        self.assertFalse((self.root.parent / 'bad-dup').exists())

    def test_finding13_beat_genres_and_beat_map_counts(self):
        # Set SC01 mix to suspense 60 / comedy 40 (lead = suspense)
        preset_settings.apply(
            self.root, scene='SC01', mix={'suspense': 60, 'comedy': 40},
            choice='from-now', owner_note='set mix', host='codex', model='test', library=self.lib_copy,
        )
        sb_path = self.root / '03_shotboard/shotboard.json'
        board = json.loads(sb_path.read_text(encoding='utf-8'))
        board['beat_map'] = {'B01': ['S01'], 'B02': ['S02'], 'B03': ['S03']}
        board['beat_genres'] = {'B02': 'comedy'}
        # Decoy per-shot genre must be ignored in favor of beat_genres + scene lead
        for s in board['shots']:
            s['genre'] = 'comedy'
        sb_path.write_text(json.dumps(board, indent=2), encoding='utf-8')

        st, state_body = self.call('/api/state')
        self.assertEqual(st, 200, state_body)
        sc01 = state_body['scenes_mix']['SC01']
        self.assertEqual(sc01['lead'], 'suspense')
        self.assertEqual(sc01['actual_beats'], {'suspense': 2, 'comedy': 1})

    def test_item_a_cross_production_write_read_sse_refused(self):
        # Missing production identity is refused on production-scoped reads/writes/SSE.
        st, err = self.call('/api/state', production=None)
        self.assertEqual(st, 400, err)
        self.assertEqual(err['code'], 'production_required')
        st, err = self.call('/api/json', {
            'path': '03_shotboard/shotboard.json',
            'pointer': '/shots/2/intended_frames',
            'value': 96,
            'base_hash': None,
        }, production=None)
        self.assertEqual(st, 400, err)
        self.assertEqual(err['code'], 'production_required')
        st, err = self.call('/api/events?once=1', production=None)
        self.assertEqual(st, 400, err)
        self.assertEqual(err['code'], 'production_required')

        # Tab B reads S03 hash on original production and opens an SSE stream bound to it.
        st, sb_info = self.call('/api/file?path=03_shotboard/shotboard.json')
        self.assertEqual(st, 200)
        orig_hash = sb_info['hash']
        orig_frames = json.loads(sb_info['content'])['shots'][2]['intended_frames']
        orig_token = self.prod_token

        sse_events = []

        def sse_reader():
            req = urllib.request.Request(
                self.base + '/api/events',
                headers={'X-Vibe2-Production': orig_token},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                for raw in resp:
                    line = raw.decode('utf-8').strip()
                    if line.startswith('data: '):
                        sse_events.append(json.loads(line[6:]))
                        break

        t = threading.Thread(target=sse_reader, daemon=True)
        t.start()
        time.sleep(0.12)

        # Tab A duplicates the production -> server switches to lm-dup (same file hashes!).
        st, dup = self.call('/api/projects/duplicate', {'to_slug': 'lm-dup', 'name': 'LM Dup'})
        self.assertEqual(st, 200, dup)
        dup_path = Path(dup['current'])
        t.join(timeout=3)

        # Tab B's SSE stream must report production_changed (not silently follow lm-dup).
        self.assertTrue(sse_events, 'Expected SSE production_changed event')
        self.assertEqual(sse_events[0]['type'], 'production_changed')
        self.assertEqual(sse_events[0]['expected']['token'], orig_token)
        self.assertEqual(sse_events[0]['current']['path'], str(dup_path))

        # Tab B tries to save S03 frames, read state/file, leave feedback, or reconnect SSE
        # using its original production identity -> ALL must be refused with 409 production_mismatch.
        st, w_err = self.call('/api/json', {
            'path': '03_shotboard/shotboard.json',
            'pointer': '/shots/2/intended_frames',
            'value': 132,
            'base_hash': orig_hash,
            'reason': 'Tab B stale-production write',
        }, production=orig_token)
        self.assertEqual(st, 409, w_err)
        self.assertEqual(w_err['code'], 'production_mismatch')

        st, f_err = self.call('/api/file', {
            'path': '02_screenplay/screenplay.md',
            'content': 'should not land in dup\n',
            'base_hash': None,
        }, production=orig_token)
        self.assertEqual(st, 409, f_err)
        self.assertEqual(f_err['code'], 'production_mismatch')

        self.assertEqual(self.call('/api/state', production=orig_token)[0], 409)
        self.assertEqual(self.call('/api/file?path=03_shotboard/shotboard.json', production=orig_token)[0], 409)
        self.assertEqual(self.call('/api/events?once=1', production=orig_token)[0], 409)

        # Duplicate production must be completely untouched.
        dup_board = json.loads((dup_path / '03_shotboard/shotboard.json').read_text(encoding='utf-8'))
        self.assertEqual(dup_board['shots'][2]['intended_frames'], orig_frames)

        # Switching server back to original allows Tab B's pending edit to save into original only.
        st, reopened = self.call('/api/projects/open', {'path': str(self.root)})
        self.assertEqual(st, 200, reopened)
        st, saved = self.call('/api/json', {
            'path': '03_shotboard/shotboard.json',
            'pointer': '/shots/2/intended_frames',
            'value': 132,
            'base_hash': orig_hash,
            'reason': 'Tab B save after switch back',
        }, production=orig_token)
        self.assertEqual(st, 200, saved)
        orig_board = json.loads((self.root / '03_shotboard/shotboard.json').read_text(encoding='utf-8'))
        self.assertEqual(orig_board['shots'][2]['intended_frames'], 132)
        dup_board_after = json.loads((dup_path / '03_shotboard/shotboard.json').read_text(encoding='utf-8'))
        self.assertEqual(dup_board_after['shots'][2]['intended_frames'], orig_frames)

    def test_item_c_trusted_studio_payload_field_has_no_effect(self):
        # Payload field trusted_studio=True cannot bypass validation or turn Teach on by itself.
        st, err = self.call('/api/feedback', {
            'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
            'verdict': 'needs_change',
            'what': [],
            'note': 'missing category',
            'trusted_studio': True,
        })
        self.assertEqual(st, 400, err)

        st, row1 = self.call('/api/feedback', {
            'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
            'verdict': 'needs_change',
            'what': ['timing'],
            'note': 'payload tries trusted_studio=True',
            'trusted_studio': True,
        })
        self.assertEqual(st, 200, row1)
        self.assertFalse(row1['teach']['on'])
        self.assertNotIn('trusted_studio', row1)

        # Payload field trusted_studio=False cannot override server-side trusted_studio=True.
        st, row2 = self.call('/api/feedback', {
            'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
            'verdict': 'needs_change',
            'what': ['camera'],
            'note': 'owner turns teach on with decoy trusted_studio=False',
            'teach': {'on': True, 'target': 'genre:suspense'},
            'trusted_studio': False,
        })
        self.assertEqual(st, 200, row2)
        self.assertTrue(row2['teach']['on'])
        self.assertNotIn('trusted_studio', row2)

        st, trow = self.call('/api/feedback/teach', {
            'signal': row1['id'],
            'target': 'genre:suspense',
            'trusted_studio': False,
        })
        self.assertEqual(st, 200, trow)
        self.assertTrue(trow['teach']['on'])
        self.assertNotIn('trusted_studio', trow)

    def test_item_d_collect_reads_each_editable_file_once(self):
        # Pick an existing approved panel so it is collected in BOTH panels AND prompts/index.json.
        baseline = build_studio.collect(self.root, library=self.lib_copy)
        panel_id = next(iter(baseline['panels']))
        panel_rel = baseline['panels'][panel_id]['prompt_path']
        panel_path = self.root / panel_rel
        panel_path.parent.mkdir(parents=True, exist_ok=True)
        panel_path.write_text('Wide establishing shot of sunlit clearing.\n', encoding='utf-8')
        pindex = self.root / 'prompts/index.json'
        pindex.parent.mkdir(parents=True, exist_ok=True)
        pindex.write_text(json.dumps({
            'items': [{'target': 'image', 'item': panel_id, 'prompt': panel_rel}],
        }), encoding='utf-8')

        counts = {}
        real_read = build_studio.read_text_and_hash

        def counted_read(path):
            key = str(Path(path).resolve())
            counts[key] = counts.get(key, 0) + 1
            return real_read(path)

        build_studio.read_text_and_hash = counted_read
        try:
            data = build_studio.collect(self.root, library=self.lib_copy)
        finally:
            build_studio.read_text_and_hash = real_read

        self.assertEqual(counts.get(str(panel_path.resolve()), 0), 1,
                         f'Expected {panel_rel} to be read once per collect(), got {counts}')
        p_item = next(p for p in data['prompts']['items'] if p['prompt'] == panel_rel)
        self.assertEqual(data['panels'][panel_id]['prompt'], p_item['text'])
        self.assertEqual(data['file_hashes'][panel_rel], p_item['hash'])

    def test_item_p2_project_summary_refuses_symlinked_project_json(self):
        secret = self.env_dir / 'outside_project.json'
        secret.write_text(json.dumps({
            'name': 'LEAKED_NAME', 'slug': 'leaked-slug', 'preset_format': 'library-1',
        }), encoding='utf-8')

        # Directory with ONLY a symlinked project.json is not a valid production and is never read.
        fake_only = self.env_dir / 'symlink-only-prod'
        fake_only.mkdir()
        (fake_only / 'project.json').symlink_to(secret)
        self.assertFalse(studio._is_production(fake_only))
        summary = studio._project_summary(fake_only)
        self.assertEqual(summary['name'], 'symlink-only-prod')
        self.assertEqual(summary['slug'], 'symlink-only-prod')
        self.assertIsNone(summary['preset_format'])
        self.assertEqual(self.call('/api/projects/open', {'path': str(fake_only)})[0], 400)

        # Directory with real state.json + symlinked project.json still refuses symlinked project.json.
        mixed = self.env_dir / 'mixed-symlink-prod'
        mixed.mkdir()
        (mixed / 'state.json').write_text('{"production": "mixed"}\n', encoding='utf-8')
        (mixed / 'project.json').symlink_to(secret)
        summary_mixed = studio._project_summary(mixed)
        self.assertNotEqual(summary_mixed['name'], 'LEAKED_NAME')
        self.assertIsNone(summary_mixed['preset_format'])

    def test_finding_q_invalid_trace_shows_untraced_with_reason_in_working_and_history(self):
        src = self.root / '10_takes/C02/h3.src.md'
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(
            'Low camera on the forest floor. [[src: look.normal@1.0.0#palette.rule; S03.camera]]\n',
            encoding='utf-8',
        )
        tracing.build(self.root, '10_takes/C02/h3.src.md', '10_takes/C02/h3.prompt.txt', 'h3')

        # Tamper with an otherwise intact sidecar (valid JSON + matching sha256 + matching line hash)
        # in BOTH the working trace and the history trace by citing an invented unpinned preset.
        bad_ref = 'genre.invented@9.9.9#unknown'
        working_trace = self.root / '10_takes/C02/h3.prompt.txt.trace.json'
        hist_traces = list((self.root / 'prompts/history/h3/C02').glob('*.txt.trace.json'))
        self.assertTrue(hist_traces, 'Expected trace.build() to write a history trace sidecar')
        for tpath in [working_trace, *hist_traces]:
            doc = json.loads(tpath.read_text(encoding='utf-8'))
            doc['lines'][0]['sources'] = [bad_ref]
            tpath.write_text(json.dumps(doc, indent=2), encoding='utf-8')

        st, prompts = self.call('/api/prompts')
        self.assertEqual(st, 200, prompts)
        item = next(p for p in prompts['items'] if p['item'] == 'C02')

        # Working prompt view: untraced, no provenance, reason names the invalid citation.
        self.assertTrue(item['untraced'])
        self.assertIsNone(item['trace'])
        self.assertIsInstance(item['reason'], str)
        self.assertIn(bad_ref, item['reason'])

        # History view: untraced, no provenance, reason names the invalid citation.
        self.assertTrue(item['history'])
        hist_entry = item['history'][0]
        self.assertTrue(hist_entry['untraced'])
        self.assertIsNone(hist_entry['trace'])
        self.assertIsInstance(hist_entry['reason'], str)
        self.assertIn(bad_ref, hist_entry['reason'])

    def test_missing_frozen_shotboard_builds_studio_and_marks_step_stale(self):
        frozen_sb = self.root / '03_shotboard/rev/001/shotboard.json'
        working_sb = self.root / '03_shotboard/shotboard.json'
        self.assertTrue(frozen_sb.is_file())
        frozen_sb.unlink()
        if working_sb.is_file():
            working_sb.unlink()
        self.cli('rebuild')

        # Studio must still build without raising "missing file" (even via _scenes_mix -> count_beats).
        build_studio.build(self.root, library=self.lib_copy)
        self.assertTrue((self.root / 'studio.html').is_file())

        data = build_studio.collect(self.root, library=self.lib_copy)
        self.assertEqual(data['state']['steps']['03']['status'], 'stale')
        self.assertEqual(data['approved_shotboard'], {})
        stale_items = data['stale']['items']
        self.assertTrue(
            any(s.get('step') == '03' and s.get('path') == '03_shotboard/rev/001/shotboard.json'
                for s in stale_items),
            f'Expected step 03 stale entry with missing path, got {stale_items}',
        )


if __name__ == '__main__':
    unittest.main()

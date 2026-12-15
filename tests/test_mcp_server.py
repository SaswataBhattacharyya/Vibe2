"""End-to-end tests for the optional Vibe2 stdio MCP server (core/specs/mcp.md)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'scripts' / 'mcp_server.py'


class StdioMCPClient:
    """Minimal stdio JSON-RPC 2.0 test client with optional elicitation responder."""

    def __init__(self, productions_dir, library_dir, recent_file):
        self.proc = subprocess.Popen(
            [
                sys.executable, str(SERVER),
                '--productions', str(productions_dir),
                '--library', str(library_dir),
                '--recent', str(recent_file),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._id = 0

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        for stream in (self.proc.stdout, self.proc.stderr):
            if stream:
                try:
                    stream.close()
                except OSError:
                    pass

    def send_raw(self, text):
        self.proc.stdin.write(text + '\n')
        self.proc.stdin.flush()

    def send(self, payload):
        self.send_raw(json.dumps(payload, ensure_ascii=False))

    def recv(self):
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read() if self.proc.stderr else ''
            raise AssertionError(f'MCP server exited unexpectedly. stderr={err!r}')
        return json.loads(line)

    def request(self, method, params=None, *, on_elicitation=None):
        self._id += 1
        req_id = self._id
        msg = {'jsonrpc': '2.0', 'id': req_id, 'method': method}
        if params is not None:
            msg['params'] = params
        self.send(msg)
        elicitations = []
        while True:
            reply = self.recv()
            if reply.get('method') == 'elicitation/create' and 'id' in reply:
                elicitations.append(reply)
                if on_elicitation is None:
                    response = {'action': 'decline'}
                else:
                    response = on_elicitation(reply['params'])
                self.send({'jsonrpc': '2.0', 'id': reply['id'], 'result': response})
                continue
            if reply.get('id') == req_id:
                return reply, elicitations

    def notify(self, method, params=None):
        msg = {'jsonrpc': '2.0', 'method': method}
        if params is not None:
            msg['params'] = params
        self.send(msg)

    def call_tool(self, name, arguments=None, *, on_elicitation=None):
        reply, elicitations = self.request(
            'tools/call',
            {'name': name, 'arguments': arguments or {}},
            on_elicitation=on_elicitation,
        )
        assert 'result' in reply, f'Expected tool result, got {reply}'
        res = reply['result']
        text = res['content'][0]['text']
        return res['isError'], json.loads(text), elicitations


class MCPServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.prods = self.base / 'productions'
        self.prods.mkdir()
        self.lib_copy = self.base / 'library'
        shutil.copytree(ROOT / 'library', self.lib_copy)
        self.recent = self.base / 'recent.json'

    def start_client(self, *, elicitation=True, protocol_version='2025-11-25'):
        client = StdioMCPClient(self.prods, self.lib_copy, self.recent)
        self.addCleanup(client.close)
        caps = {'elicitation': {'form': {}}} if elicitation else {}
        reply, _ = client.request('initialize', {
            'protocolVersion': protocol_version,
            'capabilities': caps,
            'clientInfo': {'name': 'test-client', 'version': '0.1.0'},
        })
        self.assertIn('result', reply)
        self.assertEqual(reply['result']['protocolVersion'], protocol_version)
        self.assertEqual(reply['result']['serverInfo']['name'], 'vibe2')
        client.notify('notifications/initialized')
        return client

    def test_tools_list_and_safety_boundaries(self):
        client = self.start_client(elicitation=True)
        pong, _ = client.request('ping')
        self.assertEqual(pong['result'], {})

        reply, _ = client.request('tools/list')
        tools = reply['result']['tools']
        names = {t['name'] for t in tools}
        expected = {
            'vibe2_productions', 'vibe2_new_production', 'vibe2_status',
            'vibe2_read', 'vibe2_write', 'vibe2_changes',
            'vibe2_route_show', 'vibe2_route_set', 'vibe2_settings',
            'vibe2_trace', 'vibe2_feedback_add', 'vibe2_teach',
            'vibe2_learn', 'vibe2_ask', 'vibe2_job', 'vibe2_takes', 'vibe2_approve',
        }
        self.assertEqual(expected, names)
        # No tool may start generation, run Blender, or delete anything.
        forbidden = ('generate', 'render', 'blender', 'comfy', 'delete', 'remove', 'rm')
        for tool in tools:
            lname = tool['name'].lower()
            for word in forbidden:
                self.assertNotIn(word, lname, f'Forbidden capability in tool name: {tool["name"]}')

    def test_end_to_end_new_production_approve_01_to_03_with_elicitation_and_stale_write(self):
        client = self.start_client(elicitation=True)

        # Create fresh production seeded with steps 01, 02, 03 working files
        is_err, created, _ = client.call_tool('vibe2_new_production', {
            'slug': 'mcp-lion',
            'name': 'MCP Lion',
            'example': 'lion-and-mouse',
            'steps': ['01', '02', '03'],
        })
        self.assertFalse(is_err, created)
        prod_path = Path(created['production'])
        self.assertTrue((prod_path / 'project.json').is_file())

        # vibe2_productions lists it
        is_err, listing, _ = client.call_tool('vibe2_productions')
        self.assertFalse(is_err, listing)
        self.assertTrue(any(p['slug'] == 'mcp-lion' and p['next_step'] == '01' for p in listing['productions']))

        # Status starts at step 01
        is_err, status, _ = client.call_tool('vibe2_status', {'production': 'mcp-lion'})
        self.assertFalse(is_err, status)
        self.assertEqual(status['next_step'], '01')

        # Add required sound_cues legend to seeded shotboard via vibe2_read + vibe2_write
        is_err, sb_read, _ = client.call_tool('vibe2_read', {
            'production': 'mcp-lion',
            'path': '03_shotboard/shotboard.json',
        })
        self.assertFalse(is_err, sb_read)
        sb_doc = json.loads(sb_read['content'])
        sb_doc['sound_cues'] = {
            'Q001': {'kind': 'soft', 'description': 'soft forest wind and birds'},
            'Q002': {'kind': 'soft', 'description': 'sharp paw thump on leaves'},
            'Q003': {'kind': 'soft', 'description': 'mouse squeak and rustle'},
        }
        for shot in sb_doc.get('shots', []):
            framing = shot.setdefault('framing', {
                'size': 'wide', 'angle': 'eye level', 'lens_mm': 35, 'sensor_mm': 36,
                'composition': 'Centered clearing',
            })
            framing.setdefault('setup', 'A')
            if isinstance(shot.get('camera'), dict) and shot['camera'].get('move') == 'push-in':
                shot['camera']['move'] = 'push'
        is_err, sb_write, _ = client.call_tool('vibe2_write', {
            'production': 'mcp-lion',
            'path': '03_shotboard/shotboard.json',
            'content': json.dumps(sb_doc, indent=2, sort_keys=True) + '\n',
            'base_hash': sb_read['hash'],
            'reason': 'Add sound_cues legend for library-1 shotboard validation',
            'host': 'antigravity',
            'model': 'test-model',
        })
        self.assertFalse(is_err, sb_write)

        # Approve steps 01, 02, 03 with elicitation answered by the test client
        accept = lambda _params: {'action': 'accept', 'content': {'owner_words': 'Looks good, approve it.'}}
        steps_files = [
            ('01', ['00_brief/brief.md', '01_direction/direction.json']),
            ('02', ['02_screenplay/screenplay.md']),
            ('03', ['03_shotboard/shotboard.json']),
        ]
        for step, files in steps_files:
            is_err, res, elicits = client.call_tool('vibe2_approve', {
                'production': 'mcp-lion',
                'action': 'approve',
                'step': step,
                'files': files,
                'host': 'antigravity',
                'model': 'test-model',
            }, on_elicitation=accept)
            self.assertFalse(is_err, f'Step {step} failed: {res}')
            self.assertEqual(len(elicits), 1, f'Expected elicitation for step {step}')
            self.assertEqual(elicits[0]['params']['mode'], 'form')
            self.assertIn('[via: mcp, source: elicitation]', res['owner_note'])

        is_err, status, _ = client.call_tool('vibe2_status', {'production': 'mcp-lion'})
        self.assertFalse(is_err, status)
        self.assertEqual(status['next_step'], '04')

        # vibe2_read + vibe2_write + stale hash refusal
        is_err, read_res, _ = client.call_tool('vibe2_read', {
            'production': 'mcp-lion',
            'path': '02_screenplay/screenplay.md',
            'reader': 'antigravity',
        })
        self.assertFalse(is_err, read_res)
        first_hash = read_res['hash']

        is_err, write_ok, _ = client.call_tool('vibe2_write', {
            'production': 'mcp-lion',
            'path': '02_screenplay/screenplay.md',
            'content': read_res['content'] + '\n<!-- mcp edit -->\n',
            'base_hash': first_hash,
            'reason': 'Tighten ending beat',
            'host': 'antigravity',
            'model': 'test-model',
        })
        self.assertFalse(is_err, write_ok)

        # Second write with stale first_hash must be refused (isError=True)
        is_err, write_stale, _ = client.call_tool('vibe2_write', {
            'production': 'mcp-lion',
            'path': '02_screenplay/screenplay.md',
            'content': 'overwrite with stale hash\n',
            'base_hash': first_hash,
            'reason': 'Stale write attempt',
            'host': 'antigravity',
            'model': 'test-model',
        })
        self.assertTrue(is_err, write_stale)
        self.assertIn('file changed', write_stale['error'])

        # vibe2_changes sees the logged edit
        is_err, chg, _ = client.call_tool('vibe2_changes', {
            'production': 'mcp-lion',
            'reader': 'claude-code',
        })
        self.assertFalse(is_err, chg)
        self.assertTrue(any(row['file'] == '02_screenplay/screenplay.md' for row in chg['changes']))

        # Route show + route set via elicitation
        is_err, r0, _ = client.call_tool('vibe2_route_show', {'production': 'mcp-lion'})
        self.assertFalse(is_err, r0)
        self.assertEqual(r0['default'], 'blender')

        is_err, r1, r_elicits = client.call_tool('vibe2_route_set', {
            'production': 'mcp-lion',
            'mode': 'direct_h3',
            'clip': 'C02',
            'host': 'antigravity',
            'model': 'test-model',
        }, on_elicitation=lambda _p: {'action': 'accept', 'content': {'owner_words': 'Use direct H3 for C02'}})
        self.assertFalse(is_err, r1)
        self.assertEqual(len(r_elicits), 1)
        self.assertEqual(r1['clips']['C02'], 'direct_h3')

        # Feedback add (Teach off) + Teach toggle via elicitation
        is_err, fb, _ = client.call_tool('vibe2_feedback_add', {
            'production': 'mcp-lion',
            'item': {'type': 'shot', 'id': 'S03', 'step': '03'},
            'verdict': 'needs_change',
            'what': ['timing'],
            'note': 'Hold 12 frames after contact',
            'host': 'antigravity',
            'model': 'test-model',
        })
        self.assertFalse(is_err, fb)
        self.assertFalse(fb['teach']['on'])

        is_err, taught, t_elicits = client.call_tool('vibe2_teach', {
            'production': 'mcp-lion',
            'signal': fb['id'],
            'target': 'genre:normal',
            'host': 'antigravity',
            'model': 'test-model',
        }, on_elicitation=lambda _p: {'action': 'accept', 'content': {'owner_words': 'Yes teach this'}})
        self.assertFalse(is_err, taught)
        self.assertEqual(len(t_elicits), 1)
        self.assertTrue(taught['teach']['on'])

        failed, result, _ = client.call_tool('vibe2_approve', dict(
            self.identity, production='mcp-lion', action='reopen', step='03'),
            on_elicitation=lambda _: {'action': 'accept', 'content': {'owner_words': 'Reopen board'}})
        self.assertFalse(failed, result)
        failed, result, _ = client.call_tool('vibe2_takes', {
            'production': 'mcp-lion', 'action': 'timing_draft'})
        self.assertTrue(failed, result)
        self.assertIn('03', result['error'])

    def test_owner_gate_refusals_elicitation_declined_no_owner_note_and_studio_host(self):
        # 1) Client WITH elicitation: declining or cancelling refuses approve, teach, and route_set
        client_e = self.start_client(elicitation=True)
        is_err, created, _ = client_e.call_tool('vibe2_new_production', {
            'slug': 'gate-test',
            'example': 'lion-and-mouse',
            'steps': ['01'],
        })
        self.assertFalse(is_err, created)

        # Declined elicitation on approve
        is_err, err, elicits = client_e.call_tool('vibe2_approve', {
            'production': 'gate-test',
            'action': 'approve',
            'step': '01',
            'files': ['00_brief/brief.md', '01_direction/direction.json'],
            'host': 'codex',
            'model': 'test-model',
        }, on_elicitation=lambda _p: {'action': 'decline'})
        self.assertTrue(is_err, err)
        self.assertEqual(len(elicits), 1)

        # Cancelled elicitation on route_set
        is_err, err, _ = client_e.call_tool('vibe2_route_set', {
            'production': 'gate-test',
            'mode': 'direct_h3',
            'host': 'codex',
            'model': 'test-model',
        }, on_elicitation=lambda _p: {'action': 'cancel'})
        self.assertTrue(is_err, err)

        # Create a feedback signal then decline elicitation on teach
        is_err, fb, _ = client_e.call_tool('vibe2_feedback_add', {
            'production': 'gate-test',
            'item': {'type': 'step', 'id': '01', 'step': '01'},
            'verdict': 'needs_change',
            'what': ['story'],
            'note': 'Check pacing',
            'host': 'codex',
            'model': 'test-model',
        })
        self.assertFalse(is_err, fb)

        is_err, err, _ = client_e.call_tool('vibe2_teach', {
            'production': 'gate-test',
            'signal': fb['id'],
            'target': 'genre:normal',
            'host': 'codex',
            'model': 'test-model',
        }, on_elicitation=lambda _p: {'action': 'decline'})
        self.assertTrue(is_err, err)

        # host: studio is always refused
        for tool_name, tool_args in [
            ('vibe2_approve', {
                'production': 'gate-test', 'action': 'approve', 'step': '01',
                'files': ['00_brief/brief.md', '01_direction/direction.json'],
                'host': 'studio', 'model': 'test-model', 'owner_note': 'spoof',
            }),
            ('vibe2_route_set', {
                'production': 'gate-test', 'mode': 'direct_h3',
                'host': 'studio', 'model': 'test-model', 'owner_note': 'spoof',
            }),
            ('vibe2_teach', {
                'production': 'gate-test', 'signal': fb['id'], 'target': 'genre:normal',
                'host': 'studio', 'model': 'test-model', 'owner_note': 'spoof',
            }),
        ]:
            is_err, err, _ = client_e.call_tool(tool_name, tool_args)
            self.assertTrue(is_err, f'host=studio must be refused for {tool_name}')
            self.assertIn('Studio', err['error'])

        # 2) Client WITHOUT elicitation: missing owner_note is refused; quoted owner_note works
        client_no = self.start_client(elicitation=False)
        is_err, err, elicits = client_no.call_tool('vibe2_approve', {
            'production': 'gate-test',
            'action': 'approve',
            'step': '01',
            'files': ['00_brief/brief.md', '01_direction/direction.json'],
            'host': 'claude-code',
            'model': 'test-model',
        })
        self.assertTrue(is_err, err)
        self.assertEqual(elicits, [])
        self.assertIn('owner_note', err['error'])

        is_err, err, _ = client_no.call_tool('vibe2_route_set', {
            'production': 'gate-test',
            'mode': 'direct_h3',
            'host': 'claude-code',
            'model': 'test-model',
        })
        self.assertTrue(is_err, err)
        self.assertIn('owner_note', err['error'])

        is_err, err, _ = client_no.call_tool('vibe2_teach', {
            'production': 'gate-test',
            'signal': fb['id'],
            'target': 'genre:normal',
            'host': 'claude-code',
            'model': 'test-model',
        })
        self.assertTrue(is_err, err)
        self.assertIn('owner_note', err['error'])

        # Providing quoted owner_note succeeds without elicitation
        is_err, ok_res, elicits = client_no.call_tool('vibe2_approve', {
            'production': 'gate-test',
            'action': 'approve',
            'step': '01',
            'files': ['00_brief/brief.md', '01_direction/direction.json'],
            'host': 'claude-code',
            'model': 'test-model',
            'owner_note': 'Approved in chat by owner.',
        })
        self.assertFalse(is_err, ok_res)
        self.assertEqual(elicits, [])
        self.assertIn('[via: mcp, source: owner_note]', ok_res['owner_note'])

    def test_malformed_json_and_protocol_errors_keep_server_alive(self):
        client = self.start_client(elicitation=False)

        # Malformed JSON -> -32700 Parse error
        client.send_raw('{not valid json')
        err1 = client.recv()
        self.assertEqual(err1['error']['code'], -32700)

        # Invalid Request -> -32600
        client.send({'jsonrpc': '1.0', 'id': 99})
        err2 = client.recv()
        self.assertEqual(err2['error']['code'], -32600)

        # Unknown method -> -32601
        err3, _ = client.request('nonexistent/method')
        self.assertEqual(err3['error']['code'], -32601)

        # Unknown tool -> -32602
        err4, _ = client.request('tools/call', {'name': 'vibe2_does_not_exist', 'arguments': {}})
        self.assertEqual(err4['error']['code'], -32602)

        # Server is still alive and answers ping cleanly
        pong, _ = client.request('ping')
        self.assertEqual(pong['result'], {})


    def production(self, client):
        failed, result, _ = client.call_tool('vibe2_new_production', {
            'slug': 'sample', 'example': 'lion-and-mouse', 'steps': ['01', '02', '03']})
        self.assertFalse(failed, result)
        return Path(result['production'])

    identity = {'production': 'sample', 'host': 'codex', 'model': 'test'}

    def test_protected_records_cannot_be_written_as_drafts(self):
        client = self.start_client(elicitation=False)
        root = self.production(client)
        for name in ('log/approvals.jsonl', './log/jobs.jsonl', 'state.json', 'project.json',
                     'settings/overrides.json', 'settings/stale.json', 'feedback/signals.jsonl',
                     'feedback/proposals/PRP-001/proposal.json', '07_clips//route.json', 'route.json',
                     '04_bible/character/CHR_lion/selected.json', '01_direction/rev/001/test.md',
                     '10_takes/C01/approved/T001/request.json', 'prompts/history/h3/C01/a.txt',
                     '11_edit/locked_cut.mp4', 'settings/transaction.json', '11_edit/cue_sheet.json',
                     '10_takes/C01/approved/T001/seed.txt', '10_takes/C01/review/T001/h3.prompt.txt'):
            with self.subTest(name=name):
                path = root / name
                before = path.read_bytes() if path.is_file() else None
                base = client.call_tool('vibe2_read', {'production': 'sample', 'path': name})[1].get('hash')
                failed, result, _ = client.call_tool('vibe2_write', dict(
                    self.identity, path=name, content='{}', base_hash=base, reason='draft'))
                self.assertTrue(failed, result)
                self.assertEqual(before, path.read_bytes() if path.is_file() else None)

    def test_pointer_and_trace_cannot_bypass_owner_tools(self):
        client = self.start_client(elicitation=False)
        root = self.production(client)
        doc = client.call_tool('vibe2_read', dict(production='sample', path='project.json'))[1]
        failed, result, _ = client.call_tool('vibe2_write', dict(self.identity, path='project.json',
            pointer='/pinned/genre/id', value='comedy', base_hash=doc['hash'], reason='change pin'))
        self.assertTrue(failed, result)
        src = '01_direction/test.src.md'
        (root / src).write_text('{"default":"direct_h3","clips":{}}')
        for out in ('07_clips/route.json', 'feedback/signals.jsonl', 'settings/transaction.json',
                    'log/approvals.jsonl', 'state.json', 'project.json', '02_screenplay/screenplay.md'):
            with self.subTest(out=out):
                failed, data, _ = client.call_tool('vibe2_trace', dict(
                    self.identity, action='build', src=src, out=out, target='image'))
                self.assertTrue(failed, data)
        self.assertFalse((root / '07_clips/route.json').exists())

    def test_nested_production_and_external_take_paths_refused(self):
        client = self.start_client()
        root = self.production(client)
        for name in ('log/nested', '01_direction/rev/001'):
            failed, result, _ = client.call_tool('vibe2_new_production', {
                'slug': 'inside', 'path': str(root / name)})
            self.assertTrue(failed, result)
            self.assertFalse((root / name).exists())
        for args in [dict(action='file', clip='C01', video=str(Path('..') / 'other.mp4')),
                     dict(action='edit_assemble', overrides={'C01': str(self.recent)}),
                     dict(action='edit_assemble', out='10_takes/C01/approved/T001/take.mp4'),
                     dict(action='audio_post_mix', out='08_blender/animatic.mp4')]:
            failed, data, _ = client.call_tool('vibe2_takes', dict(production='sample', **args))
            self.assertTrue(failed, data)
            self.assertRegex(data['error'], 'path|preview')

    def test_approval_is_bound_to_the_reviewed_bytes(self):
        client = self.start_client()
        root = self.production(client)
        def edit_while_waiting(params):
            (root / '00_brief/brief.md').write_text('different draft')
            return {'action': 'accept', 'content': {'owner_words': 'yes to original'}}
        failed, data, _ = client.call_tool('vibe2_approve', dict(self.identity, action='approve',
            step='01', files=['00_brief/brief.md']), on_elicitation=edit_while_waiting)
        self.assertTrue(failed, data)
        self.assertFalse((root / '00_brief/rev/001').exists())
        self.assertEqual(client.call_tool('vibe2_status', self.identity)[1]['next_step'], '01')

    def test_no_gate_downgrade_or_pre_initialize_mutation(self):
        client = StdioMCPClient(self.prods, self.lib_copy, self.recent)
        self.addCleanup(client.close)
        reply, _ = client.request('tools/call', {'name': 'vibe2_new_production', 'arguments': {'slug': 'early'}})
        self.assertIn('error', reply)
        self.assertFalse((self.prods / 'early').exists())
        client = self.start_client()
        self.production(client)
        reply, _ = client.request('initialize', {'capabilities': {}})
        self.assertIn('error', reply)
        failed, _, prompts = client.call_tool('vibe2_route_set', dict(
            self.identity, mode='direct_h3', owner_note='fallback'))
        self.assertTrue(failed)
        self.assertEqual(len(prompts), 1)

    def test_cancel_and_invalid_elicitation_never_authorize(self):
        client = self.start_client()
        root = self.production(client)
        for request_id in (90, 91):
            client.send({'jsonrpc': '2.0', 'id': request_id, 'method': 'tools/call', 'params': {
                'name': 'vibe2_route_set', 'arguments': dict(self.identity, mode='direct_h3')}})
            prompt = client.recv()
            response = {'id': prompt['id'], 'result': {'action': 'accept', 'content': {'owner_words': 'yes'}}}
            if request_id == 91:
                client.notify('notifications/cancelled', {'requestId': request_id})
                response['jsonrpc'] = '2.0'
            client.send(response)
            reply = client.recv()
            self.assertTrue(reply['result']['isError'])
            self.assertFalse((root / '07_clips/route.json').exists())
        self.assertEqual(client.request('ping')[0]['result'], {})

    def test_feedback_add_cannot_bypass_teach(self):
        for supported in (False, True):
            client = self.start_client(elicitation=supported)
            root = self.prods / 'sample'
            if not root.exists():
                self.production(client)
            payload = dict(self.identity, item={'step': '01', 'id': '01', 'type': 'step'},
                           what=['story'], note='pacing', teach={'on': True, 'target': 'genre:normal'})
            for extra in ({}, {'host': 'studio', 'owner_note': 'yes'}, {'owner_note': '   '}):
                failed, _, _ = client.call_tool('vibe2_feedback_add', payload | extra)
                self.assertTrue(failed)
            self.assertEqual((root / 'feedback/signals.jsonl').read_bytes(), b'')

    def test_other_tools_cannot_use_fallback_during_elicitation(self):
        client = self.start_client()
        self.production(client)
        for tool, args in [
                ('settings', dict(action='pin', kind='genre', spec='normal')),
                ('settings', dict(action='fork', kind='genre', from_spec='normal', name='fork')),
                ('settings', dict(action='apply', kind='genre', to='comedy', choice='from-now')),
                ('settings', dict(action='recover')),
                ('settings', dict(action='stale_dismiss', step='01')),
                ('learn', dict(action='decide', proposal='PRP-001', decision='approve'))]:
            with self.subTest(args=args):
                failed, data, requests = client.call_tool('vibe2_' + tool,
                    dict(self.identity, owner_note='fallback', **args),
                    on_elicitation=lambda _: {'action': 'accept', 'content': {'owner_words': ' '}})
                self.assertEqual(len(requests), 1, data)
                self.assertTrue(failed, data)
                self.assertIn('owner_words', data['error'])
        for action in ('generate', 'blender', 'delete'):
            failed, data, _ = client.call_tool('vibe2_takes', dict(production='sample', action=action))
            self.assertTrue(failed, data)

    def test_invalid_ids_and_non_json_numbers_never_execute(self):
        client = self.start_client()
        for invalid in ('null', 'true', '[]', 'NaN', '1.5'):
            with self.subTest(invalid=invalid):
                client.send_raw('{"jsonrpc":"2.0","id":' + invalid + ',"method":"tools/call",'
                                '"params":{"name":"vibe2_new_production","arguments":{"slug":"bad"}}}')
                self.assertIn('error', client.recv())
                self.assertFalse((self.prods / 'bad').exists())
        self.assertEqual(client.request('ping')[0]['result'], {})

    def test_owner_words_with_unicode_line_separator_survive_rebuild(self):
        client = self.start_client()
        self.production(client)
        failed, result, _ = client.call_tool('vibe2_approve', dict(self.identity, action='approve',
            step='01', files=['00_brief/brief.md']), on_elicitation=lambda _: {
                'action': 'accept', 'content': {'owner_words': 'yes\u2028approved'}})
        self.assertFalse(failed, result)
        failed, result, _ = client.call_tool('vibe2_status', self.identity)
        self.assertFalse(failed, result)
        self.assertEqual(result['next_step'], '02')


if __name__ == '__main__':
    unittest.main()

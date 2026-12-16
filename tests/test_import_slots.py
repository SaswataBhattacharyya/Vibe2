"""Acceptance tests for start='import', Slots & Timeline backend, and edits (§7)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request

import test_step_one as step_one

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import _schema  # noqa: E402
import _slots_import as slots_import  # noqa: E402
import build_studio  # noqa: E402
import cue_sheet
import edit  # noqa: E402
import new_production  # noqa: E402
import studio  # noqa: E402
import timing  # noqa: E402


def make_fixture_mp4(path: Path, frames=24, fps=24, color='0x224466'):
    dur = frames / fps
    res = subprocess.run(
        [
            'ffmpeg', '-nostdin', '-v', 'error', '-y',
            '-f', 'lavfi', '-i', f'color=c={color}:s=160x90:r={fps}:d={dur:.4f}',
            '-f', 'lavfi', '-i', f'anullsrc=r=48000:cl=stereo:d={dur:.4f}',
            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', str(fps),
            '-c:a', 'aac', '-shortest', str(path),
        ],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f'ffmpeg fixture failed: {res.stderr}')


def make_fixture_png(path: Path):
    # Minimal valid 1x1 PNG
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
        b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0'
        b'\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82'
    )


class ImportSlotsTest(unittest.TestCase):
    def setUp(self):
        if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
            self.skipTest('ffmpeg and ffprobe are needed')
        tools = {'path': shutil.which('ffmpeg'), 'ffprobe': shutil.which('ffprobe')}
        patcher = patch.object(timing, 'load_config', return_value=tools)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.lib_copy = self.base / 'library'
        shutil.copytree(ROOT / 'library', self.lib_copy)
        self.recent = self.base / 'recent.json'
        self.fixtures = self.base / 'fixtures'
        self.fixtures.mkdir()

        self.clip_24 = self.fixtures / 'clip_24f.mp4'
        self.clip_36 = self.fixtures / 'edit_36f.mp4'
        self.clip_alt = self.fixtures / 'clip_alt_24f.mp4'
        self.img_png = self.fixtures / 'frame.png'
        make_fixture_mp4(self.clip_24, frames=24, color='0x225588')
        make_fixture_mp4(self.clip_36, frames=36, color='0x8833aa')
        make_fixture_mp4(self.clip_alt, frames=24, color='0x22aa55')
        make_fixture_png(self.img_png)

        self.prod = self.base / 'import-film'
        created = new_production.create('import-film', path=self.prod, name='Import Film', start='import')
        self.assertEqual(created['start'], 'import')

        self.server = studio.serve(
            self.prod, 0, recent_path=self.recent, library=self.lib_copy, poll_interval=0.05,
        )
        self.port = self.server.server_address[1]
        self.server.RequestHandlerClass = studio.handler_for(
            self.prod, self.port, recent_path=self.recent, library=self.lib_copy,
            poll_interval=0.05, stop_event=self.server._vibe2_stop,
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base_url = f'http://127.0.0.1:{self.port}'
        self.prod_token = build_studio.production_identity(self.prod)['token']

    def call(self, path, body=None, headers=None):
        hdrs = {'X-Vibe2-Production': self.prod_token}
        if headers:
            hdrs.update(headers)
        data = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data = json.dumps(body).encode('utf-8')
                hdrs.setdefault('Content-Type', 'application/json')
            else:
                data = body
        req = urllib.request.Request(self.base_url + path, data=data, headers=hdrs,
                                     method='POST' if body is not None else 'GET')
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as err:
            raw = err.read()
            try:
                return err.code, json.loads(raw)
            except ValueError:
                return err.code, raw

    def test_import_slots_full_workflow_and_locked_cut_with_edit(self):
        code, opened = self.call('/api/projects/new', {
            'parent_dir': str(self.base), 'slug': 'studio-import', 'start': 'import'})
        self.assertEqual(code, 200, opened)
        self.prod = Path(opened['current'])
        self.prod_token = opened['production']['token']
        # Steps 01-06 are skipped with reason "imported"
        st, state_body = self.call('/api/state')
        self.assertEqual(st, 200, state_body)
        for num in ('01', '02', '03', '04', '05', '06'):
            self.assertEqual(state_body['state']['steps'][num]['status'], 'skipped')
            self.assertEqual(state_body['state']['steps'][num].get('reason'), 'imported')
        self.assertEqual(state_body['slots']['mode'], 'import')

        # Insert 7 slots (C01..C07)
        st, ins7 = self.call('/api/slots/insert', {'after': None, 'count': 7})
        self.assertEqual(st, 200, ins7)
        self.assertEqual(ins7['slots'], ['C01', 'C02', 'C03', 'C04', 'C05', 'C06', 'C07'])

        # Fill C01..C05 by path and C06..C07 by raw upload
        orig_bytes = self.clip_24.read_bytes()
        for cid in ('C01', 'C02', 'C03', 'C04', 'C05'):
            st, res = self.call('/api/slots/fill', {'slot': cid, 'path': str(self.clip_24)})
            self.assertEqual(st, 200, res)
        # Original file is untouched
        self.assertEqual(self.clip_24.read_bytes(), orig_bytes)

        for cid in ('C06', 'C07'):
            q = urllib.parse.urlencode({'slot': cid})
            st, res = self.call(
                f'/api/slots/upload?{q}',
                body=orig_bytes,
                headers={'Content-Type': 'video/mp4', 'X-Filename': urllib.parse.quote(f'{cid}.mp4')},
            )
            self.assertEqual(st, 200, res)

        # Insert one slot between C01 and C02 -> gets ID C08 (IDs never renumber)
        st, ins_mid = self.call('/api/slots/insert', {'after': 'C01', 'count': 1})
        self.assertEqual(st, 200, ins_mid)
        self.assertEqual(ins_mid['slots'], ['C08'])
        self.assertEqual(ins_mid['order'], ['C01', 'C08', 'C02', 'C03', 'C04', 'C05', 'C06', 'C07'])

        # Insert and remove an empty slot C09
        st, ins_tmp = self.call('/api/slots/insert', {'after': 'C07', 'count': 1})
        self.assertEqual(st, 200, ins_tmp)
        self.assertEqual(ins_tmp['slots'], ['C09'])
        st, rm_ok = self.call('/api/slots/remove', {'slot': 'C09'})
        self.assertEqual(st, 200, rm_ok)

        # Add an image slot to C08 and fill it
        st, img_slot = self.call('/api/slots/image', {'slot': 'C08', 'role': 'first_frame'})
        self.assertEqual(st, 200, img_slot)
        self.assertEqual(img_slot['image']['id'], 'C08-I1')
        st, img_fill = self.call('/api/slots/fill', {
            'slot': 'C08', 'image': 'C08-I1', 'path': str(self.img_png),
        })
        self.assertEqual(st, 200, img_fill)
        self.assertTrue((self.prod / '09_first_frames/C08/C08-I1.png').is_file())

        # Ask for a clip prompt on C08 -> open question appears, NO prompt file written
        st, pr_res = self.call('/api/slots/prompt', {'slot': 'C08', 'kind': 'clip'})
        self.assertEqual(st, 200, pr_res)
        self.assertFalse((self.prod / '10_takes/C08/h3.prompt.txt').exists())
        st, st_after_ask = self.call('/api/state')
        self.assertEqual(st, 200)
        self.assertIn('C08', st_after_ask['state']['open_question'] or '')

        # Fill C08 with a clip so all 8 slots can be approved
        st, res_c8 = self.call('/api/slots/fill', {'slot': 'C08', 'path': str(self.clip_24)})
        self.assertEqual(st, 200, res_c8)

        # Approve step 07 (slot list)
        st, ap07 = self.call('/api/approve', {
            'step': '07', 'files': ['07_clips/slots.json'], 'owner_note': 'Slot order approved',
        })
        self.assertEqual(st, 200, ap07)

        # Approve each slot (step 10)
        for cid in ('C01', 'C08', 'C02', 'C03', 'C04', 'C05', 'C06', 'C07'):
            st, ap10 = self.call('/api/slots/approve', {'slot': cid, 'owner_note': f'{cid} looks good'})
            self.assertEqual(st, 200, ap10)

        # Add an edit covering C02+C03 (36 frames instead of 24+24=48) and approve it
        st, ed_add = self.call('/api/edits/add', {
            'path': str(self.clip_36), 'covers': ['C02', 'C03'], 'label': 'C02+C03 stitched',
        })
        self.assertEqual(st, 200, ed_add)
        self.assertEqual(ed_add['edit']['id'], 'E01')

        st, ed_ap = self.call('/api/slots/approve', {'edit': 'E01', 'owner_note': 'Use stitched edit'})
        self.assertEqual(st, 200, ed_ap)

        # Assemble the locked cut: E01 replaces C02+C03 -> 6 * 24 + 36 = 180 frames!
        cut = edit.assemble(self.prod)
        self.assertEqual(cut['clips'], ['C01', 'C08', 'E01', 'C04', 'C05', 'C06', 'C07'])
        self.assertEqual(cut['expected_frames'], 6 * 24 + 36)
        self.assertEqual(cut['frames'], 6 * 24 + 36)
        self.assertTrue((self.prod / '11_edit/locked_cut.mp4').is_file())

        state = self.call('/api/state')[1]['state']
        self.assertEqual(state['steps']['11']['items']['E01']['status'], 'approved')
        self.assertEqual(state['next_step'], '11')
        sheet = cue_sheet.export(self.prod)
        self.assertEqual([c['master_start'] for c in sheet['clips']], [0, 24, 48, 84, 108, 132, 156])
        self.assertEqual(sheet['clips'][-1]['master_end'], 179)
        # Decode one RGB pixel per frame. Only the violet edit has red above 100.
        pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(self.prod / cut['out']),
                                          '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
        self.assertEqual([i for i, red in enumerate(pixels[::3]) if red > 100], list(range(48, 84)))
        self.post('approve', step='11', files=[cut['out'], '11_edit/cue_sheet.json'], owner_note='test cut')
        self.post('route', clip='C02', mode='direct_h3', note='test change')
        self.assertEqual(self.call('/api/state')[1]['slots']['edits'][0]['status'], 'stale')
        with self.assertRaises(_schema.Refusal):
            edit.assemble(self.prod)
        self.post('route', clip='C02', mode='imported', note='restore')
        # Replace + approve a new take on C02 -> E01 becomes stale -> official cut refuses!
        st, r_fill = self.call('/api/slots/fill', {'slot': 'C02', 'path': str(self.clip_alt)})
        self.assertEqual(st, 200, r_fill)
        replacement = self.call('/api/state')[1]['slots']['slots'][2]
        self.assertEqual((replacement['clip']['take'], replacement['status']), ('T002', 'filled'))
        st, r_ap = self.call('/api/slots/approve', {'slot': 'C02', 'owner_note': 'New take for C02'})
        self.assertEqual(st, 200, r_ap)

        st, st_stale = self.call('/api/state')
        self.assertEqual(st, 200)
        e01_row = next(e for e in st_stale['slots']['edits'] if e['id'] == 'E01')
        self.assertEqual(e01_row['status'], 'stale')
        with self.assertRaises(_schema.Refusal) as ctx:
            edit.assemble(self.prod)
        self.assertIn('stale', str(ctx.exception))

    def post(self, endpoint, expected=200, **body):
        code, result = self.call('/api/' + endpoint, body)
        self.assertEqual(code, expected, result)
        return result

    def test_approval_and_media_boundaries(self):
        self.post('slots/insert', count=2)
        import hashlib
        name = '07_clips/slots.json'
        base = hashlib.sha256((self.prod / name).read_bytes()).hexdigest()
        self.post('json', 400, path=name, pointer='/order', value=[], base_hash=base)
        self.post('file', 400, path=name, content='{}', base_hash=base)
        bad = self.fixtures / 'bad.mp4'
        bad.write_text('invalid')
        link = self.base / 'linked'
        link.symlink_to(self.fixtures)
        for folder in ['log', '07_clips/rev/001']:
            path = self.prod / folder / 'sample.mp4'
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy(self.clip_24, path)
            self.post('slots/fill', 400, slot='C01', path=str(path))
        for path in [bad, link / self.clip_24.name]:
            self.post('slots/fill', 400, slot='C01', path=str(path))
        self.assertFalse((self.prod / '10_takes/C01/review').exists())
        transaction = self.prod / 'settings/transaction.json'
        transaction.write_text('{}')
        self.post('slots/fill', 400, slot='C01', path=str(self.clip_24))
        transaction.unlink()
        self.post('slots/fill', slot='C01', path=str(self.clip_24))
        self.post('slots/approve', 400, slot='C01')
        self.post('route', clip='C01', mode='direct_h3')
        self.post('slots/approve', 400, slot='C01', owner_note='test')
        self.assertTrue((self.prod / '10_takes/C01/review/T001/take.mp4').exists())
        self.post('slots/prompt', 400, slot='C99', kind='clip')
        path = self.prod / '10_takes/C02/h3.prompt.txt'
        path.parent.mkdir(parents=True)
        path.write_text('working prompt')
        self.post('slots/remove', 400, slot='C02')

    def test_coverage_and_frozen_metadata(self):
        self.post('slots/insert', count=2)
        self.post('approve', step='07', files=['07_clips/slots.json'], owner_note='order')
        make_fixture_mp4(self.clip_36, frames=45, fps=30)
        self.post('edits/add', path=str(self.clip_36), covers=['C01', 'C02'])
        self.post('slots/approve', 400, edit='E01')
        self.post('slots/approve', edit='E01', owner_note='edit alone')
        self.assertEqual(self.call('/api/state')[1]['state']['next_step'], '11')
        path = self.prod / '11_edit/edits/E01/edit.json'
        path.write_text('{}')
        self.assertEqual(edit.assemble(self.prod)['frames'], 36)
        self.post('slots/insert', after='C01')
        state = self.call('/api/state')[1]
        self.assertEqual(state['state']['steps']['07']['status'], 'open')
        self.assertEqual(state['slots']['edits'][0]['status'], 'stale')
        self.post('approve', step='07', files=['07_clips/slots.json'], owner_note='new order')
        with self.assertRaisesRegex(_schema.Refusal, 'stale'):
            edit.assemble(self.prod)

    def test_refusals_remove_filled_symlink_nonmedia_empty_approve(self):
        st, ins = self.call('/api/slots/insert', {'after': None, 'count': 2})
        self.assertEqual(st, 200, ins)

        # Approve slot with no take -> refused
        st, err = self.call('/api/slots/approve', {'slot': 'C01', 'owner_note': 'nope'})
        self.assertEqual(st, 400, err)

        # Fill from a symlink -> refused
        link = self.fixtures / 'link.mp4'
        link.symlink_to(self.clip_24)
        st, err = self.call('/api/slots/fill', {'slot': 'C01', 'path': str(link)})
        self.assertEqual(st, 400, err)
        self.assertIn('symlink', err['error'])

        # Fill from a non-media file -> refused
        txt = self.fixtures / 'notes.txt'
        txt.write_text('not a video\n', encoding='utf-8')
        st, err = self.call('/api/slots/fill', {'slot': 'C01', 'path': str(txt)})
        self.assertEqual(st, 400, err)

        # Fill C01 then try to remove it -> refused
        st, ok = self.call('/api/slots/fill', {'slot': 'C01', 'path': str(self.clip_24)})
        self.assertEqual(st, 200, ok)
        st, err = self.call('/api/slots/remove', {'slot': 'C01'})
        self.assertEqual(st, 400, err)

    def test_pipeline_production_collects_slots_without_changing_pipeline(self):
        pt = step_one.ProductionTest()
        pt.setUp()
        self.addCleanup(pt.tearDown)
        pt.replay()
        data = build_studio.collect(pt.root, library=self.lib_copy)
        self.assertIn('slots', data)
        self.assertEqual(data['slots']['mode'], 'pipeline')
        slot_ids = [s['id'] for s in data['slots']['slots']]
        self.assertIn('C02', slot_ids)


if __name__ == '__main__':
    unittest.main()

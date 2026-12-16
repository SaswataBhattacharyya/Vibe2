"""Studio's Home, Sequence, Bin and sound workflow over loopback HTTP."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import unittest

import test_import_slots as fixtures

import _production
import audio_post
import cue_sheet
import edit


class RoundNextTest(unittest.TestCase):
    setUp = fixtures.ImportSlotsTest.setUp
    call = fixtures.ImportSlotsTest.call
    post = fixtures.ImportSlotsTest.post

    def fill(self, slot, path=None):
        return self.post('slots/fill', slot=slot, path=str(path or self.clip_24))

    def approve_take(self, slot, take='T001'):
        return self.post('slots/approve', slot=slot, take=take, owner_note='Fixture approval')

    def approve_sequence(self):
        self.post('approve', step='07', files=['07_clips/slots.json'], owner_note='Fixture approval')

    def snapshot(self):
        return self.call('/api/state')[1]

    def history(self, step):
        return [row for row in self.call('/api/bin')[1]['items']
                if row['step'] == step and row['kind'] == 'preserve']

    def take(self, action, take, expected=200):
        return self.post('undo', expected, action=action, item=take, reason='Fixture decision')

    def test_archive_and_restore_refuse_changed_contents(self):
        opened = self.post('projects/new', parent_dir=str(self.base), name='Lion_Mouse', start='import')
        original = self.base / 'lion-mouse'
        self.assertEqual(opened['current'], str(original))
        self.post('projects/new', 400, parent_dir=str(self.base), name='Lion Mouse')
        archived = self.base / 'archive/lion-mouse'
        self.assertEqual(self.post('projects/archive', path=str(original))['path'], str(archived))
        self.assertFalse(original.exists())
        self.assertIn(str(archived), [row['path'] for row in self.call('/api/home')[1]['archived']])
        project = archived / 'project.json'
        saved = project.read_bytes()
        project.write_bytes(saved + b' ')
        refusal = self.post('projects/restore', 400, path=str(archived))
        self.assertIn('changed on disk', refusal['error'])
        project.write_bytes(saved)
        self.post('projects/restore', path=str(archived))
        self.assertEqual([row['kind'] for row in _production.records(original, 'approvals')][-2:],
                         ['archive', 'restore'])
        self.assertFalse(archived.exists())
        brief = self.post('projects/new', parent_dir=str(self.base), name='New Story', start='brief')
        self.assertEqual(brief['current'], str(self.base / 'new-story'))
        self.assertEqual(brief['state']['state']['next_step'], '01')
        reopened = self.post('projects/open', path=str(original))
        self.assertEqual(reopened['current'], str(original))

    def test_take_reject_fallback_locked_cut_and_restore_used_by_edit(self):
        self.post('slots/insert', count=2)
        self.fill('C01')
        self.fill('C02')
        self.approve_sequence()
        for clip in ('C01', 'C02'):
            self.approve_take(clip)
        self.fill('C01', self.clip_alt)
        self.approve_take('C01', 'T002')
        self.post('edits/add', path=str(self.clip_36), covers=['C01', 'C02'])
        self.post('slots/approve', edit='E01', owner_note='Fixture approval')
        cut = edit.assemble(self.prod)
        cue_sheet.export(self.prod)
        self.post('approve', step='11', files=[cut['out'], '11_edit/cue_sheet.json'], owner_note='Locked')
        self.take('reject', 'C01/T002')
        stale = self.snapshot()
        self.assertEqual(stale['slots']['edits'][0]['status'], 'stale')
        self.assertEqual(stale['slots']['slots'][0]['playback']['take'], 'T001')
        self.assertEqual(edit.assemble(self.prod)['clips'], ['C01', 'C02'])
        self.take('restore', 'C01/T002')
        self.assertEqual(self.snapshot()['slots']['edits'][0]['status'], 'stale')
        self.approve_take('C01', 'T002')
        self.assertEqual(self.snapshot()['slots']['edits'][0]['status'], 'approved')
        self.assertEqual(edit.assemble(self.prod)['clips'], ['E01'])
        self.post('undo', action='retire', item='E01', reason='Retired for review')
        self.assertEqual(self.snapshot()['slots']['edits'], [])
        self.take('restore', 'E01')
        self.assertEqual(self.snapshot()['slots']['edits'][0]['status'], 'filled')
        self.take('reject', 'C02/T001')
        snapshot = self.snapshot()
        self.assertEqual(snapshot['slots']['slots'][1]['status'], 'empty')
        self.assertEqual(snapshot['state']['steps']['11']['status'], 'open')

    def test_two_tabs_and_missing_discarded_media(self):
        self.post('slots/insert', count=1)
        self.fill('C01')

        def race(action):
            def request(_):
                return self.call('/api/undo', dict(action=action, item='C01/T001', reason='Two tabs'))[0]
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(request, range(2))), [200, 400])

        race('reject')
        race('restore')
        race('reject')
        discarded = self.prod / '10_takes/C01/discarded/T001/take.mp4'
        discarded.unlink()
        response = self.take('restore', 'C01/T001', 400)
        self.assertIn('take.mp4', response['error'])
        self.assertEqual(sum(row['kind'] == 'restore' for row in _production.records(self.prod, 'approvals')), 1)

    def test_three_image_replacements_and_sequence_restore_after_refill(self):
        self.post('slots/insert', count=2)
        self.post('slots/image', slot='C01')
        original = self.img_png.read_bytes()
        for i in range(4):
            self.img_png.write_bytes(original + bytes([i]))
            self.post('slots/fill', slot='C01', image='C01-I1', path=str(self.img_png))
        images = self.history('09')
        self.assertEqual(len(images), 3)
        self.take('restore', min(images, key=lambda entry: entry['key'])['key'])
        self.assertEqual((self.prod / '09_first_frames/C01/C01-I1.png').read_bytes(), original + b'\0')
        self.post('slots/insert', after='C01', count=1)
        save = next(row['key'] for row in self.history('07')
                    if json.loads((self.prod / row['key']).read_bytes())['order'] == ['C01', 'C02'])
        self.fill('C01')
        self.fill('C01', self.clip_alt)
        self.take('restore', save)
        current = self.snapshot()['slots']['slots']
        self.assertEqual([row['id'] for row in current], ['C01', 'C02'])
        self.assertEqual(current[0]['clip']['take'], 'T002')

    def test_production_format_and_unsupported_codec_preview(self):
        self.post('slots/insert', count=1)
        self.post('sequence/format', width=128, height=128, fps=30)
        prores = self.fixtures / 'portrait.mov'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=yellow:s=64x96:r=24:d=1', '-c:v', 'prores_ks', str(prores)], check=True)
        self.fill('C01', prores)
        clip = self.snapshot()['slots']['slots'][0]['clip']
        self.assertTrue(clip['file'].endswith('/browser.mp4'))
        original = self.prod / clip['file'].replace('browser.mp4', 'take.mp4')
        self.assertEqual(original.read_bytes(), prores.read_bytes())
        self.approve_sequence()
        self.approve_take('C01')
        cut = edit.assemble(self.prod)
        self.assertEqual(cut['frames'], 30)
        self.assertEqual(edit.video_size(self.prod / cut['out']), (128, 128))
        pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(self.prod / cut['out']),
                                          '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
        self.assertLess(max(pixels[:3]), 10)
        center = (64 * 128 + 64) * 3
        self.assertGreater(pixels[center], 200)

    def test_timeline_sound_mix_move_trim_volume_and_restore(self):
        self.post('slots/insert', count=1)
        self.fill('C01')
        self.approve_sequence()
        self.approve_take('C01')
        cut = edit.assemble(self.prod)
        cue_sheet.export(self.prod)
        self.post('approve', step='11', files=[cut['out'], '11_edit/cue_sheet.json'], owner_note='Fixture cut')
        wav = self.fixtures / 'tone.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'sine=f=440:r=44100:d=2', str(wav)], check=True)

        def add(kind, at):
            status, row = self.call(f'/api/sound/upload?track={kind}&at={at}', wav.read_bytes(),
                                    {'Content-Type': 'audio/wav', 'X-Filename': 'tone.wav'})
            self.assertEqual(status, 200, row)
            return row

        late = add('sfx', 10)
        music = add('music', 0)
        add('dialogue', 0.1)

        def base():
            return self.call('/api/sound')[1]['hash']

        old = base()
        self.post('sound/update', action='place', id=music['id'], start=0.25, trim_in=0.2, trim_out=1,
                  gain_db=-3, base_hash=old)
        self.post('sound/update', 409, action='place', id=music['id'], start=0, base_hash=old)
        mixed = audio_post.mix(self.prod)
        self.assertEqual((mixed['frames'], mixed['tracks'], mixed['ducked_lines']), (24, 2, 2))
        files = [mixed['final'], mixed['mix'], audio_post.SETTINGS]
        self.post('approve', step='12', files=files, owner_note='Fixture mix')
        self.post('sound/update', action='mute', clip='C01', muted=True, base_hash=base())
        self.assertEqual(self.snapshot()['state']['steps']['12']['status'], 'stale')
        self.post('approve', 400, step='12', files=files, owner_note='Old mix')
        self.assertEqual(audio_post.mix(self.prod)['ducked_lines'], 1)
        self.post('sound/update', action='remove', id=late['id'], reason='Too late', base_hash=base())
        self.assertTrue((self.prod / late['file']).is_file())
        self.take('restore', self.history('12')[0]['key'])
        self.assertIn(late, self.call('/api/sound')[1]['tracks'])

    def test_stale_edit_reports_changed_clip_and_restore_items(self):
        self.post('slots/insert', count=2)
        self.fill('C01')
        self.fill('C02')
        self.approve_sequence()
        self.approve_take('C01')
        self.approve_take('C02')
        self.post('edits/add', path=str(self.clip_36), covers=['C01', 'C02'])
        self.post('slots/approve', edit='E01', owner_note='Approve edit')
        self.take('reject', 'C02/T001')

        ed = self.snapshot()['slots']['edits'][0]
        self.assertEqual(ed['status'], 'stale')
        self.assertIn('C02', ed['reason'])
        self.assertIn('T001', ed['reason'])
        self.assertEqual(ed['restore_items'], ['C02/T001'])

        self.take('restore', 'C02/T001')
        self.approve_take('C02', 'T001')
        ed_after = self.snapshot()['slots']['edits'][0]
        self.assertEqual(ed_after['status'], 'approved')
        self.assertEqual(ed_after['reason'], '')
        self.assertEqual(ed_after['restore_items'], [])

    def test_studio_template_stale_bin_links_amber_edit_and_modal_guard(self):
        tpl = (fixtures.ROOT / 'scripts' / 'studio_template.html').read_text(encoding='utf-8')
        self.assertIn("closest('button, a[data-stale-destination]')", tpl)
        self.assertIn("b.edit.status === 'stale' ? 'var(--amber)' : 'var(--violet)'", tpl)
        self.assertIn('const seenStale = new Set();', tpl)
        self.assertIn("const inModal = !!target.closest('#modal');", tpl)
        self.assertIn("'Restore ' + it", tpl)

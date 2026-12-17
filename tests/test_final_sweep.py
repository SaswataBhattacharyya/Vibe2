"""Break tests on disposable productions, through Studio's loopback API."""
from concurrent.futures import ThreadPoolExecutor
import errno
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_round_next as baseline
import test_copy_prompts as packs
import _changes
import _production
import audio_post
import cue_sheet
import edit




class Sweep(unittest.TestCase):
    R = baseline.RoundNextTest
    setUp, call, post = R.setUp, R.call, R.post
    fill, snapshot, history, take = R.fill, R.snapshot, R.history, R.take
    approve_sequence, approve_take = R.approve_sequence, R.approve_take
    upload, download = packs.PromptEndpoints.upload, packs.PromptEndpoints.download

    def slot(self):
        return self.snapshot()['slots']['slots'][0]

    def test_two_tabs(self):
        def race(api, payload):
            with ThreadPoolExecutor(2) as pool:
                codes = list(pool.map(lambda _: self.call('/api/' + api, payload)[0], range(2)))
            self.assertEqual(sorted(codes), [200, 409])

        self.post('slots/insert', count=1)
        race('slots/fill', dict(slot='C01', path=str(self.clip_24), base_hash=self.slot()['version']))
        self.approve_sequence()
        race('slots/approve', dict(slot='C01', take='T001', owner_note='fixture', base_hash=self.slot()['version']))
        name = '10_takes/C01/h3.prompt.txt'
        packs.put(self.prod, name, 'original')
        race('file', dict(path=name, content='edited', base_hash=_changes.current_hash(self.prod, name)))

    def test_retention_bin_and_refill_after_rejection(self):
        self.post('slots/insert', count=2)
        self.fill('C01')
        self.fill('C01', self.clip_alt)
        self.fill('C02')
        self.approve_sequence()
        self.approve_take('C01', 'T002')
        self.approve_take('C02')
        self.post('edits/add', covers=['C01','C02'], path=str(self.clip_36))
        self.take('retire', 'E01')
        self.take('reject', 'C01/T002')
        self.assertEqual(self.slot()['status'], 'empty')
        self.fill('C01', self.clip_36)
        self.assertEqual(self.slot()['clip']['take'], 'T003')
        wav = self.sound(44100, 1)
        row = self.add_music(wav, 0)
        self.post('sound/update', action='remove', id=row['id'], reason='test',
                  base_hash=self.call('/api/sound')[1]['hash'])
        self.post('slots/image', slot='C01')
        originals = [p.read_bytes() for p in (self.clip_24, self.clip_alt, self.clip_36, wav)]
        for n in range(3):
            self.img_png.write_bytes(self.img_png.read_bytes() + bytes([n]))
            originals.append(self.img_png.read_bytes())
            self.post('slots/fill', slot='C01', image='C01-I1', path=str(self.img_png))
        items = self.call('/api/bin')[1]['items']
        self.assertTrue({'C01/T001','C01/T002','E01'} <= {x['item'] for x in items})
        self.assertEqual(len(self.history('12')), 1)
        self.assertEqual(len(self.history('09')), 2)
        kept = {hashlib.sha256(p.read_bytes()).digest() for p in self.prod.rglob('*') if p.is_file()}
        for data in originals:
            self.assertIn(hashlib.sha256(data).digest(), kept)
        key = next(x['key'] for x in items if x['item']=='C01/T001')
        self.take('restore', key)
        self.assertEqual(self.slot()['status'], 'filled')
        self.assertIn('C01/T003', {r['key'] for r in self.history('10')})
        self.assertEqual(self.slot()['clip']['take'], 'T001')
        self.assertEqual(_production.records(self.prod,'approvals')[-1]['kind'],'restore')
        replaced = self.prod/'10_takes/C01/review/T003/take.mp4'
        replaced.write_bytes(b'changed')
        self.take('restore', 'C01/T003', 400)
        self.assertEqual(self.slot()['clip']['take'], 'T001')

    def sound(self, rate, duration):
        wav = self.fixtures / f'{rate}.wav'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'sine=r={rate}:d={duration}',str(wav)],check=True)
        return wav

    def add_music(self, file, at):
        code, result = self.call(f'/api/sound/upload?track=music&at={at}', file.read_bytes(),
                                 {'X-Filename': file.name})
        self.assertEqual(code, 200, result)
        return result

    def test_batch_and_failed_uploads(self):
        self.post('slots/insert', count=10)
        for src in (str(self.fixtures), 'https://example.invalid/movie.mp4', str(self.fixtures/'gone.mp4')):
            self.post('slots/fill', 400, slot='C01', path=src)
        url = '/api/slots/upload?slot=C01'
        headers = {'X-Filename':'large.mp4','X-Vibe2-Production':self.prod_token}
        for size in (2**32, 2**32+1):
            with self.subTest(size=size):
                con = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
                self.addCleanup(con.close)
                con.request('POST', url, b'partial', {**headers,'Content-Length':str(size)})
                con.sock.shutdown(socket.SHUT_WR)
                self.assertEqual(con.getresponse().status, 400)
        for target in ('tempfile.mkstemp','shutil.copyfile'):
            with patch(target, side_effect=OSError(errno.ENOSPC, 'full')):
                self.assertEqual(self.call(url, self.clip_24.read_bytes(), headers)[0], 500)
        self.assertFalse(list(self.prod.rglob('take.mp4')))
        self.assertFalse(list(self.prod.glob('.upload-*')))
        for n in range(1,11):
            data = self.clip_24.read_bytes() + (2**20).to_bytes(4,'big') + b'free' + bytes([n])*(2**20-8)
            status, row = self.call(f'/api/slots/upload?slot=C{n:02}', data, headers)
            self.assertEqual(status, 200, row)
            self.assertEqual((self.prod/row['folder']/'take.mp4').read_bytes(),data)

    def test_restoring_superseded_approved_take_needs_fresh_review(self):
        self.post('slots/insert', count=1)
        self.fill('C01')
        self.approve_sequence()
        self.approve_take('C01')
        self.fill('C01', self.clip_alt)
        self.approve_take('C01', 'T002')
        old = _production.records(self.prod, 'approvals')
        self.take('restore', 'C01/T001')
        events = _production.records(self.prod, 'approvals')[len(old):]
        self.assertEqual([e['kind'] for e in events], ['preserve', 'restore'])
        slot = self.slot()
        self.assertEqual(slot['clip']['take'], 'T003')
        self.assertEqual(slot['playback']['take'], 'T002')
        self.assertEqual((self.prod / slot['clip']['file']).read_bytes(), self.clip_24.read_bytes())
        self.assertIn('C01/T002', {r['key'] for r in self.history('10')})

    def test_moves_and_broken_log(self):
        self.post('slots/insert', count=1)
        self.fill('C01')
        moved = self.prod.rename(self.base/'new path')
        self.assertNotEqual(self.call('/api/state')[0],200)
        self.assertFalse(self.prod.exists())
        for root in (moved,shutil.copytree(moved,self.base/'other computer')):
            opened = self.post('projects/open',path=str(root))
            self.prod_token = opened['production']['token']
            self.assertEqual(self.slot()['clip']['take'],'T001')
        log = root/'log/approvals.jsonl'
        log.write_bytes(b'{bad json}\n')
        self.post('projects/open',400,path=str(root))
        self.assertEqual(log.read_bytes(),b'{bad json}\n')

    def test_two_launchers_empty_home_without_browser(self):
        from urllib.request import urlopen
        import re
        import time
        urls = set()
        for n in range(2):
            output = self.base/f'launcher{n}.log'
            with output.open('w') as out:
                proc = subprocess.Popen(['bash', str(packs.ROOT/'vibe2.sh')], stdout=out,
                                        stdin=subprocess.DEVNULL, stderr=out,
                                        env={**os.environ, 'HOME':str(self.base), 'BROWSER':'/bin/false',
                                             'VIBE2_PRODUCTIONS_ROOT':str(self.base/'productions')})
            self.addCleanup(proc.wait, 5)
            self.addCleanup(proc.terminate)
            for _ in range(100):
                match = re.search(r'Studio: (http://127[.]0[.]0[.]1:\d+/)',output.read_text())
                if match or proc.poll() is not None:
                    break
                time.sleep(.1)
            self.assertTrue(match,output.read_text())
            urls.add(match[1])
            with urlopen(match[1]+'api/home',timeout=5) as response:
                self.assertFalse(json.load(response)['recent'])
        self.assertEqual(len(urls),2)

    def test_large_sparse_clip(self):
        # Real 4 GiB MP4 with an empty free atom. Keep the copy sparse on RAM-backed test roots.
        path = self.fixtures/'large.mp4'
        with path.open('wb') as out:
            out.write(self.clip_24.read_bytes())
            out.write((2**32-out.tell()).to_bytes(4,'big') + b'free')
            out.truncate(2**32)
        copy = shutil.copyfile

        def sparse(src,dst,*args,**kwargs):
            if Path(src) != path:
                return copy(src,dst,*args,**kwargs)
            with path.open('rb') as inp, Path(dst).open('wb') as out:
                out.write(inp.read(65536))
                out.truncate(path.stat().st_size)
            return dst

        self.post('slots/insert', count=1)
        with patch('shutil.copyfile', sparse):
            result = self.fill('C01',path)
        self.assertEqual((self.prod/result['folder']/'take.mp4').stat().st_size,2**32)
        self.assertEqual(self.slot()['clip']['duration_s'],1)

    def test_longer_edit_replacement_and_reorder(self):
        self.post('slots/insert',count=2)
        for cid in ['C01','C02']:
            self.fill(cid)
        self.approve_sequence()
        for cid in ['C01','C02']:
            self.approve_take(cid)
        long = self.fixtures/'long.mp4'
        baseline.fixtures.make_fixture_mp4(long,72)
        self.post('edits/add',path=str(long),covers=['C01','C02'])
        version = self.snapshot()['slots']['edits'][0]['version']
        self.post('slots/approve',edit='E01',owner_note='Fixture',base_hash=version)
        self.post('slots/approve',409,edit='E01',owner_note='Second tab',base_hash=version)
        self.assertEqual(edit.assemble(self.prod)['frames'],72)
        self.fill('C01',self.clip_alt)
        self.approve_take('C01','T002')
        self.assertEqual(self.snapshot()['slots']['edits'][0]['status'],'stale')
        self.assertEqual(edit.assemble(self.prod)['frames'],48)
        self.post('slots/approve',edit='E01',owner_note='Fixture')
        self.post('slots/insert',after='C01',count=1)
        self.assertEqual(self.snapshot()['slots']['edits'][0]['status'],'stale')

    def test_media_sync_overlap_and_missing_sound(self):
        import _schema
        self.post('slots/insert',count=4)
        self.post('sequence/format',width=128,height=128,fps=24)
        for idx, options in enumerate([
                ['-c:v','libx265','-x265-params','pools=1:log-level=error'],
                ['-vf',"select='if(lt(t,1),1,mod(n,2))'",'-fps_mode','vfr','-c:v','libx264'],
                ['-c:v','prores_ks'],
                ['-c:v','libx264','-preset','ultrafast']],1):
            path = self.fixtures/f'media{idx}.mov'
            size = '65x97' if idx==2 else '64x96'
            secs = 120 if idx==4 else 2
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc=s={size}:r=24:d={secs}',
                            *options,str(path)],check=True)
            self.fill(f'C{idx:02}',path)
        self.approve_sequence()
        for n in range(1,5):
            self.approve_take(f'C{n:02}')
        cut = edit.assemble(self.prod)
        self.assertEqual(cut['frames'],126*24)
        cue_sheet.export(self.prod)
        self.post('approve',step='11',files=[cut['out'],'11_edit/cue_sheet.json'],owner_note='Fixture')
        first = self.add_music(self.sound(44100,180),0)
        short = self.sound(48000,3)
        self.add_music(short,125)
        self.add_music(short,130)
        for preview in (True,False):
            mix = audio_post.mix(self.prod,preview=preview)
            self.assertEqual(mix['frames'],cut['frames'])
            self.assertEqual(mix['tracks'],2)
            streams = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                'stream=duration','-of','json',str(self.prod/mix['final'])]))['streams']
            self.assertEqual(len(streams),2)
            for st in streams:
                self.assertAlmostEqual(float(st['duration']),126,delta=1/24)
        (self.prod/first['file']).rename(self.base/'unavailable.wav')
        with self.assertRaises(_schema.Refusal):
            audio_post.mix(self.prod)

    def verify_pack(self,name,count):
        card = packs.cards(self.snapshot())[name]
        self.assertEqual(len(card['bring']),count)
        status, data = self.download(name,'zip',token=self.prod_token)
        self.assertEqual(status,200,data[:100])
        with ZipFile(io.BytesIO(data)) as z:
            expected = [f"{r['label'][1:-1]} - {r['kind']} - {r['name']}" for r in card['bring']]
            self.assertEqual(z.namelist(),expected)
            for entry, ref in zip(expected,card['bring']):
                self.assertEqual(z.read(entry),(self.prod/ref['path']).read_bytes())
        packs.PromptPacks.assert_pack_text(self,card,
            r"""pack.split('\n').filter(l=>/^<(Picture|Audio|Video) /.test(l))""",
            [f"{r['label']} {r['kind'].replace('_',' ')} · {r['name']}" +
             (f" · {r['why']}" if r['why'] else '') for r in card['bring']])
        before = _production.records(self.prod,'approvals')
        if card['drop']['media']=='video':
            row = self.upload(name,self.clip_24,tool='test')
            self.assertIn('/review/',row['folder'])
            self.assertEqual((self.prod/row['folder']/'take.mp4').read_bytes(),self.clip_24.read_bytes())
        else:
            first = self.upload(name,self.img_png)
            dest = self.prod/(first.get('file') or first['image']['file'])
            alt = self.fixtures/'alt.png'
            alt.write_bytes(self.img_png.read_bytes()+b'alt')
            self.upload(name,alt)
            self.assertEqual(dest.read_bytes(),alt.read_bytes())
            self.assertTrue(any(f.read_bytes()==self.img_png.read_bytes()
                                for f in (dest.parent/'history').rglob('*.png')))
        new = _production.records(self.prod,'approvals')[len(before):]
        self.assertFalse(any(r['kind'] in ('select','approve') for r in new))

    def test_sequence_packs(self):
        self.post('slots/insert',count=1)
        self.post('slots/image',slot='C01')
        for kind,name in [('clip','10_takes/C01/h3.prompt.txt'),('image','09_first_frames/C01/C01-I1.prompt.md')]:
            self.post('slots/prompt',slot='C01',kind=kind,image='C01-I1' if kind=='image' else None)
            packs.put(self.prod,name,'An external result')
            self.verify_pack(name,0)

    def test_pipeline_packs_and_legacy_upgrade(self):
        from migrate_rev6 import migrate
        p = packs.PromptPacks()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.replay_steps(5)
        migrate(p.root)
        p.cli('rebuild')
        self.prod = p.root
        self.prod_token = self.post('projects/open',path=str(self.prod))['production']['token']
        image = '04_bible/character/CHR_lion/candidates/lion.png'
        packs.put(self.prod,image,self.img_png.read_bytes())
        p.cli('select','--sheet','CHR_lion','--file',image,*packs.OWNER)
        for name in ('04_bible/character/CHR_mouse/prompt.md','04_bible/prop/PRP_leaf/prompt.md',
                     '04_bible/location/SET_forest_clearing/prompt.md',packs.PANEL,
                     '09_first_frames/C01/first_frame.prompt.md'):
            with self.subTest(prompt=name):
                src = name+'.src.md'
                packs.put(self.prod,src,'Look down. [[src: CHR_lion]]\n')
                packs.trace.build(self.prod,src,name,'first-frame' if '09_first' in name else 'image')
                self.verify_pack(name,1)
        packs.put(self.prod,packs.H3,'A clip.')
        for mode in ('direct_h3','blender'):
            with self.subTest(mode=mode):
                packs.route.set_route(self.prod,mode,clip='C02',owner_note='fixture',host='codex',model='fixture')
                p.add_references(mode)
                self.verify_pack(packs.H3,3)
        jpg = self.fixtures/'result.jpg'
        subprocess.run(['ffmpeg','-v','error','-i',str(self.clip_24),'-frames:v','1',str(jpg)],check=True)
        version = packs.cards(self.snapshot())[packs.PANEL]['version']
        self.upload(packs.PANEL,jpg)
        stale = '/api/prompts/upload?prompt=' + packs.PANEL + '&base_hash=' + version
        self.assertEqual(self.call(stale,self.img_png.read_bytes(),{'X-Filename':'frame.png'})[0],409)
        self.assertTrue(any(f.read_bytes()==jpg.read_bytes() for f in self.prod.rglob('*.jpg')))

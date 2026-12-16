import io
import json
import shutil
import subprocess
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen
from zipfile import ZipFile

from rev6_fixture import Rev6Case
from test_step_one import OWNER, ROOT
import test_import_slots as import_fixtures

import _changes
import _prompt_pack
import _undo
import build_studio
import route
import trace


H3 = '10_takes/C02/h3.prompt.txt'
PANEL = '05_storyboard/P004.prompt.md'


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    return path


def cards(state):
    return {row['prompt']: row for row in state['prompts']['items']}


class PromptPacks(Rev6Case):
    def add_references(self, mode):
        filenames = [
            '09_first_frames/C02/first_frame.png',
            '04_bible/character/CHR_mouse/mouse.png',
            '04_bible/location/SET_forest_clearing/forest.png',
        ]
        recipes = [(f'<Picture {index}>', kind, name, why) for index, (kind, name, why) in enumerate(
            zip(['first_frame', 'character', 'location'], filenames,
                ['opening', 'mouse identity', 'setting']), 1)]
        if mode == 'blender':
            recipes = [('<Video 1>', 'guide', '08_blender/clips/C02_guide.mp4', 'camera and blocking'),
                       ('<Audio 1>', 'audio', '07_audio/C02.wav', 'sound guide'), recipes[0]]
        for index, (_, _, filename, _) in enumerate(recipes):
            put(self.root, filename, f'fixture {index}')
        doc = {'references': [dict(label=label, kind=kind, file=filename, why=why)
                              for label, kind, filename, why in recipes]}
        rel = '07_clips/C02/refs_direct.json' if mode == 'direct_h3' else '10_takes/C02/refs.json'
        put(self.root, rel, json.dumps(doc))
        return recipes

    def test_direct_and_blender_packs_use_route_references_and_clip_plan(self):
        self.replay_steps()
        put(self.root, H3, 'Follow the camera.\n\nNegative prompt: flicker')
        for mode in ('direct_h3', 'blender'):
            with self.subTest(mode=mode):
                route.set_route(self.root, mode, clip='C02', owner_note='Fixture route', host='codex', model='fixture')
                refs = self.add_references(mode)
                card = cards(build_studio.collect(self.root))[H3]
                self.assertEqual([(r['label'], r['kind'], r['path'], r['why']) for r in card['bring']], refs)
                self.assertRegex(card['make'], r'video, 1344×768, 7:4, 24 fps, \d+ frames \([\d.]+ s\)')
                self.assertIn('H3 direct' if mode == 'direct_h3' else 'Blender-guided', card['kind'])
                self.assert_pack_text(card, '[pack.includes("NEGATIVE\\nflicker"), pack.includes("WARNINGS: prompt not traced"), pack.includes(card.bring[0].label + " ")]', [True] * 3)

    def assert_pack_text(self, card, js_checks, expected, *, draft=None):
        node = shutil.which('node')
        if not node:
            return  # The browser acceptance exercises the real clipboard when Node is available.
        template = (ROOT / 'scripts/studio_template.html').read_text()
        formatter = template[template.index('function promptPackText('):template.index('function renderPack(')]
        script = formatter + '\n' + f'const card = {json.dumps(card)};\n'
        script += f'const pack = promptPackText("lion-and-mouse", card, {json.dumps(card["text"] if draft is None else draft)});\n'
        script += f'process.stdout.write(JSON.stringify({js_checks}));'
        result = subprocess.run([node, '-'], input=script, text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout), expected)

    def test_storyboard_uses_frozen_selected_image_only_while_trace_verifies(self):
        self.replay_steps(5)
        self.library_production()
        image = '04_bible/character/CHR_lion/candidates/lion.png'
        image_file = put(self.root, image, 'original selected image')
        self.cli('select', '--sheet', 'CHR_lion', '--file', image, *OWNER)
        source = '05_storyboard/P004.src.md'
        put(self.root, source, 'Lion looks down. [[src: CHR_lion]]\n')
        trace.build(self.root, source, PANEL, 'image')
        image_file.write_bytes(b'working replacement')
        card = cards(build_studio.collect(self.root))[PANEL]
        ref, = card['bring']
        self.assertFalse(card['untraced'])
        self.assertEqual((ref['label'], ref['name'], ref['why']), ('<Picture 1>', 'lion.png', 'CHR_lion'))
        self.assertEqual((self.root / ref['path']).read_bytes(), b'original selected image')
        self.assert_pack_text(card, '[pack.includes("storyboard panel prompt"), pack.includes("<Picture 1> character · lion.png · CHR_lion"), pack.includes("unsaved edit")]', [True] * 3, draft='New line')
        put(self.root, PANEL, 'Changed after tracing')
        card = cards(build_studio.collect(self.root))[PANEL]
        self.assertEqual(card['bring'], [])
        self.assertTrue(card['stale'])
        self.assert_pack_text(card, '[pack.includes("No files to attach"), pack.includes("prompt stale"), pack.includes("unsaved edit")]', [True, True, False])


class PromptEndpoints(unittest.TestCase):
    setUp = import_fixtures.ImportSlotsTest.setUp
    call = import_fixtures.ImportSlotsTest.call

    def post(self, route_name, body):
        status, result = self.call('/api/' + route_name, body)
        self.assertEqual(status, 200, result)
        return result

    def upload(self, prompt, file, *, tool=''):
        path = '/api/prompts/upload?' + urlencode({'prompt': prompt, 'tool': tool})
        status, result = self.call(path, file.read_bytes(), {'X-Filename': file.name})
        self.assertEqual(status, 200, result)
        return result

    def download(self, prompt, index, *, token=None, preview=False):
        query = {'prompt': prompt, 'file': index}
        if token is not None:
            query['production'] = token
        if preview:
            query['preview'] = '1'
        try:
            with urlopen(self.base_url + '/api/prompts/download?' + urlencode(query)) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def test_download_order_missing_files_and_refusal(self):
        self.post('slots/insert', {'count': 1})
        status, result = self.call('/api/route', {'clip': 'C01', 'mode': 'direct_h3', 'owner_note': 'Fixture'})
        self.assertEqual(status, 200, result)
        prompt = '10_takes/C01/h3.prompt.txt'
        put(self.prod, prompt, 'Copy fixture.')
        folder = self.prod / '07_clips/C01'
        folder.mkdir(exist_ok=True)
        (folder / 'link.png').symlink_to(self.img_png)
        for name in ('first.png', 'mouse.png', 'forest.png'):
            shutil.copyfile(self.img_png, folder / name)
        sources = [('first_frame', '07_clips/C01/first.png'), ('character', '07_clips/C01/mouse.png'),
                   ('location', '07_clips/C01/forest.png'), ('prop', '07_clips/C01/missing.png'),
                   ('character', '07_clips/C01/link.png'), ('location', str(self.img_png))]
        refs = [dict(label=f'<Picture {n}>', kind=kind, file=file)
                for n, (kind, file) in enumerate(sources, 1)]
        put(self.prod, '07_clips/C01/refs_direct.json', json.dumps({'references': refs}))
        status, state = self.call('/api/state')
        self.assertEqual(status, 200, state)
        card = cards(state)[prompt]
        self.assertEqual([r['status'] for r in card['bring']], ['ready'] * 3 + ['missing', 'refused', 'refused'])
        self.assertEqual(card['bring'][3]['name'], 'missing.png')
        PromptPacks.assert_pack_text(self, card, '[pack.includes("missing.png: reference missing")]', [True])
        self.assertEqual(self.download(prompt, 'zip')[0], 400)
        self.assertEqual(self.download(prompt, 'zip', token='wrong')[0], 409)
        for index in (3, 4, 5):
            self.assertEqual(self.download(prompt, index, token=self.prod_token)[0], 400)
        self.assertEqual(self.download(prompt, 0, token=self.prod_token, preview=True), (200, self.img_png.read_bytes()))
        status, data = self.download(prompt, 'zip', token=self.prod_token)
        self.assertEqual(status, 200, data[:140])
        with ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ['Picture 1 - first_frame - first.png', 'Picture 2 - character - mouse.png', 'Picture 3 - location - forest.png'])
            self.assertEqual(archive.read(archive.namelist()[0]), self.img_png.read_bytes())

    def test_external_clip_and_image_route_to_existing_review_and_history(self):
        self.post('slots/insert', {'count': 1})
        image = self.post('slots/image', {'slot': 'C01', 'role': 'first_frame'})['image']['id']
        self.post('slots/prompt', {'slot': 'C01', 'kind': 'image', 'image': image})
        self.post('slots/prompt', {'slot': 'C01', 'kind': 'clip'})
        clip_prompt = '10_takes/C01/h3.prompt.txt'
        image_prompt = f'09_first_frames/C01/{image}.prompt.md'
        put(self.prod, clip_prompt, 'An external clip.')
        put(self.prod, image_prompt, 'An external frame.')
        log = self.prod / 'log/approvals.jsonl'
        before = log.read_bytes()
        clip = self.upload(clip_prompt, self.clip_24, tool='External tool')
        take = self.prod / clip['folder']
        self.assertEqual(take.parent.name, 'review')
        self.assertEqual(log.read_bytes(), before)
        request = json.loads((take / 'request.json').read_bytes())
        self.assertEqual((request['origin'], request['external_tool'], request['source_name']),
                         ('external', 'External tool', self.clip_24.name))
        first = self.upload(image_prompt, self.img_png)['image']
        second_file = self.fixtures / 'second.png'
        second_file.write_bytes(self.img_png.read_bytes() + b'fixture')
        second = self.upload(image_prompt, second_file, tool='Paint')['image']
        self.assertEqual((second['origin'], second['external_tool']), ('external', 'Paint'))
        self.assertEqual(first['file'], second['file'])
        self.assertEqual((self.prod / second['file']).read_bytes(), second_file.read_bytes())
        self.assertTrue(any(p.read_bytes() == self.img_png.read_bytes()
                            for p in (self.prod / '09_first_frames/C01/history').rglob('*.png')))


    def test_first_frame_drop_preserves_original_and_restores_without_approval(self):
        destination = '09_first_frames/C01/first_frame.png'
        drop = {'media': 'image', 'path': destination}
        target = put(self.prod, destination, self.img_png.read_bytes() + b'old fixture')
        old = target.read_bytes()
        _prompt_pack.import_result(self.prod, drop, self.img_png, tool='Paint',
                                   filename='fixture.png', who={'host': 'studio'})
        self.assertEqual(target.read_bytes(), self.img_png.read_bytes())
        latest = _changes.rows(self.prod)[-1]
        self.assertEqual((latest['file'], latest['reason']),
                         (destination, 'Imported external image fixture.png from Paint'))
        history, = [key for key, row in _undo.entries(self.prod) if row['item'] == destination]
        _undo.restore(self.prod, history)
        self.assertEqual(target.read_bytes(), old)
        events = [json.loads(line) for line in (self.prod / 'log/approvals.jsonl').read_text().splitlines()]
        self.assertEqual([entry['kind'] for entry in events if entry.get('item') == history], ['restore'])
        self.assertFalse(any(entry['step'] == '09' and entry['kind'] == 'approve' for entry in events))


    def test_prompt_index_metadata_cannot_define_upload_slot(self):
        rel = 'prompts/bgm.prompt.md'
        put(self.prod, rel, 'Music.')
        put(self.prod, 'prompts/index.json', json.dumps({'items': [
            {'prompt': rel, 'target': 'bgm', 'item': 'music', 'drop': {'media': 'image', 'path': 'state.json'}}
        ]}))
        status, state = self.call('/api/state')
        self.assertEqual(status, 200, state)
        self.assertIsNone(cards(state)[rel]['drop'])
        snapshot = (self.prod / 'state.json').read_bytes()
        status, response = self.call('/api/prompts/upload?' + urlencode({'prompt': rel}),
                                     self.img_png.read_bytes(), {'X-Filename': self.img_png.name})
        self.assertEqual(status, 400, response)
        self.assertEqual((self.prod / 'state.json').read_bytes(), snapshot)

    def test_overwritten_image_is_served_no_store_with_updated_bytes(self):
        self.post('slots/insert', {'count': 1})
        image = self.post('slots/image', {'slot': 'C01', 'role': 'first_frame'})['image']['id']
        self.post('slots/prompt', {'slot': 'C01', 'kind': 'image', 'image': image})
        image_prompt = f'09_first_frames/C01/{image}.prompt.md'
        put(self.prod, image_prompt, 'Frame prompt.')
        first = self.upload(image_prompt, self.img_png)['image']['file']
        with urlopen(self.base_url + '/' + first) as resp:
            self.assertEqual(resp.headers.get('Cache-Control'), 'no-store')
            self.assertEqual(resp.read(), self.img_png.read_bytes())
        second_file = self.fixtures / 'second_cache.png'
        second_file.write_bytes(self.img_png.read_bytes() + b'updated')
        self.upload(image_prompt, second_file, tool='Krita')
        with urlopen(self.base_url + '/' + first + '?v=2') as resp:
            self.assertEqual(resp.headers.get('Cache-Control'), 'no-store')
            self.assertEqual(resp.read(), second_file.read_bytes())

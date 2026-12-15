"""Build Vibe2 Studio: a colourful, slide-style reader for a production (studio.html).

The page is self-contained and opens from file://. Opened through scripts/studio.py it can also
switch each clip's route (Blender guide or direct H3); everything else stays a decision in chat.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys

from _production import STEPS, atomic, existing, records, safe
from _schema import Refusal, parse_json
from build_log import Log
import route as routes

TEMPLATE = Path(__file__).resolve().parent / 'studio_template.html'
VIDEO = ('.mp4', '.webm', '.mov')


def beats(brief):
    return [{'id': ident, 'text': body.strip()} for ident, body in
            re.findall(r'^\|\s*(B[0-9]{2})\s*\|\s*(.+?)\s*\|\s*$', brief, re.MULTILINE)]


def clip_media(root, clip):
    """Every playable file for a clip: Blender guides, working takes, approved and discarded takes."""
    found = []
    for folder, kind in ((f'09_first_frames/{clip}', 'first frame'), (f'10_takes/{clip}', 'take'),
                         (f'09_clips/{clip}', 'clip')):
        base = safe(root, folder)
        if base.is_dir():
            for path in sorted(base.rglob('*')):
                relative = path.relative_to(root).as_posix()
                if path.suffix.lower() in VIDEO + ('.png',) and '/rev/' not in relative:
                    state = ('approved' if '/approved/' in relative else
                             'discarded' if '/discarded/' in relative else kind)
                    found.append({'file': relative, 'state': state, 'name': path.name})
    # Fast-fail runs (before plan revision 6) saved flat files such as 09_clips/C01_take01.mp4.
    flat = safe(root, '09_clips')
    if flat.is_dir():
        for path in sorted(flat.glob(f'{clip}_*')):
            if path.suffix.lower() in VIDEO:
                found.append({'file': path.relative_to(root).as_posix(), 'state': 'take',
                              'name': path.name})
    blender = safe(root, '08_blender/clips')
    if blender.is_dir():
        for path in sorted(blender.glob(f'{clip}_*')):
            if path.suffix.lower() in VIDEO + ('.png',):
                found.append({'file': path.relative_to(root).as_posix(),
                              'state': 'guide' if path.suffix != '.png' else 'still',
                              'name': path.name})
    return found


def collect(root):
    state = parse_json(existing(root, 'state.json').read_text(encoding='utf-8'))
    rows = records(root, 'approvals')
    log = Log(root, state, rows, records(root, 'jobs'))

    def approved_text(name):
        frozen = log.files.get(name)
        return log.read(frozen) if frozen else ''

    board = log.data('03_shotboard/shotboard.json')
    clips = [clip['clip'] for clip in board.get('clip_plan', [])]
    sheets = {}
    for name, frozen in log.files.items():
        if name.startswith('04_bible/') and name.endswith('/selected.json'):
            data = parse_json(log.read(frozen))
            prompt = approved_text(str(PurePosixPath(name).parent / 'prompt.md'))
            sheets[data['sheet']] = {'file': data['file'], 'kind': PurePosixPath(name).parts[1],
                                     'prompt': prompt}
    for name in log.files:
        match = re.fullmatch(r'04_bible/(character|prop|location)/([A-Za-z0-9_]+)/prompt\.md', name)
        if match and match[2] not in sheets:
            sheets[match[2]] = {'file': None, 'kind': match[1], 'prompt': approved_text(name)}
    panels = {}
    for name, frozen in log.files.items():
        match = re.fullmatch(r'05_storyboard/(P[0-9]{3})\.(prompt\.md|png)', name)
        if match:
            entry = panels.setdefault(match[1], {'image': None, 'prompt': ''})
            if match[2] == 'png':
                entry['image'] = frozen
            else:
                entry['prompt'] = log.read(frozen)
    route = routes.read(root)
    refs = {}
    for clip in clips:
        refs[clip] = {'blender': log.data(f'10_takes/{clip}/refs.json') or None,
                      'direct': log.data(f'07_clips/{clip}/refs_direct.json') or None}
        proposal = safe(root, f'07_clips/{clip}/refs_direct.json')
        if refs[clip]['direct'] is None and proposal.is_file():
            refs[clip]['direct'] = dict(parse_json(proposal.read_text(encoding='utf-8')),
                                        proposal=True)
    route_log = []
    route_path = safe(root, 'log/route.jsonl')
    if route_path.is_file():
        route_log = [parse_json(line) for line in route_path.read_text(encoding='utf-8').splitlines()
                     if line.strip()]
    return {
        'state': state,
        'steps': list(STEPS),
        'direction': log.data('01_direction/direction.json'),
        'brief': approved_text('00_brief/brief.md'),
        'beats': beats(approved_text('00_brief/brief.md')),
        'screenplay': approved_text('02_screenplay/screenplay.md'),
        'shotboard': board,
        'sheets': sheets,
        'panels': panels,
        'route': {'default': route['default'], 'clips': route['clips'],
                  'per_clip': {clip: routes.for_clip(route, clip) for clip in clips},
                  'log': route_log[-20:]},
        'refs': refs,
        'media': {clip: clip_media(root, clip) for clip in clips},
        'approvals': rows[-60:],
    }


def render(data):
    embedded = json.dumps(data, ensure_ascii=False, sort_keys=True).replace('</', '<\\/')
    page = TEMPLATE.read_text(encoding='utf-8')
    title = data['state']['production']
    return (page.replace('__TITLE__', re.sub(r'[<>&"]', '', title))
                .replace('__DATA__', embedded))


def build(root):
    atomic(safe(root, 'studio.html'), render(collect(root)).encode())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('production', type=Path)
    args = cli.parse_args()
    try:
        build(args.production.resolve())
        print(json.dumps({'studio': 'studio.html'}))
        return 0
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except (OSError, UnicodeError, ValueError, KeyError) as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

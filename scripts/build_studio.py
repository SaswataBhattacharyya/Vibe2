"""Build Vibe2 Studio: a colourful, slide-style reader and live editor for a production (studio.html).

The page is self-contained and opens from file:// read-only. Opened through scripts/studio.py
it enables hash-checked editing, setting chips & popups, genre sliders, prompt traces, feedback
with Teach toggle, learning proposals, and live reload via SSE.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys

import _changes as changes
import _library as lib
from _production import POSITIVE, STEPS, atomic, existing, latest, records, safe, working
from _schema import Refusal, parse_json
from build_log import Log
import feedback as feedbacks
import learn as learning
import route as routes
import settings as preset_settings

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


def _read_json_if(path, default):
    if path.is_file():
        try:
            return parse_json(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    return default


def _prompt_history(root, target, item):
    folder = safe(root, f'prompts/history/{target}/{item}')
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob('*.txt'), reverse=True):
        rel = path.relative_to(root).as_posix()
        tpath = safe(root, rel + '.trace.json')
        out.append({
            'name': path.name,
            'file': rel,
            'text': path.read_text(encoding='utf-8'),
            'trace': _read_json_if(tpath, None),
        })
    return out[:20]


def collect_prompts(root):
    root = Path(root).resolve()
    index = _read_json_if(safe(root, 'prompts/index.json'), {'items': []})
    items = []
    seen = set()
    for entry in index.get('items', []):
        prompt_rel = entry.get('prompt')
        if not prompt_rel or prompt_rel in seen:
            continue
        seen.add(prompt_rel)
        pfile = safe(root, prompt_rel)
        trel = entry.get('trace') or (prompt_rel + '.trace.json')
        tfile = safe(root, trel)
        text = pfile.read_text(encoding='utf-8') if pfile.is_file() else ''
        trace = _read_json_if(tfile, None)
        items.append({
            'target': entry.get('target') or '',
            'item': entry.get('item') or '',
            'prompt': prompt_rel,
            'src': entry.get('src'),
            'trace_file': trel,
            'text': text,
            'hash': changes.file_hash(pfile) if pfile.is_file() else None,
            'trace': trace,
            'untraced': True if trace is None else bool(trace.get('untraced')),
            'history': _prompt_history(root, entry.get('target') or '', entry.get('item') or ''),
        })
    return {'items': items}


def collect_learning(root):
    root = Path(root).resolve()
    try:
        pending = learning.pending(root)
    except (OSError, Refusal, ValueError):
        pending = {}
    try:
        raw_props = learning.proposals(root)
    except (OSError, Refusal, ValueError):
        raw_props = []
    props = []
    for row in raw_props:
        pid = row['id']
        diff_path = safe(root, f'feedback/proposals/{pid}/diff.md')
        diff_text = diff_path.read_text(encoding='utf-8') if diff_path.is_file() else ''
        fixture_files = {'old': [], 'new': []}
        for side in ('old', 'new'):
            fdir = (row.get('fixture') or {}).get(side)
            if fdir:
                folder = safe(root, fdir)
                if folder.is_dir():
                    for fpath in sorted(folder.rglob('*')):
                        if fpath.is_file():
                            rel = fpath.relative_to(root).as_posix()
                            preview = None
                            if fpath.suffix.lower() in ('.md', '.txt', '.json'):
                                try:
                                    preview = fpath.read_text(encoding='utf-8')[:1200]
                                except UnicodeDecodeError:
                                    pass
                            fixture_files[side].append({'file': rel, 'name': fpath.name, 'preview': preview})
        props.append({**row, 'diff': diff_text, 'fixture_files': fixture_files})
    count = sum(len(v) for v in pending.values()) + sum(
        1 for p in props if p.get('status') in ('draft', 'fixture_ready')
    )
    return {'pending': pending, 'pending_count': count, 'proposals': props}


def _edited_steps(root, rows):
    edited = set()
    for (step, _item), row in latest(rows).items():
        if row['kind'] not in POSITIVE:
            continue
        for out in row.get('outputs', []):
            wrel = working(out['path'], row['kind'])
            wpath = safe(root, wrel)
            if wpath.is_file():
                cur = changes.file_hash(wpath).removeprefix('sha256:')
                if cur != out['sha256']:
                    edited.add(step)
                    break
    return sorted(edited)


def _scenes_mix(root, project, board, library=None):
    scenes = {}
    if not project or project.get('preset_format') != 'library-1':
        return scenes
    available = [item['id'] for item in project.get('genres_available', [])]
    board_scenes = [s['id'] for s in (board or {}).get('scenes', [])] or list((project.get('scenes') or {}).keys()) or ['SC01']
    # Count actual tagged beats per genre if shots/beats carry a genre field
    for sc in board_scenes:
        sc_entry = (project.get('scenes') or {}).get(sc, {})
        mix = sc_entry.get('genre_mix') or project.get('default_genre_mix') or {}
        tie_break = sc_entry.get('lead_tie_break')
        n_beats = lib.count_beats(root, sc)
        # Actual tagged beats from shotboard
        actual = {}
        seen_beats = set()
        for shot in (board or {}).get('shots', []):
            if shot.get('scene') != sc:
                continue
            g = shot.get('genre')
            for b in shot.get('beats', []):
                if b not in seen_beats:
                    seen_beats.add(b)
                    if g:
                        actual[g] = actual.get(g, 0) + 1
        lead = None
        tie = False
        targets = {}
        conflicts = []
        try:
            _, _, info = lib.resolve(root, sc, document=project, n_beats=n_beats, library=library)
            lead = info.get('lead')
            targets = info.get('beat_targets') or {}
            conflicts = info.get('conflicts') or []
        except Refusal as err:
            if 'tie' in str(err).lower():
                tie = True
                if mix:
                    top = max(mix.values())
                    lead = ' / '.join(sorted(k for k, v in mix.items() if v == top))
            else:
                conflicts = [str(err)]
        scenes[sc] = {
            'mix': mix,
            'lead': lead,
            'lead_tie_break': tie_break,
            'tie': tie,
            'total_beats': n_beats,
            'beat_targets': targets,
            'actual_beats': actual,
            'conflicts': conflicts,
            'available_genres': available,
        }
    return scenes


def _update_dots(root, project, library=None):
    dots = {}
    if not project or project.get('preset_format') != 'library-1':
        return dots
    try:
        for row in preset_settings.list_presets(root, library=library):
            if row.get('update_available') and row['kind'] in ('type', 'genre', 'style', 'look'):
                pinned = project.get('pinned', {}).get(row['kind'], {})
                if pinned.get('id') == row['id']:
                    dots[row['kind']] = row['versions'][0]
    except (OSError, Refusal, ValueError):
        pass
    return dots


def collect(root, *, library=None):
    root = Path(root).resolve()
    state = parse_json(existing(root, 'state.json').read_text(encoding='utf-8'))
    rows = records(root, 'approvals')
    jobs = records(root, 'jobs')
    log = Log(root, state, rows, jobs)

    def approved_text(name):
        frozen = log.files.get(name)
        return log.read(frozen) if frozen else ''

    board = log.data('03_shotboard/shotboard.json')
    # Also load working shotboard / screenplay if present so Studio edits appear immediately.
    working_board_path = safe(root, '03_shotboard/shotboard.json')
    working_board = _read_json_if(working_board_path, None) or board
    working_script_path = safe(root, '02_screenplay/screenplay.md')
    working_script = (working_script_path.read_text(encoding='utf-8')
                      if working_script_path.is_file() else approved_text('02_screenplay/screenplay.md'))
    working_brief_path = safe(root, '00_brief/brief.md')
    brief_text = approved_text('00_brief/brief.md') or (
        working_brief_path.read_text(encoding='utf-8') if working_brief_path.is_file() else ''
    )

    active_board = working_board or board or {}
    clips = [clip['clip'] for clip in active_board.get('clip_plan', [])]
    sheets = {}
    for name, frozen in log.files.items():
        if name.startswith('04_bible/') and name.endswith('/selected.json'):
            data = parse_json(log.read(frozen))
            prompt = approved_text(str(PurePosixPath(name).parent / 'prompt.md'))
            sheets[data['sheet']] = {'file': data['file'], 'kind': PurePosixPath(name).parts[1],
                                     'prompt': prompt,
                                     'prompt_path': str(PurePosixPath(name).parent / 'prompt.md')}
    for name in log.files:
        match = re.fullmatch(r'04_bible/(character|prop|location)/([A-Za-z0-9_]+)/prompt\.md', name)
        if match and match[2] not in sheets:
            sheets[match[2]] = {'file': None, 'kind': match[1], 'prompt': approved_text(name),
                                'prompt_path': name}
    panels = {}
    for name, frozen in log.files.items():
        match = re.fullmatch(r'05_storyboard/(P[0-9]{3})\.(prompt\.md|png)', name)
        if match:
            entry = panels.setdefault(match[1], {'image': None, 'prompt': '',
                                                 'prompt_path': f'05_storyboard/{match[1]}.prompt.md'})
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

    project = _read_json_if(safe(root, 'project.json'), None)
    stale = _read_json_if(safe(root, 'settings/stale.json'), {'items': []})
    try:
        changes_tail = changes.rows(root)[-60:]
    except (OSError, Refusal, ValueError):
        changes_tail = []

    try:
        fb_signals = feedbacks.effective(root)
    except (OSError, Refusal, ValueError):
        fb_signals = []

    prompts_data = collect_prompts(root)
    learning_data = collect_learning(root)
    edited_steps = _edited_steps(root, rows)
    scenes_mix = _scenes_mix(root, project, active_board, library=library)
    update_dots = _update_dots(root, project, library=library)

    # Current hashes of key editable working files for conflict-checked Studio writes.
    file_hashes = {}
    for rel in ('00_brief/brief.md', '02_screenplay/screenplay.md', '03_shotboard/shotboard.json'):
        h = changes.current_hash(root, rel)
        if h:
            file_hashes[rel] = h
    for pitem in prompts_data['items']:
        if pitem.get('hash'):
            file_hashes[pitem['prompt']] = pitem['hash']
    for sdata in sheets.values():
        rel = sdata.get('prompt_path')
        if rel:
            h = changes.current_hash(root, rel)
            if h:
                file_hashes[rel] = h
    for pdata in panels.values():
        rel = pdata.get('prompt_path')
        if rel:
            h = changes.current_hash(root, rel)
            if h:
                file_hashes[rel] = h

    return {
        'state': state,
        'steps': list(STEPS),
        'project': project,
        'direction': log.data('01_direction/direction.json'),
        'brief': brief_text,
        'beats': beats(brief_text),
        'screenplay': working_script,
        'approved_screenplay': approved_text('02_screenplay/screenplay.md'),
        'shotboard': active_board,
        'approved_shotboard': board,
        'sheets': sheets,
        'panels': panels,
        'route': {'default': route['default'], 'clips': route['clips'],
                  'per_clip': {clip: routes.for_clip(route, clip) for clip in clips},
                  'log': route_log[-20:]},
        'refs': refs,
        'media': {clip: clip_media(root, clip) for clip in clips},
        'approvals': rows[-60:],
        'jobs': jobs[-40:],
        'stale': stale,
        'changes_tail': changes_tail,
        'edited_steps': edited_steps,
        'scenes_mix': scenes_mix,
        'prompts': prompts_data,
        'feedback': fb_signals,
        'feedback_what': list(feedbacks.WHAT),
        'pending_learning': learning_data,
        'update_dots': update_dots,
        'file_hashes': file_hashes,
    }


def render(data):
    embedded = json.dumps(data, ensure_ascii=False, sort_keys=True).replace('</', '<\\/')
    page = TEMPLATE.read_text(encoding='utf-8')
    title = data['state']['production']
    return (page.replace('__TITLE__', re.sub(r'[<>&"]', '', title))
                .replace('__DATA__', embedded))


def build(root, *, library=None):
    atomic(safe(root, 'studio.html'), render(collect(root, library=library)).encode('utf-8'))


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

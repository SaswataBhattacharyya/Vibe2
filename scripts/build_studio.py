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
import _prompt_pack as packs
from _production import POSITIVE, STEPS, atomic, digest, existing, latest, records, safe, working
from _schema import Refusal, parse_json
import _slots_import as slots_import
from build_log import Log
import feedback as feedbacks
import learn as learning
import route as routes
import settings as preset_settings
import trace as tracing

TEMPLATE = Path(__file__).resolve().parent / 'studio_template.html'
VIDEO = ('.mp4', '.webm', '.mov')


def read_text_and_hash(path):
    """Read bytes once and derive both UTF-8 text and sha256 hash from those exact bytes."""
    raw = path.read_bytes()
    return raw.decode('utf-8'), 'sha256:' + digest(raw)


def read_json_and_hash(path):
    """Read bytes once and derive both parsed JSON and sha256 hash from those exact bytes."""
    text, h = read_text_and_hash(path)
    return parse_json(text), h


def _cached_read(root, rel, cache):
    """Read an editable file's (text, sha256) at most once per collect() call."""
    if cache is not None and rel in cache:
        return cache[rel]
    path = safe(root, rel)
    if not path.is_file() or path.is_symlink():
        return None
    pair = read_text_and_hash(path)
    if cache is not None:
        cache[rel] = pair
    return pair


def production_identity(root):
    """Canonical identity of a production from project.json/state.json plus its resolved path."""
    root = Path(root).resolve()
    pid = None
    slug = root.name
    name = root.name
    try:
        pfile = safe(root, 'project.json')
        if pfile.is_file() and not pfile.is_symlink():
            doc = parse_json(pfile.read_text(encoding='utf-8'))
            pid = doc.get('id') or doc.get('slug')
            slug = doc.get('slug') or slug
            name = doc.get('name') or name
    except (OSError, Refusal, ValueError):
        pass
    if not pid:
        try:
            sfile = safe(root, 'state.json')
            if sfile.is_file() and not sfile.is_symlink():
                sdoc = parse_json(sfile.read_text(encoding='utf-8'))
                pid = sdoc.get('production') or slug
        except (OSError, Refusal, ValueError):
            pid = slug
    pid = str(pid or slug)
    return {
        'id': pid,
        'slug': str(slug),
        'name': str(name),
        'path': str(root),
        'token': f'{pid}@{str(root)}',
    }


def beats(brief):
    return [{'id': ident, 'text': body.strip()} for ident, body in
            re.findall(r'^\|\s*(B[0-9]{2})\s*\|\s*(.+?)\s*\|\s*$', brief, re.MULTILINE)]


def _safe_file(root, path):
    """Validate any discovered file is inside root and not a symlink."""
    if path.is_symlink() or not path.is_file():
        return None
    try:
        rel = path.relative_to(root).as_posix()
        checked = safe(root, rel)
    except (Refusal, ValueError):
        return None
    return checked, rel


def clip_media(root, clip):
    """Every playable file for a clip: Blender guides, working takes, approved and discarded takes."""
    found = []
    for folder, kind in ((f'09_first_frames/{clip}', 'first frame'), (f'10_takes/{clip}', 'take'),
                         (f'09_clips/{clip}', 'clip')):
        base = safe(root, folder)
        if base.is_dir():
            for path in sorted(base.rglob('*')):
                ok = _safe_file(root, path)
                if not ok:
                    continue
                _, relative = ok
                if path.name == 'browser.mp4' or '/history/' in relative:
                    continue
                if path.suffix.lower() in VIDEO + ('.png',) and '/rev/' not in relative:
                    state = ('approved' if '/approved/' in relative else
                             'discarded' if '/discarded/' in relative else kind)
                    preview = path.with_name('browser.mp4')
                    found.append({'file': preview.relative_to(root).as_posix() if preview.is_file() else relative,
                                  'take': path.parent.name if path.name == 'take.mp4' else None,
                                  'state': state, 'name': path.parent.name if path.name == 'take.mp4' else path.name})
    flat = safe(root, '09_clips')
    if flat.is_dir():
        for path in sorted(flat.glob(f'{clip}_*')):
            ok = _safe_file(root, path)
            if ok and path.suffix.lower() in VIDEO:
                found.append({'file': ok[1], 'state': 'take', 'name': path.name})
    blender = safe(root, '08_blender/clips')
    if blender.is_dir():
        for path in sorted(blender.glob(f'{clip}_*')):
            ok = _safe_file(root, path)
            if ok and path.suffix.lower() in VIDEO + ('.png',):
                found.append({'file': ok[1],
                              'state': 'guide' if path.suffix != '.png' else 'still',
                              'name': path.name})
    return found


def _read_json_if(path, default):
    if path.is_file() and not path.is_symlink():
        try:
            return parse_json(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    return default


def _prompt_history(root, target, item, *, prompt_name=None):
    if not target or not item:
        return []
    try:
        folder = safe(root, f'prompts/history/{target}/{item}')
    except Refusal:
        return []
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob('*.txt'), reverse=True):
        ok = _safe_file(root, path)
        if not ok:
            continue
        checked, rel = ok
        try:
            text, h = read_text_and_hash(checked)
        except (OSError, UnicodeDecodeError):
            continue
        verified, reason = tracing.inspect_trace(
            root, prompt_name or rel,
            prompt_file=rel,
            trace_file=rel + '.trace.json',
            body=text.encode('utf-8'),
        )
        out.append({
            'name': checked.name,
            'file': rel,
            'text': text,
            'hash': h,
            'trace': verified,
            'untraced': verified is None,
            'reason': reason,
        })
    return out[:20]


def collect_prompts(root, *, cache=None, extra=()):
    root = Path(root).resolve()
    index = _read_json_if(safe(root, 'prompts/index.json'), {'items': []})
    items = []
    by_path = {entry['prompt']: entry for entry in extra}
    for entry in index.get('items', []):
        if entry.get('prompt'):
            name = entry['prompt']
            metadata = {key: entry[key] for key in ('target', 'item', 'src', 'trace') if key in entry}
            by_path[name] = {**metadata, **by_path.get(name, {})}
    for prompt_rel, entry in by_path.items():
        try:
            safe(root, prompt_rel)
            trel = entry.get('trace') or (prompt_rel + '.trace.json')
            safe(root, trel)
        except Refusal:
            continue
        cached = _cached_read(root, prompt_rel, cache)
        text, h = cached if cached is not None else ('', None)
        body = text.encode('utf-8') if cached is not None else None
        verified, reason = tracing.inspect_trace(
            root, prompt_rel,
            prompt_file=prompt_rel,
            trace_file=trel,
            body=body,
        )
        trace_stale = (
            verified is None
            and reason is not None
            and reason not in ('prompt file is missing', 'trace file is missing',
                               'prompt was registered without sources')
        )
        items.append({
            'target': entry.get('target') or '',
            'item': entry.get('item') or '',
            'prompt': prompt_rel,
            'src': entry.get('src'),
            'drop': entry.get('drop'),
            'trace_file': trel,
            'text': text,
            'hash': h,
            # Only verified provenance from trace.inspect_trace() is ever exposed (Finding Q).
            'trace': verified,
            'untraced': verified is None,
            'reason': reason,
            'trace_stale': trace_stale,
            'history': _prompt_history(
                root, entry.get('target') or '', entry.get('item') or '', prompt_name=prompt_rel,
            ),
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
        diff_text = diff_path.read_text(encoding='utf-8') if diff_path.is_file() and not diff_path.is_symlink() else ''
        fixture_files = {'old': [], 'new': []}
        for side in ('old', 'new'):
            fdir = (row.get('fixture') or {}).get(side)
            if fdir:
                try:
                    folder = safe(root, fdir)
                except Refusal:
                    continue
                if folder.is_dir():
                    for fpath in sorted(folder.rglob('*')):
                        ok = _safe_file(root, fpath)
                        if not ok:
                            continue
                        checked, rel = ok
                        preview = None
                        if checked.suffix.lower() in ('.md', '.txt', '.json'):
                            try:
                                preview = checked.read_text(encoding='utf-8')[:1200]
                            except UnicodeDecodeError:
                                pass
                        fixture_files[side].append({'file': rel, 'name': checked.name, 'preview': preview})
        props.append({**row, 'diff': diff_text, 'fixture_files': fixture_files})
    count = sum(len(v) for v in pending.values()) + sum(
        1 for p in props if p.get('status') in ('draft', 'fixture_ready')
    )
    return {'pending': pending, 'pending_count': count, 'proposals': props}


def _edited_steps(root, rows, *, cache=None):
    edited = set()
    for (step, _item), row in latest(rows).items():
        if row['kind'] not in POSITIVE:
            continue
        for out in row.get('outputs', []):
            wrel = working(out['path'], row['kind'])
            try:
                wpath = safe(root, wrel)
            except Refusal:
                continue
            if wpath.is_file() and not wpath.is_symlink():
                if cache is not None and wrel in cache:
                    cur = cache[wrel][1].removeprefix('sha256:')
                else:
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
    beat_genres = (board or {}).get('beat_genres') or {}
    beat_map = (board or {}).get('beat_map') or {}
    for sc in board_scenes:
        sc_entry = (project.get('scenes') or {}).get(sc, {})
        mix = sc_entry.get('genre_mix') or project.get('default_genre_mix') or {}
        tie_break = sc_entry.get('lead_tie_break')
        # Determine scene beats from beat_map + scene shots (Finding 13).
        scene_shots = {s['id'] for s in (board or {}).get('shots', []) if s.get('scene') == sc}
        if beat_map:
            scene_beats = [b for b, sids in beat_map.items() if any(sid in scene_shots for sid in sids)]
        else:
            scene_beats = list(dict.fromkeys(
                b for s in (board or {}).get('shots', []) if s.get('scene') == sc for b in s.get('beats', [])
            ))
        if scene_beats:
            n_beats = len(scene_beats)
        else:
            try:
                n_beats = lib.count_beats(root, sc)
            except (Refusal, OSError, ValueError):
                n_beats = 0
        lead = None
        tie = False
        targets = {}
        conflicts = []
        try:
            _, _, info = lib.resolve(root, sc, document=project, n_beats=n_beats, library=library)
            lead = info.get('lead')
            targets = info.get('beat_targets') or {}
            conflicts = info.get('conflicts') or []
        except (Refusal, OSError, ValueError) as err:
            if 'tie' in str(err).lower():
                tie = True
                if mix:
                    top = max(mix.values())
                    lead = ' / '.join(sorted(k for k, v in mix.items() if v == top))
            else:
                conflicts = [str(err)]
        # Actual beat counts per genre: beat_genres[b], falling back to scene's lead genre (Finding 13).
        actual = {}
        default_genre = lead if lead and not tie else (tie_break if tie and tie_break else None)
        for b in scene_beats:
            g = beat_genres.get(b) or default_genre
            if g:
                actual[g] = actual.get(g, 0) + 1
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


def _missing_frozen_stale(root, rows, state):
    """Report approved frozen files that are missing or altered as stale items with their path."""
    found = []
    seen = set()
    for (step, item), row in latest(rows).items():
        if row['kind'] not in POSITIVE:
            continue
        for out in row.get('outputs', []):
            rel = out.get('path')
            if not rel:
                continue
            try:
                path = safe(root, rel)
                missing = not path.is_file() or path.is_symlink()
            except Refusal:
                missing = True
            if missing:
                key = (step, rel)
                if key not in seen:
                    seen.add(key)
                    found.append({
                        'step': step,
                        'item': item,
                        'path': rel,
                        'reason': f'missing frozen file: {rel}',
                        'source': 'frozen',
                    })
    for entry in (state or {}).get('stale', []):
        rel = entry.get('path')
        if not rel:
            continue
        match = re.match(r'^([0-9]{2})_', rel)
        step = match[1] if match else None
        if step and (step, rel) not in seen:
            seen.add((step, rel))
            reason = entry.get('reason') or 'frozen file is missing or changed'
            found.append({
                'step': step,
                'item': None,
                'path': rel,
                'reason': f'{reason}: {rel}',
                'source': 'frozen',
            })
    return found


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

    # Read once, hash once, cached per collect() call for every editable file (Findings 3 & D).
    read_cache = {}
    file_hashes = {}

    board = log.data('03_shotboard/shotboard.json')
    working_board = None
    cached_board = _cached_read(root, '03_shotboard/shotboard.json', read_cache)
    if cached_board is not None:
        try:
            working_board = parse_json(cached_board[0])
            file_hashes['03_shotboard/shotboard.json'] = cached_board[1]
        except ValueError:
            working_board = None

    working_script = approved_text('02_screenplay/screenplay.md')
    cached_script = _cached_read(root, '02_screenplay/screenplay.md', read_cache)
    if cached_script is not None:
        working_script, h = cached_script
        file_hashes['02_screenplay/screenplay.md'] = h

    brief_text = approved_text('00_brief/brief.md')
    cached_brief = _cached_read(root, '00_brief/brief.md', read_cache)
    if cached_brief is not None:
        wb_text, h = cached_brief
        file_hashes['00_brief/brief.md'] = h
        if not brief_text:
            brief_text = wb_text

    active_board = working_board or board or {}
    clips = [clip['clip'] for clip in active_board.get('clip_plan', [])]

    def working_or_approved_prompt(rel):
        cached = _cached_read(root, rel, read_cache)
        if cached is not None:
            txt, h = cached
            file_hashes[rel] = h
            return txt
        return approved_text(rel)

    sheets = {}
    for name, frozen in log.files.items():
        if name.startswith('04_bible/') and name.endswith('/selected.json'):
            raw_sel = log.read(frozen)
            if not raw_sel:
                continue
            try:
                data = parse_json(raw_sel)
            except (Refusal, ValueError):
                continue
            if 'sheet' not in data or 'file' not in data:
                continue
            prel = str(PurePosixPath(name).parent / 'prompt.md')
            sheets[data['sheet']] = {'file': data['file'], 'kind': PurePosixPath(name).parts[1],
                                     'prompt': working_or_approved_prompt(prel),
                                     'prompt_path': prel}
    for name in log.files:
        match = re.fullmatch(r'04_bible/(character|prop|location)/([A-Za-z0-9_]+)/prompt\.md', name)
        if match and match[2] not in sheets:
            sheets[match[2]] = {'file': None, 'kind': match[1],
                                'prompt': working_or_approved_prompt(name),
                                'prompt_path': name}
    bible = safe(root, '04_bible')
    for prompt in sorted(bible.glob('*/*/prompt.md')):
        name = prompt.relative_to(root).as_posix()
        match = re.fullmatch(packs.SHEET, name)
        if match and match[2] not in sheets:
            try:
                safe(root, name)
            except Refusal:
                continue
            sheets[match[2]] = {'file': None, 'kind': match[1],
                                'prompt': working_or_approved_prompt(name), 'prompt_path': name}
    panels = {}
    for name, frozen in log.files.items():
        match = re.fullmatch(r'05_storyboard/(P[0-9]{3})\.(prompt\.md|png)', name)
        if match:
            prel = f'05_storyboard/{match[1]}.prompt.md'
            entry = panels.setdefault(match[1], {'image': None, 'prompt': '', 'prompt_path': prel})
            if match[2] == 'png':
                entry['image'] = frozen
            else:
                entry['prompt'] = working_or_approved_prompt(prel)

    route = routes.read(root)
    slots_data = slots_import.collect_slots_data(root, route_data=route)
    if not clips and slots_data['slots']:
        clips = [s['id'] for s in slots_data['slots']]
    refs = {}
    for clip in clips:
        refs[clip] = {'blender': log.data(f'10_takes/{clip}/refs.json') or None,
                      'direct': log.data(f'07_clips/{clip}/refs_direct.json') or None}
        proposal = safe(root, f'07_clips/{clip}/refs_direct.json')
        if refs[clip]['direct'] is None and proposal.is_file() and not proposal.is_symlink():
            refs[clip]['direct'] = dict(parse_json(proposal.read_text(encoding='utf-8')),
                                        proposal=True)
    route_log = []
    route_path = safe(root, 'log/route.jsonl')
    if route_path.is_file() and not route_path.is_symlink():
        route_log = [parse_json(line) for line in route_path.read_text(encoding='utf-8').splitlines()
                     if line.strip()]

    project = _read_json_if(safe(root, 'project.json'), None)
    stale = _read_json_if(safe(root, 'settings/stale.json'), {'items': []})
    missing_stale = _missing_frozen_stale(root, rows, state)
    if missing_stale:
        stale = {'items': list(stale.get('items', [])) + missing_stale}
    try:
        changes_tail = changes.rows(root)[-60:]
    except (OSError, Refusal, ValueError):
        changes_tail = []

    try:
        fb_signals = feedbacks.effective(root)
    except (OSError, Refusal, ValueError):
        fb_signals = []

    cards = []
    pack_refs = {clip: documents.copy() for clip, documents in refs.items()}

    def add_card(path, item, target, drop=None):
        cards.append(dict(prompt=path, item=item, target=target, drop=drop))

    for item, sheet in sheets.items():
        add_card(sheet['prompt_path'], item, 'image')
    for shot in active_board.get('shots', []):
        for item in shot.get('panels', []):
            add_card(f'05_storyboard/{item}.prompt.md', item, 'image')
    for item, panel in panels.items():
        add_card(panel['prompt_path'], item, 'image')
    for clip in clips:
        add_card(f'10_takes/{clip}/h3.prompt.txt', clip, 'h3')
        if slots_data['mode'] != 'import':
            add_card(f'09_first_frames/{clip}/first_frame.prompt.md', clip, 'first-frame')
        for ref_kind, name in (('blender', f'10_takes/{clip}/refs.json'),
                               ('direct', f'07_clips/{clip}/refs_direct.json')):
            current_refs = _read_json_if(safe(root, name), None)
            if current_refs is not None:
                pack_refs[clip][ref_kind] = current_refs
    for slot in slots_data['slots']:
        for request in slot.get('requests', []):
            image = request.get('image')
            if image:
                path = f"09_first_frames/{slot['id']}/{image}.prompt.md"
                add_card(path, image, 'image', {'slot': slot['id'], 'image': image, 'media': 'image'})
    prompts_data = collect_prompts(root, cache=read_cache, extra=cards)
    frozen_hashes = {entry['path']: entry['sha256'] for row in rows for entry in row.get('outputs', [])}
    for card in prompts_data['items']:
        if card['hash'] is None and card['prompt'] in log.files:
            frozen = log.files[card['prompt']]
            text = log.read(frozen)
            if text:
                sidecar = log.files.get(card['prompt'] + '.trace.json') or frozen + '.trace.json'
                verified, reason = tracing.inspect_trace(root, card['prompt'], prompt_file=frozen,
                                                         trace_file=sidecar, body=text.encode('utf-8'),
                                                         hashes=frozen_hashes)
                card.update(text=text, trace=verified, untraced=verified is None, reason=reason,
                            trace_stale=verified is None and sidecar in frozen_hashes
                            and reason != 'prompt was registered without sources')
    packs.add_packs(root, prompts_data['items'], rows=rows, board=active_board,
                    slots=slots_data, refs=pack_refs, route=route, stale=stale, state=state)
    for pitem in prompts_data['items']:
        if pitem.get('hash'):
            file_hashes[pitem['prompt']] = pitem['hash']

    learning_data = collect_learning(root)
    edited_steps = _edited_steps(root, rows, cache=read_cache)
    scenes_mix = _scenes_mix(root, project, active_board, library=library)
    update_dots = _update_dots(root, project, library=library)

    import _sound
    from _undo import entries
    return {
        'bin': [dict(row, key=key) for key, row in entries(root) if row['kind'] != 'archive'],
        'timeline_sound': dict(_sound.read(root), hash=_sound.hash_now(root)),
        'production': production_identity(root),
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
        'slots': slots_data,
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

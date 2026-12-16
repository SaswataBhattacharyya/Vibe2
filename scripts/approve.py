"""Record owner decisions, freeze revisions and rebuild a Vibe2 production."""
import argparse
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import time

from _production import (CLIP, PANEL, POSITIVE, SHEET, STEPS, TAKE, approvals, approved_file, atomic,
                         digest, existing, json_bytes, latest, records, safe, working)
from _schema import (FILE_SCHEMAS, approval_schema, SCHEMAS, Refusal, legacy_example_board, parse_json, require,
                     shotboard_beats, shotboard_profile, validate)
from _changes import TRANSACTION
from _trace_check import check_trace_file
import edit
from audio_post import FINAL, MIX, SETTINGS, check_timeline
from cue_sheet import CUE_SHEET
import route as routes
from _slots import inspect_slots
import _slots_import as slots_import
from build_log import build
from timing import CUT_LIST, TIMING, check_cut_list, check_timing


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


@contextmanager
def lock(root):
    path = safe(root, 'log/.lock')
    path.parent.mkdir(exist_ok=True)
    with path.open('a') as handle:
        deadline = time.monotonic() + 10
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                require(time.monotonic() < deadline, 'approval lock held for 10 seconds')
                time.sleep(0.05)
        yield


def append(root, name, row):
    path = safe(root, f'log/{name}.jsonl')
    prior = path.read_bytes() if path.is_file() else b''
    line = json.dumps(row, sort_keys=True, ensure_ascii=False).encode() + b'\n'
    atomic(path, prior + line)


ROOT_FILE = 'project.json'


def is_example(root):
    direction = safe(root, '01_direction/direction.json')
    if direction.is_file():
        return parse_json(direction.read_text(encoding='utf-8')).get('example') is True
    return False


def scope(step, item):
    if step == '07':
        require(item is None or re.fullmatch(CLIP, item), 'step 07: invalid item')
    elif step in ('09', '10'):
        require(item is not None and re.fullmatch(CLIP + (f'(?:/{TAKE})?' if step == '10' else ''),
                                                   item), f'step {step}: invalid or missing item')
    elif step == '06':
        require(item is None or re.fullmatch(f'(?:{PANEL}|{SHEET})', item), 'step 06: invalid item')
    elif step == '11':
        require(item is None or re.fullmatch(slots_import.EDIT_ID, item), 'step 11: invalid item')
    else:
        require(item is None, f'step {step} has no per-item approvals')


def freeze_file(step, item, kind, name, body):
    path = PurePosixPath(name)
    if step == '01' and name == ROOT_FILE:
        # The production's settings record lives at the root; its revisions go in rev/<NNN>/.
        return PurePosixPath('.'), path, body
    require(path.parts[0] in STEPS[step] and len(path.parts) > 1 and 'rev' not in path.parts,
            f'{name} is outside step {step} working files')
    parent = source = PurePosixPath(path.parts[0])
    if step in ('09', '10') or step == '07' and item:
        clip, _, take = item.partition('/')
        require(len(path.parts) >= 3 and path.parts[1] == clip, f'{name} is outside {clip}')
        parent = source = parent / clip
        if take:
            classification = 'discarded' if kind == 'reject' else 'approved'
            require(len(path.parts) >= 5 and path.parts[2] == classification
                    and path.parts[3] == take, f'{name} is outside {item}')
            source = PurePosixPath(*path.parts[:4])
            parent /= take
    if step == '06':
        if path.parts[0] == '04_bible':
            require(len(path.parts) >= 4 and path.parts[2] == item and
                    (path.name == 'selected.json' or path.suffix.lower() in
                     ('.png', '.jpg', '.jpeg', '.webp')), 'step 06: invalid sheet selection')
        else:
            require(len(path.parts) == 2 and re.fullmatch(PANEL, path.stem) and
                    path.suffix == '.png' and (item is None or item == path.stem),
                    'step 06 only approves storyboard panel images or selections')
            parent /= item or 'panels'
    if step == '06' and item and re.fullmatch(SHEET, item):
        parent = source = PurePosixPath(*path.parts[:3])
    if step == '11' and item and re.fullmatch(slots_import.EDIT_ID, item):
        require(len(path.parts) >= 4 and path.parts[1] == 'edits' and path.parts[2] == item,
                f'{name} is outside edit {item}')
        parent = source = PurePosixPath('11_edit', 'edits', item)
    suffix = path.relative_to(source)
    require(suffix.parts, f'{name} must name a file')
    return parent, suffix, body


def freeze(root, entries, revision):
    groups = defaultdict(dict)
    for parent, suffix, content in entries:
        groups[parent][suffix] = content
    outputs = []
    for parent, files in sorted(groups.items()):
        target = safe(root, parent / 'rev' / revision)
        if target.exists():
            actual = {PurePosixPath(path.relative_to(target).as_posix()): path
                      for path in target.rglob('*') if path.is_file() or path.is_symlink()}
            require(actual.keys() == files.keys() and all(
                not actual[name].is_symlink() and actual[name].read_bytes() == body
                for name, body in files.items()), f'frozen revision already exists: {parent}/rev/{revision}')
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.vibe2-', dir=target.parent) as temp:
                staging = Path(temp) / revision
                for suffix, body in files.items():
                    path = staging / suffix
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(body)
                staging.rename(target)
        for suffix, body in files.items():
            outputs.append({'path': (target / suffix).relative_to(root).as_posix(),
                            'sha256': digest(body)})
    return sorted(outputs, key=lambda row: row['path'])


def open_questions(rows):
    pending = {}
    for row in rows:
        if row['kind'] in ('question', 'approve', 'select', 'reopen', 'reject'):
            pending.pop(row['step'], None)
        if row['kind'] == 'question':
            pending[row['step']] = row['question']
    return pending


def ask(root, args, rows, jobs):
    row = {'kind': 'question', 'step': args.step, 'question': args.question,
           'host': args.host, 'model': args.model, 'time': timestamp()}
    if is_example(root) or any(entry.get('example') for entry in rows + jobs):
        row['example'] = True
    validate(row, 'approval_line')
    append(root, 'approvals', row)
    rebuild(root, rows + [row], jobs)
    return row


DELIVERABLES = {'11': (edit.LOCKED_CUT, CUE_SHEET), '12': (FINAL, MIX, SETTINGS)}


def check_deliverables(step, files):
    for name in DELIVERABLES.get(step, ()):
        require(name in files, f'step {step} approval requires {name}')


def production_slug(root):
    """A production's name before step 01: its project.json slug, so renaming the folder keeps it."""
    path = safe(root, 'project.json')
    if path.is_file() and not path.is_symlink():
        slug = parse_json(path.read_text(encoding='utf-8')).get('slug')
        if isinstance(slug, str) and slug:
            return slug
    return root.name


def rebuild(root, rows, jobs):
    current = latest(rows)
    stale = []
    # First, every approval's frozen files: one that is missing or changed makes the approval stale,
    # and nothing below reads it, so the state is always rebuilt and saved.
    altered = set()
    approved = approvals(rows)
    for key, row in approved.items():
        for file in row['outputs']:
            path = safe(root, file['path'])
            if not path.is_file() or digest(path.read_bytes()) != file['sha256']:
                altered.add(key)
                stale.append({'path': file['path'], 'reason': 'frozen file is missing or was changed after approval'})
    route_data = routes.read(root)
    # Historical takes remain visible, but only the selected take can gate a new cut.
    invalid_edit = False
    try:
        selected = edit.selected_takes(root, approved)
    except (OSError, ValueError) as error:
        # An unfinished working edit must not prevent rebuilding the approval log.
        selected = {}
        invalid_edit = True
        stale.append({'path': edit.EDIT, 'reason': str(error)})
    chosen = {f'{clip}/{take}' for clip, take in selected.items()}
    for key, row in approved.items():
        step, item = key
        if key in altered:
            continue
        outputs = {working(entry['path']): entry['path'] for entry in row['outputs']}
        path = row['outputs'][0]['path']
        try:
            if step != '11' or not item:
                check_deliverables(step, outputs)
            if step == '10' and item and '/' in item:
                clip, take = item.split('/')
                prefix = f'10_takes/{clip}/approved/{take}'
                request = outputs.get(prefix + '/request.json')
                require(request and prefix + '/take.mp4' in outputs, f'{item} requires request.json and take.mp4')
                path = request
                edit.check_request(parse_json(existing(root, path).read_text(encoding='utf-8')), clip, take, route_data)
            if step == '12':
                check_timeline(root, parse_json(existing(root, outputs[SETTINGS]).read_text()))
            if step == '07':
                for name, path in outputs.items():
                    if PurePosixPath(name).name == 'refs_direct.json':
                        check_direct(item, name, parse_json(existing(root, path).read_text(encoding='utf-8')))
        except Refusal as error:
            altered.add(key)
            stale.append({'path': path, 'reason': str(error)})
    active = {key: row for key, row in approved.items() if key not in altered}
    # Never let an earlier locked cut or film silently carry over to a different selection.
    take_paths = {out['path'] for (step, item), row in active.items() if step == '10' and item in chosen
                  for out in row['outputs'] if out['path'].endswith('/take.mp4')}
    import_order = slots_import.clip_order(root, active)
    used_edits = ({doc['id'] for doc, status in slots_import.timeline_edits(root, active, import_order['order'])
                   if status == 'approved'} if import_order['mode'] == 'import' else set())
    for step in ('11', '12'):
        row = active.get((step, None))
        if row:
            cited = {entry['path'] for entry in row['inputs'] if entry['path'].startswith('10_takes/')
                     and entry['path'].endswith('/take.mp4')}
            edits = {out['path'] for (num, item), decision in active.items() if num == '11' and item in used_edits
                     for out in decision['outputs']}
            prior_edits = {out['path'] for out in row['inputs'] if out['path'].startswith('11_edit/edits/')}
            if prior_edits != edits or cited != take_paths or (step == '12' and ('11', None) not in active):
                del active[step, None]
                stale.append({'path': row['outputs'][0]['path'], 'reason': 'approved edit inputs changed'})
    report, expected_slots = inspect_slots(root, active)
    slots = [{'step': step, 'path': path}
             for step, issues in report.items() for path in issues['empty']]
    approved_slots = {(step, working(file['path'])) for (step, _), row in active.items()
                      if step in ('06', '09') for file in row['outputs']}
    incomplete = {step for step, _ in expected_slots - approved_slots}
    steps = {step: {'status': 'not_started', 'revision': None} for step in STEPS}
    active_outputs = {file['path']: file['sha256'] for row in active.values()
                      for file in row['outputs']}
    for key, row in current.items():
        step, item = key
        revisions = [entry['revision'] for entry in rows if entry['kind'] in POSITIVE
                     and (entry['step'], entry['item']) == key]
        status = 'open'
        if row['kind'] in POSITIVE:
            status = 'approved' if key in active else 'stale'
            if status == 'stale':
                for entry in row['inputs']:
                    if active_outputs.get(entry['path']) != entry['sha256']:
                        stale.append({'path': entry['path'],
                                      'reason': f'{step} {item or "step"} cites a superseded or reopened input'})
        value = {'status': status, 'revision': max(revisions, default=None),
                 'latest_revision': row['revision']}
        if item is None:
            steps[step].update(value)
        else:
            steps[step].setdefault('items', {})[item] = value
    order_info = slots_import.clip_order(root, active)
    expected_clips = set(order_info['order'])
    if order_info['mode'] == 'import':
        for num in ('01', '02', '03', '04', '05', '06'):
            if steps[num]['status'] == 'not_started':
                steps[num] = {'status': 'skipped', 'revision': None, 'reason': 'imported'}
        alone = set()
        for ed, status in slots_import.timeline_edits(root, active, order_info['order']):
            eid = ed['id']
            if status == 'approved' and ed['alone']:
                alone.update(ed['covers'])
            if status == 'stale':
                steps['11'].setdefault('items', {})[eid] = {
                    **steps['11'].get('items', {}).get(eid, {'revision': current[('11', eid)]['revision']}),
                    'status': 'stale',
                }
                stale.append({'path': ed['file'], 'reason': f'edit {eid} is stale after covered slots changed'})

        expected_clips -= alone
        if alone and not expected_clips and steps['10']['status'] == 'not_started':
            steps['10']['status'] = 'skipped'

    # Route requirements: Blender clips need step 08 and an approved first frame (09); every clip
    # needs an approved take (10). Step 08 is skipped when no clip uses the Blender guide.
    rejected_without_fallback = any(
        step == '10' and item and row['kind'] in ('discard', 'reject')
        and item.partition('/')[0] in expected_clips - selected.keys()
        and any(prior['kind'] in POSITIVE and prior['step'] == '10' and prior.get('item') == item
                for prior in rows)
        for (step, item), row in current.items())
    blender_clips = {clip for clip in expected_clips if routes.for_clip(route_data, clip) == 'blender'}
    # A direct clip needs a generated first frame only when its approved refs_direct.json uses one.
    first_frame_clips = set(blender_clips)
    for (step, item), row in active.items():
        if step == '07' and item in expected_clips - blender_clips:
            for output in row['outputs']:
                if PurePosixPath(output['path']).name == 'refs_direct.json':
                    refs = parse_json(existing(root, output['path']).read_text(encoding='utf-8'))
                    if any(ref['file'].startswith(f'09_first_frames/{item}/') for ref in refs['references']):
                        first_frame_clips.add(item)
    for step, value in steps.items():
        items = value.get('items', {})
        if step == '10':
            items = {item: value for item, value in items.items() if '/' not in item or item in chosen}
        statuses = {entry['status'] for entry in items.values()}
        if step == '10' and invalid_edit:
            statuses.add('stale')
        if step == '10' and chosen - items.keys():
            statuses.add('open')
        revisions = [entry['revision'] for entry in items.values() if entry['revision']]
        if revisions and step != '11':
            value['revision'] = max(filter(None, [value['revision'], *revisions]))
        expected = {'09': first_frame_clips, '10': expected_clips}.get(step, set())
        covered = {item.partition('/')[0] for item, entry in items.items()
                   if step != '10' or ('/' in item and entry['status'] == 'approved')}
        if step == '09':
            # Only an approved first_frame.png covers a clip; a prompt or notes file does not.
            covered = {item for item in items if ('09', item) in active and any(
                working(file['path']) == f'09_first_frames/{item}/first_frame.png'
                for file in active[('09', item)]['outputs'])}
        if step == '11' and rejected_without_fallback and value['status'] != 'approved':
            value['status'] = 'open'
        if step == '11':
            statuses.clear()
        if 'stale' in statuses or value['status'] == 'stale':
            value['status'] = 'stale'
        elif 'open' in statuses or step in incomplete or (
                items and not expected <= covered):
            value['status'] = 'open'
        elif statuses == {'approved'} and value['status'] != 'open' and step != '11':
            value['status'] = 'approved'
        if step == '08' and order_info['order'] and not blender_clips and value['status'] == 'not_started':
            value['status'] = 'skipped'
        if step == '09' and order_info['order'] and not first_frame_clips and value['status'] == 'not_started':
            value['status'] = 'skipped'
        if step == '09' and first_frame_clips and not first_frame_clips <= covered and value['status'] == 'approved':
            value['status'] = 'open'

    pending = {job['job_id']: job for job in jobs}
    moment = max((row['time'] for row in rows + jobs),
                 key=lambda value: datetime.fromisoformat(value.replace('Z', '+00:00')),
                 default=None)
    state = {
        'production': production_slug(root), 'rebuilt_at': moment, 'steps': steps,
        'next_step': next((step for step, item in steps.items()
                           if item['status'] not in ('approved', 'skipped')), None),
        'open_question': next(reversed(open_questions(rows).values()), None), 'empty_slots': slots,
        'pending_jobs': sorted((job for job in pending.values()
                                if job['status'] in ('submitted', 'running')),
                               key=lambda job: job['job_id']),
        'stale': sorted(stale, key=lambda entry: (entry['path'], entry['reason'])),
    }
    if any(row.get('example') for row in rows + jobs) or (not current and is_example(root)):
        state['example'] = True
    for (step, _), row in active.items():
        if step == '01':
            for output in row['outputs']:
                if PurePosixPath(output['path']).name == 'direction.json':
                    direction = parse_json(existing(root, output['path']).read_text(encoding='utf-8'))
                    state['production'] = direction['production']
    validate(state, 'state')
    atomic(safe(root, 'state.json'), json_bytes(state))
    try:
        build(root)
    except Refusal as error:
        # state.json is already honest (the broken approval is stale); a view that cannot render
        # around a missing frozen file must not hide that.
        return {'rebuilt': True, 'next_step': state['next_step'], 'views_not_rebuilt': str(error)}
    return {'rebuilt': True, 'next_step': state['next_step']}


def prior_from_state(root, step, item):
    path = safe(root, 'state.json')
    if not path.is_file():
        return '000'
    entry = parse_json(path.read_text(encoding='utf-8'))['steps'][step]
    if item is not None:
        entry = entry.get('items', {}).get(item, {})
    return entry.get('latest_revision') or entry.get('revision') or '000'


def check_prior(current, expected):
    found = current['revision'] if current else '000'
    if found != expected:
        details = f" at {current['time']} in {current['host']}: {current['owner_note']}" if current else ''
        raise Refusal(f'stale decision, expected {expected}, latest revision {found}{details}')
    require(int(found) < 999, 'revision limit reached')
    return f'{int(found) + 1:03d}'


def select(root, args, moment, example):
    folders = {'CHR': 'character', 'PRP': 'prop', 'SET': 'location'}
    require(re.fullmatch(SHEET, args.sheet), 'invalid sheet ID')
    folder = PurePosixPath('04_bible', folders[args.sheet.split('_')[0]], args.sheet)
    existing(root, folder / 'prompt.md')
    path = existing(root, args.file)
    relative = PurePosixPath(path.relative_to(root).as_posix())
    require(relative.parent in (folder, folder / 'candidates') and
            path.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'), 'file is outside the sheet image slots')
    image = path.read_bytes()
    selected = {'sheet': args.sheet, 'file': relative.as_posix(), 'sha256': digest(image),
                'selected_at': moment, 'owner_note': args.owner_note}
    if example:
        selected['example'] = True
    validate(selected, 'selected')
    return {folder / 'selected.json': json_bytes(selected), relative: image}


def reject(root, args):
    require(args.step == '10' and re.fullmatch(f'{CLIP}/{TAKE}', args.item),
            'reject requires step 10 and a clip/take item')
    clip, take = args.item.split('/')
    folder = PurePosixPath('10_takes', clip, 'discarded', take)
    require(PurePosixPath(args.reason) == folder / 'reason.md', 'invalid discarded reason path')
    files = {folder / name: existing(root, folder / name).read_bytes()
             for name in ('reason.md', 'h3.prompt.txt', 'seed.txt')}
    for path in safe(root, folder).iterdir():
        if path.suffix.lower() in ('.mp4', '.webm', '.mov'):
            relative = path.relative_to(root).as_posix()
            files[PurePosixPath(relative)] = existing(root, relative).read_bytes()
    return files


def decision_inputs(root, step, entries, rows):
    active = approvals(rows)
    if step == '10' and slots_import.is_import_mode(root):
        # Imported footage is independent of its position in the slot order.
        active = {key: value for key, value in active.items() if key != ('07', None)}
    selected = edit.selected_takes(root, active) if step in ('11', '12') else {}
    chosen = {f'{clip}/{take}' for clip, take in selected.items()}
    files = [out for (number, item), row in active.items() if number < step
             if number != '10' or '/' not in item or item in chosen
             for out in row['outputs']]
    if step == '11' and any(str(name).startswith('11_edit/edits/') for name in entries):
        files = [entry for entry in files if not entry['path'].startswith(('10_takes/', '07_clips/rev/'))]
    if step in ('11', '12') and slots_import.is_import_mode(root):
        order = slots_import.clip_order(root, active)['order']
        used = {doc['id'] for doc, status in slots_import.timeline_edits(root, active, order)
                if status == 'approved'}
        if step == '11' and edit.LOCKED_CUT in entries:
            files.extend(out for (num, item), row in active.items() if num == '11' and item in used
                         for out in row['outputs'])
        elif step == '12':
            files = [out for out in files if not out['path'].startswith('11_edit/edits/')
                     or out['path'].split('/')[2] in used]
    panels = {PurePosixPath(name).stem for name in entries if str(name).startswith('05_storyboard/')}
    if step == '06' and panels:
        prompts = {PurePosixPath(working(out['path'])).name: out['path']
                   for out in files if out['path'].startswith('05_storyboard/rev/')
                   and PurePosixPath(out['path']).name.endswith('.prompt.md')}
        cited = set()
        for panel in panels:
            prompt = prompts.get(panel + '.prompt.md')
            if prompt:
                content = existing(root, prompt).read_text(encoding='utf-8')
                citation = re.search(r'^\*\*Cites:\*\*([^\n]*)', content, re.MULTILINE)
                cited.update(re.findall(rf'\b{SHEET}\b', citation[1] if citation else content))
        files.extend(out for (number, sheet), row in active.items()
                     if number == '06' and sheet in cited and row['kind'] == 'select'
                     for out in row['outputs'])
    return sorted(files, key=lambda out: out['path'])


def validate_shotboard(root, rows, board):
    active = approvals(rows)
    direction_path = approved_file(root, active, '01', '01_direction/direction.json')
    require(direction_path is not None, 'shotboard: needs an approved direction')
    direction = parse_json(direction_path.read_text(encoding='utf-8'))
    if not legacy_example_board(board):
        from _library import production_profile
        shotboard_profile(board, production_profile(root, direction))
    brief = approved_file(root, active, '01', '00_brief/brief.md')
    require(brief is not None, 'shotboard: needs an approved brief')
    shotboard_beats(board, brief.read_text(encoding='utf-8'), direction.get('scope_beats'))
    check_beat_genres(root, board)


def check_beat_genres(root, board):
    """Each beat's genre must be one of the genres mixed into that beat's scene (project.json)."""
    genres = board.get('beat_genres', {})
    if not genres:
        return
    path = safe(root, 'project.json')
    require(path.is_file(), 'beat_genres needs a project.json with genre mixes')
    project = parse_json(path.read_text(encoding='utf-8'))
    require(project.get('preset_format') == 'library-1', 'beat_genres needs a library-1 production')
    scenes = {shot['id']: shot['scene'] for shot in board['shots']}
    for beat, genre in genres.items():
        for scene in sorted({scenes[shot] for shot in board['beat_map'].get(beat, [])}):
            mix = project.get('scenes', {}).get(scene, {}).get('genre_mix', project['default_genre_mix'])
            require(mix.get(genre, 0) > 0, f'beat_genres: {beat} is {genre}, which is not in the {scene} mix '
                    f'({", ".join(sorted(mix))})')


def check_traces(root, entries):
    """A prompt and its trace are approved together, and the trace must describe these exact bytes."""
    for name, body in entries.items():
        if name.endswith('.trace.json'):
            prompt = name.removesuffix('.trace.json')
            require(prompt in entries, f'{name} is approved only together with {prompt}')
            check_trace_file(root, prompt, entries[prompt], body)
        elif safe(root, name + '.trace.json').is_file():
            require(name + '.trace.json' in entries, f'{name} has a trace: approve {name}.trace.json with it')


def require_earlier_steps(root, step):
    """The locked cut and the final film need every earlier step approved, or skipped by the route."""
    path = safe(root, 'state.json')
    require(path.is_file(), 'no state.json: run approve.py rebuild')
    state = parse_json(path.read_text(encoding='utf-8'))
    gaps = [f"{number} {entry['status']}" for number, entry in state['steps'].items()
            if number < step and entry['status'] not in ('approved', 'skipped')]
    slots = [slot['path'] for slot in state.get('empty_slots', []) if slot['step'] < step]
    require(not gaps and not slots, f'step {step} needs every earlier step finished: ' +
            ', '.join(gaps + [f'empty {path}' for path in slots]))


def clear_settings_stale(root, args):
    if args.command in POSITIVE:
        from settings import clear_stale
        clear_stale(root, args.step, args.item, who={'host': args.host, 'model': args.model})


def check_direct(item, name, data):
    require(item == data['clip'] and name == f'07_clips/{item}/refs_direct.json',
            'refs_direct.json requires a matching step 07 clip item')
    for ref in data['references']:
        if ref['file'].startswith('09_first_frames/'):
            require(ref['file'] == f'09_first_frames/{item}/first_frame.png',
                    'refs_direct.json must use the approved clip’s first_frame.png')


def decision(root, args, rows, jobs, expected, *, settings_transaction=False):
    # An interrupted settings change must finish (settings.py recover) before any other decision, so
    # its reopen entries are never confused with an owner's own decision.
    require(settings_transaction or not safe(root, TRANSACTION).exists(),
            'a settings change was interrupted: run settings.py recover first')
    key = (args.step, args.item)
    current = latest(rows).get(key)
    entries = {}
    example = is_example(root) or any(row.get('example') for row in rows + jobs)
    moment = timestamp()
    is_edit_item = (args.step == '11' and args.item is not None)
    if args.command == 'approve' and args.step in ('11', '12') and not is_edit_item:
        rebuild(root, rows, jobs)  # prerequisites from the log and route as they are now, under the lock
        require_earlier_steps(root, args.step)
    if args.command == 'approve':
        for name in args.files:
            path = existing(root, name)
            relative = path.relative_to(root).as_posix()
            body = path.read_bytes()
            if path.suffix == '.json':
                if is_edit_item and relative == f'11_edit/edits/{args.item}/edit.json':
                    schema = 'edit_clip'
                else:
                    schema = approval_schema(path.name)
                require(schema is not None, f'no approval schema for {relative}')
                require(path.name != 'project.json' or (args.step == '01' and relative == 'project.json'),
                        'project.json is approved with step 01, at the production root')
                data = parse_json(body.decode())
                if args.step == '07' and relative == TIMING:
                    check_timing(root, approvals(rows), data)
                elif args.step == '08' and relative == CUT_LIST:
                    check_cut_list(root, approvals(rows), data)
                else:
                    validate(data, schema)
                if args.step == '03' and path.name == 'shotboard.json':
                    validate_shotboard(root, rows, data)
                if path.name == 'refs_direct.json':
                    check_direct(args.item, relative, data)
                example |= data.get('example') is True
            entries[relative] = body
        if args.step == '10' and '/' in args.item:
            clip, take = args.item.split('/')
            prefix = f'10_takes/{clip}/approved/{take}'
            request = entries.get(prefix + '/request.json')
            require(request and prefix + '/take.mp4' in entries, f'{args.item} requires request.json and take.mp4')
            edit.check_request(parse_json(request.decode()), clip, take, routes.read(root))
        if is_edit_item:
            base = f'11_edit/edits/{args.item}'
            require(set(entries) == {base + '/edit.json', base + '/edit.mp4'}, 'edit needs metadata and video')
            doc = parse_json(entries[base + '/edit.json'].decode())
            order = slots_import.clip_order(root)['order']
            selected = edit.selected_takes(root, approvals(rows))
            require(doc['id'] == args.item and doc['file'] == base + '/edit.mp4'
                    and slots_import._contiguous_in_order(doc['covers'], order)
                    and doc.get('cover_takes') == {cid: selected.get(cid) for cid in doc['covers']}
                    and doc.get('alone') == any(cid not in selected for cid in doc['covers']),
                    'edit coverage does not match the current slots')
        if not is_edit_item:
            check_deliverables(args.step, entries)
            if args.step == '11':
                edit.check_cut_takes(root, parse_json(entries[CUE_SHEET].decode()))
            if args.step == '12':
                check_timeline(root, parse_json(entries[SETTINGS].decode()))
        check_traces(root, entries)
        if args.item is None:
            if args.step == '07':
                required = slots_import.SLOTS_FILE if slots_import.is_import_mode(root) else TIMING
            elif args.step == '08':
                required = CUT_LIST
            else:
                required = None
        else:
            required = None
        if required:
            require(required in entries, f'step {args.step} approval requires {required}')
    elif args.command == 'select':
        entries = select(root, args, moment, example)
    elif args.command == 'reject':
        entries = reject(root, args)
    prepared = [freeze_file(*key, args.command, name, body) for name, body in entries.items()]
    revision = check_prior(current, expected)
    inputs = decision_inputs(root, args.step, entries, rows)
    same_inputs = current is not None and inputs == sorted(current['inputs'], key=lambda out: out['path'])
    if args.command == 'approve' and same_inputs and current['kind'] == 'approve':
        old = {(working(file['path']), file['sha256']) for file in current['outputs']}
        if old == {(name, digest(body)) for name, body in entries.items()}:
            clear_settings_stale(root, args)
            rebuild(root, rows, jobs)
            return {'unchanged': True, 'revision': current['revision']}
    if args.command == 'select' and same_inputs and current['kind'] == 'select':
        old = {(working(file['path']), file['sha256']) for file in current['outputs']
               if PurePosixPath(file['path']).name != 'selected.json'}
        if old == {(str(name), digest(body)) for name, body in entries.items()
                   if name.name != 'selected.json'}:
            clear_settings_stale(root, args)
            rebuild(root, rows, jobs)
            return {'unchanged': True, 'revision': current['revision']}
    if args.command == 'reopen':
        require(current is not None and current['kind'] in POSITIVE, 'no approved item to reopen')
    if args.command == 'select':
        # A retry after freezing must reuse the original selection timestamp.
        for parent, suffix, _ in prepared:
            if suffix.name == 'selected.json':
                old = safe(root, parent / 'rev' / revision / suffix)
                if old.is_file():
                    saved = parse_json(old.read_text(encoding='utf-8'))
                    if saved['owner_note'] == args.owner_note:
                        moment = saved['selected_at']
                        entries = select(root, args, moment, example)
                        prepared = [freeze_file(*key, args.command, name, body) for name, body in entries.items()]
                break
    row = {'kind': args.command, 'step': args.step, 'item': args.item, 'revision': revision,
           'prior_revision': current['revision'] if current else None, 'time': moment,
           'host': args.host, 'model': args.model, 'owner_note': args.owner_note,
           'inputs': inputs, 'outputs': freeze(root, prepared, revision)}
    if example:
        row['example'] = True
    validate(row, 'approval_line')
    append(root, 'approvals', row)
    if args.command == 'select':
        refresh_selections(root, rows + [row])
    clear_settings_stale(root, args)
    rebuild(root, rows + [row], jobs)
    return row


def refresh_selections(root, rows):
    for row in latest(rows).values():
        if row['kind'] == 'select':
            for output in row['outputs']:
                if PurePosixPath(output['path']).name == 'selected.json':
                    source = existing(root, output['path'])
                    dest = safe(root, working(output['path']))
                    if not dest.exists() or dest.read_bytes() != source.read_bytes():
                        atomic(dest, source.read_bytes())


def job(root, args, rows, jobs):
    prior = next((row for row in reversed(jobs) if row['job_id'] == args.job_id), None)
    example = is_example(root) or any(row.get('example') for row in rows + jobs)
    request = args.request or (prior and prior['request'])
    if prior:
        require((args.item, args.provider) == (prior['item'], prior['provider']),
                'job ID belongs to another item or provider')
    require(request, 'first job record requires --request')
    request = existing(root, request).relative_to(root).as_posix()
    row = {'item': args.item, 'provider': args.provider, 'job_id': args.job_id, 'status': args.status,
           'request': request, 'seed': args.seed if args.seed is not None else prior and prior['seed'],
           'time': timestamp()}
    if example:
        row['example'] = True
    validate(row, 'job_line')
    append(root, 'jobs', row)
    rebuild(root, rows, jobs + [row])
    return row


class DecisionParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(report_error(message, 2))


def parser():
    host_choices = parse_json((SCHEMAS / 'approval_line.schema.json').read_text())['$defs']['host']['enum']
    cli = DecisionParser(description=__doc__)
    cli.add_argument('production', type=Path)
    commands = cli.add_subparsers(dest='command', required=True)
    for name in ('approve', 'select', 'reject', 'reopen', 'job', 'ask', 'rebuild'):
        command = commands.add_parser(name)
        if name in ('approve', 'reject', 'reopen'):
            command.add_argument('--step', required=True, choices=STEPS)
            command.add_argument('--item', required=name == 'reject')
        if name in ('approve', 'select', 'reject', 'reopen'):
            command.add_argument('--expect-prior', metavar='NNN')
            command.add_argument('--owner-note', required=True)
        if name == 'ask':
            command.add_argument('--step', required=True, choices=STEPS)
            command.add_argument('--question', required=True)
        if name not in ('job', 'rebuild'):
            # Studio records its own decisions in-process; a command line can never claim it.
            command.add_argument('--host', required=True, choices=[h for h in host_choices if h != 'studio'])
            command.add_argument('--model', required=True)
        if name == 'approve':
            command.add_argument('--files', nargs='+', required=True)
        if name == 'select':
            command.add_argument('--sheet', required=True)
            command.add_argument('--file', required=True)
        if name == 'reject':
            command.add_argument('--reason', required=True)
        if name == 'job':
            for arg in ('item', 'provider', 'job-id', 'status'):
                command.add_argument('--' + arg, required=True)
            command.add_argument('--request')
            command.add_argument('--seed', type=int)
    return cli


def main():
    args = parser().parse_args()
    try:
        if hasattr(args, 'model'):
            require(args.model.strip(), 'model must not be empty')
        root = args.production.resolve()
        require(root.is_dir(), 'production directory does not exist')
        if args.command == 'select':
            args.step, args.item = '06', args.sheet
        expected = None
        if args.command in ('approve', 'select', 'reject', 'reopen'):
            scope(args.step, args.item)
            if args.expect_prior is not None:
                require(re.fullmatch(r'[0-9]{3}', args.expect_prior), 'invalid expected revision')
            expected = args.expect_prior or prior_from_state(root, args.step, args.item)
        with lock(root):
            rows = records(root, 'approvals')
            jobs = records(root, 'jobs')
            refresh_selections(root, rows)
            if args.command == 'rebuild':
                result = rebuild(root, rows, jobs)
            elif args.command == 'job':
                result = job(root, args, rows, jobs)
            elif args.command == 'ask':
                result = ask(root, args, rows, jobs)
            else:
                result = decision(root, args, rows, jobs, expected)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (Refusal, json.JSONDecodeError) as error:
        return report_error(error, 2)
    except (OSError, UnicodeError, TypeError, KeyError, ValueError) as error:
        return report_error(error, 1)


def report_error(error, code):
    message = ' '.join(str(error).splitlines())
    print(message, file=sys.stderr)
    print(json.dumps({'error': message, 'exit_code': code}))
    return code


if __name__ == '__main__':
    sys.exit(main())

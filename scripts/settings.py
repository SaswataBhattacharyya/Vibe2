"""Inspect, pin and change production presets with an approved-work preview."""
import argparse
from copy import deepcopy
import difflib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

import _library as lib
from _changes import current_hash, timestamp, write_file
from _production import atomic, json_bytes, records, safe, latest
from _schema import Refusal, require, validate
from trace import approved_traces

STALE = 'settings/stale.json'
PROJECT = 'project.json'
DIRECTION = '01_direction/direction.json'


def list_presets(root=None, *, library=None):
    project = lib.project(Path(root).resolve()) if root is not None else {}
    pinned = project.get('pinned', {})
    versioned = {}
    for preset in lib.catalog(library):
        kind, id_, version = (preset[key] for key in ('kind', 'id', 'version'))
        versioned.setdefault((kind, id_), []).append(version)
    rows = []
    for (kind, id_), versions in versioned.items():
        versions.sort(key=lambda value: tuple(map(int, value.split('.'))), reverse=True)
        active = ([project.get('models', {}).get(id_)] if kind == 'model' else
                  [pinned[kind]['version']] if kind in pinned and pinned[kind]['id'] == id_ else [])
        if kind == 'genre':
            active.extend(item['version'] for item in project.get('genres_available', []) if item['id'] == id_)
        active = sorted(set(filter(None, active)))
        rows.append({'kind': kind, 'id': id_, 'versions': versions, 'pinned': active,
                     'update_available': bool(active and versions[0] not in active)})
    return rows


def show(kind, spec, *, resolved=False, library=None):
    choice = lib.choice(kind, spec, library)
    fields, sources, parents = lib.flatten(kind, choice['id'], choice['version'], library=library)
    value = {'preset': parents[-1], 'parents': [lib.label(preset) for preset in parents[:-1]]}
    if resolved:
        label = lib.label(parents[-1])
        value.update(resolved=fields, fields={path: {
            'source': source, 'change': 'changed' if source == label or
            isinstance(source, list) and label in source else 'inherited'}
            for path, source in sources.items()})
    return value


def fork(kind, source, name, intent='', *, who=None, library=None):
    library = (library or lib.LIBRARY).resolve()
    id_ = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    require(id_ != 'normal', 'fork first with a name other than Normal')
    parent = lib.choice(kind, source, library)
    lib.chain(kind, parent['id'], parent['version'], library=library)
    require(not lib.directory(kind, id_, '1.0.0', library=library).parent.exists(), f'preset already exists: {id_}')
    who = who or {'host': 'other', 'model': 'settings.py'}
    preset = {'kind': kind, 'id': id_, 'version': '1.0.0', 'name': name, 'intent': intent,
              'parent': parent, 'fields': {}, 'evidence': [], 'created': timestamp(),
              'created_by': who, 'learned_from': []}
    lib.validate_preset(preset)
    dest = lib.directory(kind, id_, '1.0.0', library=library)
    with safe(library, 'log.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        require(not dest.parent.exists(), f'preset already exists: {id_}')
        with tempfile.TemporaryDirectory(dir=dest.parent.parent, prefix='.fork-') as temp:
            stage = Path(temp) / id_
            atomic(stage / '1.0.0/preset.json', json_bytes(preset))
            atomic(stage / '1.0.0/rules.md', f'# {name}\n\n{intent}\n'.encode())
            atomic(stage / '1.0.0/changelog.md',
                   f'## 1.0.0 · {timestamp()[:10]} · {who["host"]}\n\nForked from {source}.\n'.encode())
            stage.rename(dest.parent)
        with safe(library, 'log.jsonl').open('a', encoding='utf-8') as log:
            log.write(json.dumps({'kind': 'fork', 'target': lib.label(preset), 'parent': parent,
                                  'who': who, 'time': timestamp()}) + '\n')
            log.flush()
            os.fsync(log.fileno())
    return preset


def library_project(slug, name, choices=None, *, library=None):
    picks = {kind: lib.choice(kind, (choices or {}).get(kind, 'normal'), library) for kind in lib.KINDS}
    genres = {row['id'] for row in lib.catalog(library) if row['kind'] == 'genre'}
    doc = {'name': name, 'slug': slug, 'created': timestamp()[:10], 'preset_format': 'library-1',
           'pinned': picks, 'genres_available': [picks['genre'] if name_ == picks['genre']['id'] else
               lib.choice('genre', name_, library) for name_ in sorted(genres)],
           'default_genre_mix': {picks['genre']['id']: 100}, 'scenes': {},
           'models': {name_: lib.newest('model', name_, library) for name_ in lib.MODELS}}
    validate(doc, 'project')
    return doc


def all_pins(doc):
    for kind in ('type', 'style', 'look'):
        item = doc['pinned'][kind]
        yield kind, item['id'], item['version']
    for item in doc['genres_available']:
        yield 'genre', item['id'], item['version']
    for target, version in doc['models'].items():
        yield 'model', target, version


def pin(root, kind, spec, *, library=None):
    choice = lib.choice(kind, spec, library)
    return lib.pin(root, kind, choice['id'], choice['version'], library=library)


def parse_mix(text):
    try:
        parts = [part.split('=', 1) for part in text.split(',')]
        mix = {name: int(value) for name, value in parts}
    except ValueError as error:
        raise Refusal('expected a mix like suspense=60,comedy=40') from error
    require(len(parts) == len(mix), 'duplicate genre in mix')
    lib.validate_mix(mix)
    return mix


def proposed(old, *, kind=None, to=None, scene=None, mix=None, lead_tie_break=None,
             upgrade=False, library=None):
    if upgrade:
        require(old['preset_format'] == 'profiles-0' and kind is None and scene is None,
                'upgrade applies to a legacy production')
        return library_project(old['slug'], old['name'], library=library) | {'created': old['created']}
    require(old['preset_format'] == 'library-1', 'upgrade the legacy production before changing its library settings')
    require((scene is not None) != (kind is not None), 'choose a preset or a scene mix')
    new = deepcopy(old)
    if scene is not None:
        require(re.fullmatch(lib.SCENE, scene), 'invalid scene ID')
        lib.validate_mix(mix)
        new['scenes'][scene] = {'genre_mix': mix, 'lead_tie_break': lead_tie_break}
        return new
    require(kind in lib.FOLDERS and to, 'specify a target preset')
    item = lib.choice(kind, to, library)
    if kind == 'model':
        new['models'][item['id']] = item['version']
        return new
    new['pinned'][kind] = item
    if kind == 'genre':
        new['default_genre_mix'] = {item['id']: 100}
        new['genres_available'] = sorted([row for row in new['genres_available'] if row['id'] != item['id']]
                                        + [item], key=lambda row: row['id'])
    return new


def scene_ids(root, scene):
    data = lib.board(root)
    shots = [shot for shot in data.get('shots', []) if shot['scene'] == scene]
    ids = {shot['id'] for shot in shots}
    for shot in shots:
        ids.update(shot.get('panels', []))
    for clip in data.get('clip_plan', []):
        if ids.intersection(clip['shots']):
            ids.add(clip['clip'])
    return ids


def touches(root, row, ids):
    if row['item'] is not None:
        return row['item'].partition('/')[0] in ids
    if row['step'] in ('02', '03', '07', '08', '11', '12'):
        return bool(ids)
    return any(ids.intersection(part.split('.')[0] for part in Path(entry['path']).parts)
               for entry in row['outputs'])


def _impact(root, old, new, *, kind=None, to=None, scene=None, library=None):
    existing = set(all_pins(old)) if old['preset_format'] == 'library-1' else set()
    preview = sorted(set(all_pins(new)) - existing)
    previous, old_sources, old_info = lib.resolve(root, scene, document=old)
    current, new_sources, info = lib.resolve(root, scene, document=new, preview=preview, library=library)
    left, right = dict(lib.leaves(previous)), dict(lib.leaves(current))
    missing = object()
    changed = sorted(key for key in left.keys() | right.keys() if left.get(key, missing) != right.get(key, missing))
    table = lib.ownership()
    steps = {step for path in changed for decision in lib.decisions(path, table) for step in decision['feeds_steps']}
    if old['preset_format'] != new['preset_format']:
        steps.add('01')
    model = None
    if kind == 'model':
        model = to.split('@')[0]
        if old['models'][model] != new['models'][model]:
            steps.update(table['model_rules'][model]['feeds_steps'])
    if scene and old_info.get('lead') != info.get('lead'):
        steps.add('02')
    if scene and old_info.get('mix') != info.get('mix') and not steps:
        steps.add('02')
    earliest = min(steps, default=None)
    ids = scene_ids(root, scene) if scene else None
    if scene:
        require(ids or any(item['id'] == scene for item in lib.board(root).get('scenes', [])),
                f'unknown approved scene: {scene}')
    refs = set()
    for path in changed:
        value = old_sources.get(path, [])
        for label in value if isinstance(value, list) else [value]:
            refs.add(f'{label}#{path}')
    traces = {}
    for row, trace in approved_traces(root):
        sources = {ref for line in trace['lines'] for ref in line['sources']}
        hit = any(source == ref or source.startswith(ref + '.') or ref.startswith(source + '.')
                  for source in sources for ref in refs)
        if model:
            hit |= any(rule.startswith(f'{model}@{old["models"][model]}#')
                       for rule in trace['applied_rules'])
        traces.setdefault((row['step'], row['item']), []).append(hit)
    stale = []
    trace_steps = {'04', '05', '09', '10'}
    for key, row in sorted(lib.approved(root).items(), key=lambda x: (x[0][0], x[0][1] or '')):
        if ids is not None and not touches(root, row, ids):
            continue
        hits = traces.get(key, [])
        if any(hits) or (earliest and row['step'] >= earliest
                         and (not hits or row['step'] not in trace_steps)):
            stale.append({'step': row['step'], 'item': row['item'],
                          'reason': ('scene ' + scene + ' ' if scene else '') +
                                    ('prompt cites a changed rule' if any(hits) else 'resolved setting changed')})
    if stale:
        earliest = min([item['step'] for item in stale] + ([earliest] if earliest else []))
    rule_diff = None
    if kind in lib.KINDS and kind in old['pinned']:
        before, after = old['pinned'][kind], new['pinned'][kind]
        if before['id'] == after['id'] and before['version'] != after['version']:
            old_path = lib.directory(kind, before['id'], before['version'], root=root)
            new_path = lib.directory(kind, after['id'], after['version'], library=library)
            rule_diff = '\n'.join(difflib.unified_diff(
                (old_path / 'changelog.md').read_text().splitlines(),
                (new_path / 'changelog.md').read_text().splitlines(),
                fromfile=before['version'], tofile=after['version'], lineterm=''))
    return {'earliest_step': earliest, 'changed_fields': changed, 'stale': stale, 'rule_diff': rule_diff,
            'requires_choice': not (scene and old_info.get('lead') == info.get('lead')), 'info': info}


def impact(root, *, library=None, **change):
    root = Path(root).resolve()
    old = lib.project(root)
    new = proposed(old, library=library, **change)
    return _impact(root, old, new, kind=change.get('kind'), to=change.get('to'),
                   scene=change.get('scene'), library=library)


def _stale(root, *, predicate=None, additions=(), who, reason):
    root = Path(root).resolve()
    hash_ = current_hash(root, STALE)
    data = lib.read(safe(root, STALE)) if hash_ else {'items': []}
    keep = [row for row in data['items'] if predicate is None or not predicate(row)]
    changed = {(row['step'], row['item']) for row in additions}
    result = {'items': [row for row in keep if (row['step'], row['item']) not in changed] + list(additions)}
    validate(result, 'stale')
    if result != data:
        write_file(root, STALE, json_bytes(result), base_hash=hash_, who=who, reason=reason)
    return result


def clear_stale(root, step, item, *, who):
    return _stale(root, predicate=lambda row: (row['step'], row['item']) == (step, item),
                  who=who, reason='clear re-approved setting stale item')


def stale_dismiss(root, step, item=None, *, host='other', model='settings.py', owner_note):
    require(owner_note.strip(), 'owner note is required')
    return _stale(root, predicate=lambda row: (row['step'], row['item']) == (step, item),
                  who={'host': host, 'model': model, 'owner_note': owner_note},
                  reason='owner dismissed setting stale item')


def apply(root, *, choice=None, owner_note, host, model, library=None, **change):
    root = Path(root).resolve()
    require(owner_note.strip(), 'owner note is required')
    if choice == 'cancel':
        return {'cancelled': True}
    project_hash = current_hash(root, PROJECT)
    old = lib.project(root)
    new = proposed(old, library=library, **change)
    preview = _impact(root, old, new, kind=change.get('kind'), to=change.get('to'),
                      scene=change.get('scene'), library=library)
    step = preview['earliest_step']
    automatic = not preview['requires_choice'] and choice is None
    require(automatic or choice == 'from-now' or (step and choice == f'redo-from-{step}'),
            'choose from-now, cancel, or redo-from the earliest affected step')
    state_path = safe(root, 'state.json')
    state = lib.read(state_path) if state_path.is_file() else {}
    kind = change.get('kind')
    if choice == 'from-now' and kind in lib.KINDS:
        open_step = state.get('next_step')
        if open_step:
            new['pinned'][kind]['since'] = {'applies_from_step': open_step}
    reopen = []
    if not automatic and choice != 'from-now':
        current = latest(records(root, 'approvals'))
        reopen = [(step, item, row['revision']) for (number, item), row in current.items()
                  if number == step and row['kind'] in {'approve', 'select'} and
                  any((step, item) == (entry['step'], entry['item']) for entry in preview['stale'])]
    for preset in all_pins(new):
        if not lib.directory(*preset, root=root).exists():
            lib.pin(root, *preset, library=library)
    who = {'host': host, 'model': model, 'owner_note': owner_note}
    action = 'redo' if automatic else choice
    row = write_file(root, PROJECT, json_bytes(new), base_hash=project_hash,
                     who=who, reason=f'setting change: {action}')
    direction_hash = current_hash(root, DIRECTION)
    if direction_hash:
        direction = lib.read(safe(root, DIRECTION))
        before = deepcopy(direction)
        for layer in ('type', 'style', 'look'):
            direction[layer] = {key: new['pinned'][layer][key] for key in ('id', 'version')}
        if direction != before:
            write_file(root, DIRECTION, json_bytes(direction), base_hash=direction_hash,
                       who=who, reason='mirror project preset pins')
    additions = [{**item, 'change_seq': row['seq'], 'choice': 'keep' if choice == 'from-now' else 'redo'}
                 for item in preview['stale']]
    _stale(root, additions=additions, who=who, reason='update setting stale items')
    for step, item, rev in reopen:
        command = [sys.executable, str(Path(__file__).with_name('approve.py')), str(root),
                   'reopen', '--step', step, '--expect-prior', rev, '--host',
                   'other' if host == 'studio' else host, '--model', model, '--owner-note', owner_note]
        if item:
            command += ['--item', item]
        done = subprocess.run(command, capture_output=True, text=True)
        require(done.returncode == 0, done.stderr.strip() or 'could not reopen step')
    return {**preview, 'change_seq': row['seq'], 'project': new}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    for name in ('list', 'show', 'fork', 'pin', 'impact', 'apply', 'stale'):
        cmd = commands.add_parser(name)
        if name in ('list', 'pin', 'impact', 'apply'):
            cmd.add_argument('production', type=Path, nargs='?' if name == 'list' else None)
        if name in ('show', 'fork', 'pin'):
            cmd.add_argument('kind', choices=lib.FOLDERS)
            cmd.add_argument('spec')
        if name == 'show':
            cmd.add_argument('--resolved', action='store_true')
        if name == 'fork':
            cmd.add_argument('--name', required=True)
            cmd.add_argument('--intent', default='')
        if name in ('impact', 'apply'):
            cmd.add_argument('--kind', choices=lib.FOLDERS)
            cmd.add_argument('--to')
            cmd.add_argument('--scene')
            cmd.add_argument('--mix', type=parse_mix)
            cmd.add_argument('--lead-tie-break')
            cmd.add_argument('--upgrade', action='store_true')
        if name == 'apply':
            cmd.add_argument('--choice')
            cmd.add_argument('--owner-note', required=True)
            cmd.add_argument('--host', required=True)
            cmd.add_argument('--model', required=True)
        if name == 'stale':
            dismiss = cmd.add_subparsers(dest='action', required=True).add_parser('dismiss')
            dismiss.add_argument('production', type=Path)
            dismiss.add_argument('--step', required=True)
            dismiss.add_argument('--item')
            dismiss.add_argument('--host', default='other')
            dismiss.add_argument('--model', default='settings.py')
            dismiss.add_argument('--owner-note', required=True)
    args = vars(cli.parse_args())
    command = args.pop('command')
    root = args.pop('production', None)
    try:
        if command == 'list':
            result = list_presets(root)
        elif command == 'show':
            result = show(**args)
        elif command == 'fork':
            result = fork(args['kind'], args['spec'], args['name'], args['intent'])
        elif command == 'pin':
            result = pin(root, **args)
        elif command == 'impact':
            result = impact(root, **args)
        elif command == 'apply':
            result = apply(root, **args)
        else:
            args.pop('action')
            result = stale_dismiss(root, **args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        print(f'Refused: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

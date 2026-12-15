"""Inspect, pin and change production presets with an approved-work preview."""
import argparse
from base64 import b64decode, b64encode
from copy import deepcopy
import difflib
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from uuid import uuid4

sys.dont_write_bytecode = True

import _library as lib
from _changes import (TRANSACTION, append, current_hash, locked, make_row, require_agent_host, rows, summary,
                      timestamp, working_file, write_file)
from _production import POSITIVE, atomic, digest, json_bytes, records, safe, latest
from _schema import Refusal, require, validate
from trace import approved_traces, item_for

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
    with locked(root):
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


def feeds_for(path, table, labels):
    owners = lib.decisions(path, table)
    if path.partition('.')[0] in table.get('any_kind_may_add', []):
        kinds = {label.partition('.')[0] for label in labels}
        owners = owners or [row for row in table['decisions'] if row['primary'] in kinds]
        owners = owners or table['decisions']
    return {step for decision in owners for step in decision['feeds_steps']}


def refs_for(path, sources):
    labels = sources.get(path, [])
    labels = labels if isinstance(labels, list) else [labels]
    return {label if label.startswith('override#') else f'{label}#{path}' for label in labels}


def ref_matches(source, ref):
    return source == ref or source.startswith(ref + '.') or ref.startswith(source + '.')


def preset_rule_changes(root, kind, before, after, preview, library):
    before_ref = (kind, before['id'], before['version'])
    after_ref = (kind, after['id'], after['version'])
    if before_ref == after_ref:
        return {}
    left, sources, _ = lib.flatten(*before_ref, root=root)
    right, _, _ = lib.flatten(*after_ref, root=None if after_ref in preview else root, library=library)
    left, right = dict(lib.leaves(left)), dict(lib.leaves(right))
    alias = f'{kind}.{before["id"]}@{before["version"]}'
    absent = object()
    return {path: refs_for(path, sources) | {f'{alias}#{path}'}
            for path in left.keys() | right.keys() if left.get(path, absent) != right.get(path, absent)}


def _impact(root, old, new, *, kind=None, to=None, scene=None, library=None):
    existing = set(all_pins(old)) if old['preset_format'] == 'library-1' else set()
    preview = sorted(set(all_pins(new)) - existing)
    table = lib.ownership()
    board = lib.board(root)
    scene_names = {shot['scene'] for shot in board.get('shots', [])} | set(new.get('scenes', {}))
    board_scenes = board.get('scenes', [])
    scene_names.update(board_scenes if isinstance(board_scenes, dict) else
                       (item['id'] for item in board_scenes))
    if scene:
        require(scene in scene_names, f'unknown scene: {scene}')
    # Include the default when there are no scenes, and as the global scope for
    # type/style/look changes (including assets shared by multiple scenes).
    scopes = [scene] if scene else sorted(scene_names)
    if not scopes or not scene and kind != 'genre':
        scopes.append(None)
    changed, effects, infos = set(), [], {}
    missing = object()
    for scope in scopes:
        previous, old_sources, old_info = lib.resolve(root, scope, document=old)
        current, new_sources, info = lib.resolve(root, scope, document=new, preview=preview, library=library)
        infos[scope] = (old_info, info)
        ids = scene_ids(root, scope) if scope else None
        left, right = dict(lib.leaves(previous)), dict(lib.leaves(current))
        for path in sorted(left.keys() | right.keys()):
            if left.get(path, missing) != right.get(path, missing):
                changed.add(path)
                old_refs = refs_for(path, old_sources)
                new_refs = refs_for(path, new_sources)
                labels = {ref.partition('#')[0] for ref in (old_refs ^ new_refs or old_refs | new_refs)}
                effects.append((feeds_for(path, table, labels), old_refs, ids))
        if old_info.get('mix') != info.get('mix'):
            effects.append(({'02'}, set(), ids))
    direct = {}
    if old['preset_format'] == 'library-1' and kind in lib.KINDS:
        if kind == 'genre':
            before_pins = {pin['id']: pin for pin in old['genres_available']}
            after_pins = {pin['id']: pin for pin in new['genres_available']}
            for name, previous in before_pins.items():
                if name in after_pins:
                    direct[name] = preset_rule_changes(root, kind, previous, after_pins[name], preview, library)
        else:
            direct[None] = preset_rule_changes(root, kind, old['pinned'][kind], new['pinned'][kind],
                                               preview, library)
        for scope, (old_info, _) in infos.items():
            applicable = [name for name, weight in old_info.get('mix', {}).items() if weight] if kind == 'genre' else [None]
            ids = scene_ids(root, scope) if scope else None
            for name in applicable:
                for field, refs in direct.get(name, {}).items():
                    # A cited rule can matter even when an overriding layer or a
                    # non-lead genre kept it out of the final resolved values.
                    effects.append((set(), refs, ids))
    if old['preset_format'] != new['preset_format']:
        effects.append(({'01'}, set(), None))
    if kind == 'model':
        model = to.split('@')[0]
        before_version, after_version = old['models'][model], new['models'][model]
        if before_version != after_version:
            before = lib.model_fields(root, model, before_version, document=old)
            after, _, _ = lib.flatten('model', model, after_version, library=library)
            a = {rule['id']: rule for rule in before.get('rules', [])}
            b = {rule['id']: rule for rule in after.get('rules', [])}
            fields = {rule for rule in a.keys() | b.keys() if a.get(rule) != b.get(rule)}
            if fields:
                effects.append((set(table['model_rules'][model]['feeds_steps']),
                                {f'{model}@{before_version}#{rule}' for rule in fields}, None))
    old_info, info = infos[scene] if scene in infos else next(iter(infos.values()))
    traces = {}
    for row, trace in approved_traces(root):
        sources = {ref for line in trace['lines'] for ref in line['sources']} | set(trace['applied_rules'])
        traces.setdefault((row['step'], row['item']), {})[row['prompt']] = sources
    traced_steps = {step for step, _ in traces}
    stale = {}
    for key, row in lib.approved(root).items():
        step, item = key
        known = traces.get(key, {})
        for steps, refs, ids in effects:
            if ids is not None and not touches(root, row, ids):
                continue
            hits = [prompt for prompt, sources in known.items()
                    if any(ref_matches(source, ref) for source in sources for ref in refs)]
            if hits:
                for prompt in hits:
                    prompt_item = item_for(Path(prompt))
                    if ids is None or prompt_item in ids or item is not None:
                        key_ = (step, prompt_item if item is None and step in {'04', '05', '09', '10'}
                                else item)
                        stale[key_] = 'prompt cites a changed rule'
            if step not in traced_steps and steps and step >= min(steps):
                stale.setdefault(key, 'resolved setting changed')
    earliest = min({step for steps, _, _ in effects for step in steps}
                   | {step for step, _ in stale}, default=None)
    stale_items = [{'step': step, 'item': item, 'reason': reason} for (step, item), reason in
                   sorted(stale.items(), key=lambda entry: (entry[0][0], entry[0][1] or ''))]
    rule_diff = None
    if kind in lib.KINDS and kind in old['pinned']:
        before, after = old['pinned'][kind], new['pinned'][kind]
        if before['id'] == after['id'] and before['version'] != after['version']:
            old_path = lib.directory(kind, before['id'], before['version'], root=root)
            new_path = lib.directory(kind, after['id'], after['version'], library=library)
            rule_diff = '\n'.join(difflib.unified_diff(
                safe(old_path, 'changelog.md').read_text().splitlines(),
                safe(new_path, 'changelog.md').read_text().splitlines(),
                fromfile=before['version'], tofile=after['version'], lineterm=''))
    return {'earliest_step': earliest, 'changed_fields': sorted(changed), 'stale': stale_items,
            'no_impact': None if stale_items else ('no approved items use the changed settings' if effects
                                                    else 'no resolved settings changed'),
            'rule_diff': rule_diff,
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


def prepare_pins(root, old, new, library):
    existing = set(all_pins(old)) if old['preset_format'] == 'library-1' else set()
    snapshots = {}
    for preset in all_pins(new):
        if preset in existing:
            lib.chain(*preset, root=root)
            continue
        kind, id_, version = preset
        for ancestor in lib.chain(kind, id_, version, library=library):
            ref = (kind, ancestor['id'], ancestor['version'])
            source = lib.directory(*ref, library=library)
            dest = lib.directory(*ref, root=root)
            content = lib.tree_contents(source)
            if dest.exists():
                require(lib.tree_contents(dest) == content, f'pinned snapshot differs: {dest.name}')
            else:
                parent = next(parent for parent in dest.parents if parent.exists())
                require(parent.is_dir() and os.access(parent, os.W_OK | os.X_OK),
                        f'cannot write pinned snapshot {dest.name}')
                snapshots[dest.relative_to(root).as_posix()] = {
                    rel.as_posix(): b64encode(body).decode('ascii') for rel, body in content.items()}
    return snapshots


def reopen_note(who, transaction_id):
    return f'{who["owner_note"]} [settings transaction {transaction_id}]'


def prepare_reopens(root, step, stale, who, transaction_id):
    from approve import check_prior, decision_inputs
    approvals = records(root, 'approvals')
    affected = {(entry['step'], entry['item']) for entry in stale}
    reopen = []
    for (number, item), row in latest(approvals).items():
        if number != step or row['kind'] not in POSITIVE:
            continue
        if (step, item) not in affected and not (item is None and any(n == step for n, _ in affected)):
            continue
        new_revision = check_prior(row, row['revision'])
        validate({**row, 'kind': 'reopen', 'revision': new_revision,
                  'prior_revision': row['revision'], 'time': timestamp(),
                  'host': 'other' if who['host'] == 'studio' else who['host'],
                  'model': who['model'], 'owner_note': reopen_note(who, transaction_id),
                  'inputs': decision_inputs(root, step, {}, approvals), 'outputs': []}, 'approval_line')
        reopen.append({'step': step, 'item': item, 'prior': row['revision']})
    require(reopen, f'no affected approval to reopen at step {step}')
    return reopen


def planned_write(root, rel, body, who, reason, sequence, *, expected):
    path = working_file(root, rel)
    before = path.read_bytes() if path.is_file() else None
    require(path.parent.is_dir() and os.access(path.parent, os.W_OK | os.X_OK),
            f'cannot write {rel}')
    hash_ = 'sha256:' + digest(before) if before is not None else None
    require(hash_ == expected, f'{rel} changed during preflight')
    row = make_row(root, rel, hash_, 'sha256:' + digest(body), who, reason, '', summary(before, body, ''))
    row['seq'] = sequence
    return {'row': row, 'body': b64encode(body).decode('ascii')}


def finish_transaction(root):
    from approve import decision, rebuild
    journal = safe(root, TRANSACTION)
    if not journal.is_file():
        return {'recovered': False}
    transaction = lib.read(journal)
    who = transaction['who']
    reopens = transaction['reopen']
    pending = []
    if reopens:
        transaction_id = transaction.get('id')
        require(transaction_id and re.fullmatch(r'[0-9a-f]{32}', transaction_id),
                'interrupted settings transaction has no valid reopen identity')
        note = reopen_note(who, transaction_id)
        current_rows = latest(records(root, 'approvals'))
        for item in reopens:
            current = current_rows.get((item['step'], item['item']))
            require(current is not None, 'settings transaction approval is missing')
            if (current['kind'] == 'reopen' and current['owner_note'] == note
                    and current['prior_revision'] == item['prior']):
                continue
            require(current['kind'] in POSITIVE and current['revision'] == item['prior'],
                    'approval differs from the settings transaction; cannot recover safely')
            pending.append(item)
    logged = rows(root)
    for entry in transaction['writes']:
        row = entry['row']
        actual = current_hash(root, row['file'])
        require(actual in {row['before'], row['after']}, f'{row["file"]} changed during interrupted apply')
        if len(logged) >= row['seq']:
            require(logged[row['seq'] - 1] == row and actual == row['after'],
                    f'{row["file"]} no longer matches the settings transaction')
    for rel, snapshot in transaction['snapshots'].items():
        dest = safe(root, rel)
        content = {Path(path): b64decode(body) for path, body in snapshot.items()}
        if dest.exists():
            require(lib.tree_contents(dest) == content, f'pinned snapshot differs: {dest.name}')
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.pin-') as temp:
            stage = Path(temp)
            for name, body in content.items():
                atomic(safe(stage, name), body)
            stage.rename(dest)
    for entry in transaction['writes']:
        row = entry['row']
        if len(logged) >= row['seq']:
            continue
        require(len(logged) + 1 == row['seq'], 'settings transaction change sequence gap')
        target = working_file(root, row['file'])
        if current_hash(root, row['file']) != row['after']:
            atomic(target, b64decode(entry['body']))
        append(root, row)
        logged.append(row)
    for item in pending:
        approvals = records(root, 'approvals')
        jobs = records(root, 'jobs')
        args = argparse.Namespace(command='reopen', step=item['step'], item=item['item'],
                                  host='other' if who['host'] == 'studio' else who['host'],
                                  model=who['model'], owner_note=note)
        decision(root, args, approvals, jobs, item['prior'], settings_transaction=True)
    if reopens and not pending:
        rebuild(root, records(root, 'approvals'), records(root, 'jobs'))
    journal.unlink()
    return {'recovered': True, 'change_seq': transaction['writes'][0]['row']['seq']}


def recover(root):
    from approve import lock
    root = Path(root).resolve()
    with lock(root), locked(root, recover=True):
        return finish_transaction(root)


def apply(root, *, choice=None, owner_note, host, model, library=None, **change):
    from approve import lock
    root = Path(root).resolve()
    require(owner_note.strip(), 'owner note is required')
    with lock(root), locked(root, recover=True):
        finish_transaction(root)
        if choice == 'cancel':
            return {'cancelled': True}
        project_hash = current_hash(root, PROJECT)
        old = lib.project(root)
        new = proposed(old, library=library, **change)
        kind = change.get('kind')
        preview = _impact(root, old, new, kind=kind, to=change.get('to'),
                          scene=change.get('scene'), library=library)
        step = preview['earliest_step']
        automatic = not preview['requires_choice'] and choice is None
        require(automatic or choice == 'from-now' or (step and choice == f'redo-from-{step}'),
                'choose from-now, cancel, or redo-from the earliest affected step')
        state_path = safe(root, 'state.json')
        state = lib.read(state_path) if state_path.is_file() else {}
        if choice == 'from-now' and kind in lib.KINDS and state.get('next_step'):
            new['pinned'][kind]['since'] = {'applies_from_step': state['next_step']}
        validate(new, 'project')
        who = {'host': host, 'model': model, 'owner_note': owner_note}
        transaction_id = uuid4().hex
        reopen = (prepare_reopens(root, step, preview['stale'], who, transaction_id)
                  if choice and choice.startswith('redo-') else [])
        snapshots = prepare_pins(root, old, new, library)
        seq = len(rows(root)) + 1
        writes = [planned_write(root, PROJECT, json_bytes(new), who,
                                f'setting change: {"redo" if automatic else choice}', seq,
                                expected=project_hash)]
        direction_path = safe(root, DIRECTION)
        direction_hash = current_hash(root, DIRECTION)
        if direction_hash:
            direction = lib.read(direction_path)
            before = deepcopy(direction)
            for layer in ('type', 'style', 'look'):
                direction[layer] = {key: new['pinned'][layer][key] for key in ('id', 'version')}
            if direction != before:
                writes.append(planned_write(root, DIRECTION, json_bytes(direction), who,
                                            'mirror project preset pins', seq + len(writes),
                                            expected=direction_hash))
        stale_path = safe(root, STALE)
        stale_hash = current_hash(root, STALE)
        stale = lib.read(stale_path) if stale_hash else {'items': []}
        additions = [{**item, 'change_seq': seq, 'choice': 'keep' if choice == 'from-now' else 'redo'}
                     for item in preview['stale']]
        changed = {(row['step'], row['item']) for row in additions}
        updated = {'items': [row for row in stale['items'] if (row['step'], row['item']) not in changed]
                   + additions}
        validate(updated, 'stale')
        if updated != stale:
            writes.append(planned_write(root, STALE, json_bytes(updated), who,
                                        'update setting stale items', seq + len(writes),
                                        expected=stale_hash))
        for entry in writes:
            row = entry['row']
            require(current_hash(root, row['file']) == row['before'], f'{row["file"]} changed during preflight')
        atomic(safe(root, TRANSACTION), json_bytes({'id': transaction_id, 'writes': writes, 'snapshots': snapshots,
                                                    'reopen': reopen, 'who': who}))
        finish_transaction(root)
        return {**preview, 'change_seq': seq, 'project': new}

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    for name in ('list', 'show', 'fork', 'pin', 'impact', 'apply', 'recover', 'stale'):
        cmd = commands.add_parser(name)
        if name in ('list', 'pin', 'impact', 'apply', 'recover'):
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
        require_agent_host(args.get('host'))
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
        elif command == 'recover':
            result = recover(root)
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

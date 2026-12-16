"""Preserved production media and owner restore decisions."""
from pathlib import Path
import hashlib
import re
import shutil

import approve
import _changes as changes
from _production import atomic, existing, json_bytes, latest, records, safe
from _schema import parse_json, require, validate

ORDER = '07_clips/slots.json'
SOUND = '12_audio/timeline.json'


def checksum(path):
    with path.open('rb') as stream:
        result = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def evidence(root, relative):
    return {'path': relative, 'sha256': checksum(existing(root, relative))}


def checked(root, entry):
    path = existing(root, entry['path'])
    require(checksum(path) == entry['sha256'], f"{entry['path']} changed on disk")
    return path


def event(root, kind, step, item, reason, outputs=(), *, host='studio'):
    prior = latest(records(root, 'approvals')).get((step, item))
    revision = prior['revision'] if prior else '000'
    row = dict(kind=kind, step=step, item=item, revision=revision, prior_revision=revision if prior else None,
               inputs=[], outputs=list(outputs), owner_note=reason, host=host,
               model='owner, in Vibe2 Studio', time=approve.timestamp())
    validate(row, 'approval_line')
    approve.append(root, 'approvals', row)
    return row


def preserve(root, source, folder, reason, *, step, item, host='studio'):
    directory = safe(root, folder)
    directory.mkdir(parents=True, exist_ok=True)
    number = max((int(p.name) for p in directory.iterdir() if p.name.isdecimal()), default=0) + 1
    relative = f'{folder}/{number:03d}/{Path(source).name}'
    target = safe(root, relative)
    target.parent.mkdir()
    shutil.copyfile(existing(root, source), target)
    return event(root, 'preserve', step, item, reason, [evidence(root, relative)], host=host)


def save_order(root, reason, who):
    if safe(root, ORDER).is_file():
        preserve(root, ORDER, '07_clips/rev/sequence', reason,
                 step='07', item='sequence', host=who['host'])


def entries(root):
    rows = records(root, 'approvals')
    found = {}
    for row in rows:
        kind, item = row['kind'], row.get('item')
        if kind == 'restore':
            if row['step'] not in ('07', '09'):
                found.pop(item, None)
        elif kind in ('preserve', 'discard', 'retire', 'archive'):
            key = row['outputs'][0]['path'] if kind == 'preserve' and row['step'] != '10' else item
            found[key] = row
        elif kind == 'reject' and row['step'] == '10' and item:
            found[item] = row
        elif kind == 'approve' and row['step'] == '07' and item is None:
            for output in row['outputs']:
                if output['path'].endswith('/slots.json'):
                    found[output['path']] = dict(row, kind='preserve', item='sequence', outputs=[output])
    return sorted(reversed(found.items()), key=lambda pair: pair[1]['time'], reverse=True)


def retired(root):
    return {key for key, row in entries(root) if row['kind'] == 'retire'}


def write_order(root, doc, reason):
    validate(doc, 'slots')
    save_order(root, reason, {'host': 'studio'})
    changes.write_file(root, ORDER, json_bytes(doc), who={'host': 'studio'},
                       base_hash=changes.current_hash(root, ORDER), reason=reason)


def file_replacement(root, clip, source, *, origin, host='studio', reactivate=False, **metadata):
    """Under the caller's locks, keep the displaced take in place and index its digest."""
    import takes
    archived = dict(entries(root))
    candidates = [(tid, folder) for tid, (state, folder) in takes.take_folders(root, clip).items()
                  if state in ('approved', 'review') and f'{clip}/{tid}' not in archived]
    if candidates:
        tid, previous = max(candidates, key=lambda pair: (pair[1].parent.name == 'review', pair[0]))
        saved = evidence(root, (previous / 'take.mp4').relative_to(root).as_posix())
    # A superseded review take can be reactivated in place. An approved
    # source needs a fresh review copy so Restore never grants approval.
    report = None if reactivate else takes.file_take(root, clip, source, origin=origin, **metadata)
    if candidates:
        event(root, 'preserve', '10', f'{clip}/{tid}', 'take replaced', [saved], host=host)
    return report


def discard(root, item, reason):
    import takes
    require(isinstance(item, str) and re.fullmatch(r'C[0-9]{2}/T[0-9]{3}', item), 'invalid take')
    require(isinstance(reason, str) and reason.strip(), 'a reason is required')
    clip, take = item.split('/')
    with approve.lock(root), changes.locked(root):
        state, folder = takes.take_folders(root, clip).get(take, (None, None))
        require(state in ('approved', 'review'), f'{item} has no active take to reject')
        relative = f'10_takes/{clip}/discarded/{take}'
        target = safe(root, relative)
        require(not target.exists(), 'discarded take already exists')
        files = [evidence(root, p.relative_to(root).as_posix()) for p in sorted(folder.iterdir()) if p.is_file()]
        require(any(p['path'].endswith('/take.mp4') for p in files), 'take video missing')
        target.parent.mkdir(parents=True, exist_ok=True)
        folder.rename(target)
        files = [dict(p, path=f"{relative}/{Path(p['path']).name}") for p in files]
        event(root, 'discard', '10', item, reason.strip(), files)
        rebuild(root)


def retire(root, item, reason):
    require(isinstance(item, str) and re.fullmatch(r'E[0-9]{2}', item), 'invalid edit')
    require(isinstance(reason, str) and reason.strip(), 'a reason is required')
    with approve.lock(root), changes.locked(root):
        require(item not in retired(root), 'edit is already retired')
        outputs = [evidence(root, f'11_edit/edits/{item}/{name}') for name in ('edit.mp4', 'edit.json')]
        event(root, 'retire', '11', item, reason.strip(), outputs)
        rebuild(root)


def rebuild(root):
    rows = records(root, 'approvals')
    approve.refresh_selections(root, rows)
    return approve.rebuild(root, rows, records(root, 'jobs'))


def restore(root, item):
    from _slots_import import read_slots, _reopen_step07_if_approved
    with approve.lock(root), changes.locked(root):
        return _restore(root, item, read_slots, _reopen_step07_if_approved)


def _restore(root, item, read_slots, reopen):
    require(isinstance(item, str), 'restore item is required')
    row = dict(entries(root)).get(item)
    require(row is not None, 'this item is no longer in the Bin')
    kind, step = row['kind'], row['step']
    files = [checked(root, entry) for entry in row['outputs']]
    require(bool(files), 'restore has no verified files')
    if kind == 'preserve' and step == '10':
        clip, _ = item.split('/')
        file_replacement(root, clip, files[0], origin=f'restored {item}',
                         reactivate=files[0].parent.parent.name == 'review')
    elif kind in ('discard', 'reject'):
        clip, take = item.split('/')
        source = safe(root, f'10_takes/{clip}/discarded/{take}')
        if kind == 'reject':
            for entry in row['outputs']:
                checked(root, dict(entry, path=f'{source.relative_to(root)}/{Path(entry["path"]).name}'))
        target = safe(root, f'10_takes/{clip}/review/{take}')
        require(source.is_dir() and not target.exists(), 'discarded take missing or already restored')
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
    elif kind == 'preserve' and step == '07':
        old = parse_json(files[0].read_text())
        current = read_slots(root)
        require(current is not None, 'no import sequence')
        # A saved order can restore removed IDs, while newer media assignments remain intact.
        restored = dict(current, order=old['order'],
                        slots={cid: current['slots'].get(cid, old['slots'][cid]) for cid in old['order']})
        write_order(root, restored, 'sequence before restore')
    elif kind == 'preserve' and step == '09' and row['item'].endswith('.png'):
        relative = row['item']
        target = safe(root, relative)
        require(target.name == files[0].name, 'history image does not match its destination')
        if target.is_file():
            preserve(root, relative, f'{target.parent.relative_to(root).as_posix()}/history',
                     'image before restore', step='09', item=relative)
        atomic(target, files[0].read_bytes())
        changes.record(root, relative, who={'host': 'studio'}, reason='restore external image')
        event(root, 'restore', step, item, 'Restored in Vibe2 Studio')
        rebuild(root)
        return
    elif kind == 'preserve' and step == '09':
        clip, image = row['item'].split('/')
        doc = read_slots(root)
        require(doc is not None and clip in doc['slots'], 'restore the image’s sequence place first')
        target = next((entry for entry in doc['slots'][clip]['images'] if entry['id'] == image), None)
        require(target is not None, 'image slot is missing')
        if target['file']:
            preserve(root, target['file'], f'09_first_frames/{clip}/history',
                     'image before restore', step='09', item=row['item'])
        relative = f'09_first_frames/{clip}/{image}{files[0].suffix}'
        dest = safe(root, relative)
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic(dest, files[0].read_bytes())
        target.update(file=relative, status='filled')
        write_order(root, doc, 'sequence before restoring image')
    elif kind == 'preserve' and step == '12':
        import _sound
        _sound.restore_track(root, parse_json(files[0].read_text()))
    else:
        require(kind == 'retire', 'use Home to restore archived productions')
    event(root, 'restore', step, item, 'Restored in Vibe2 Studio')
    if step in ('07', '09'):
        reopen(root, reason='Restored saved sequence or image', locked=True)
    else:
        rebuild(root)

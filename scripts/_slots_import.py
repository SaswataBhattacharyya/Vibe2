"""Shared import-mode slot board, clip-order resolver, and edit-clip helpers (§2–§5).

One function (clip_order) decides clip order: 07_clips/slots.json in import mode,
approved 03_shotboard/shotboard.json in pipeline mode. Nothing reads both.
"""
import argparse
import hashlib
from contextlib import nullcontext
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess

import _changes as changes
from _production import CLIP, TAKE, approvals, approved_file, atomic, existing, json_bytes, latest, records, safe, working
from _schema import Refusal, parse_json, require, validate
import route as routes

SLOTS_FILE = '07_clips/slots.json'
REQUESTS_FILE = '07_clips/requests.jsonl'
EDITS_DIR = '11_edit/edits'
EDIT_ID = r'E[0-9]{2}'
IMAGE_ID = r'C[0-9]{2}-I[1-9][0-9]*'
VIDEO_EXTS = ('.mp4', '.mov', '.webm', '.mkv', '.m4v')
IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.webp')
MAX_UPLOAD_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB


def _ffprobe():
    try:
        from timing import audio_tool
        return audio_tool('ffprobe')
    except (Refusal, OSError, ImportError):
        return shutil.which('ffprobe')


def probe_video(path):
    """Return (duration_s, frames) for a video file using ffprobe, or (None, None)."""
    probe = _ffprobe()
    if not probe or not Path(path).is_file():
        return None, None
    try:
        res = subprocess.run(
            [probe, '-v', 'error', '-select_streams', 'v:0',
             '-show_entries', 'stream=nb_frames,r_frame_rate,avg_frame_rate,start_time,duration:format=duration',
             '-of', 'json', str(path)],
            capture_output=True, text=True, timeout=15,
        )
        if res.returncode != 0:
            return None, None
        info = json.loads(res.stdout)
        streams = info.get('streams') or []
        fmt = info.get('format') or {}
        dur = None
        for cand in (streams[0].get('duration') if streams else None, fmt.get('duration')):
            if cand and cand != 'N/A':
                try:
                    dur = round(float(cand), 3)
                    break
                except ValueError:
                    pass
        frames = None
        if streams:
            stream = streams[0]
            # VFR MOV headers can stop before the last presentation timestamp.
            # Inspect the tail only, so long clips don't need a second full decode.
            if dur and stream.get('avg_frame_rate') != stream.get('r_frame_rate'):
                start = float(stream.get('start_time') or 0)
                tail = subprocess.run(
                    [probe, '-v', 'error', '-select_streams', 'v:0', '-read_intervals',
                     f'{max(0, start + dur - 2)}%', '-show_entries', 'packet=pts_time,duration_time',
                     '-of', 'json', str(path)], capture_output=True, text=True, timeout=15)
                if tail.returncode == 0:
                    for packet in json.loads(tail.stdout).get('packets', []):
                        if packet.get('pts_time') and packet.get('duration_time'):
                            end = float(packet['pts_time']) + float(packet['duration_time']) - start
                            dur = max(dur, round(end, 6))
            nb = streams[0].get('nb_frames')
            if nb and str(nb).isdigit():
                frames = int(nb)
            elif dur is not None:
                rate = streams[0].get('r_frame_rate') or '24/1'
                num, _, den = rate.partition('/')
                fps = float(num) / float(den or 1)
                frames = max(1, round(dur * fps))
        return dur, frames
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None


def validate_external_media(path, kind, root=None):
    """Validate an external file for fill/edit: regular file, never a symlink, video/image ext."""
    require(isinstance(path, str) and path.strip(), 'path is required')
    raw = Path(path.strip()).expanduser()
    require('..' not in raw.parts, 'protected source path')
    # Only this production's own logs and frozen revisions are protected; a folder elsewhere
    # that happens to be called "rev" or "log" is fine.
    if root is not None and raw.absolute().is_relative_to(Path(root).resolve()):
        inside = raw.absolute().relative_to(Path(root).resolve()).parts
        require(not {'log', 'rev'}.intersection(inside), 'protected source path')
    require(not any(parent.is_symlink() for parent in raw.parents), 'symlink in source path')
    try:
        st = os.lstat(raw)
    except OSError as error:
        raise Refusal(f'missing file: {path}') from error
    require(not stat.S_ISLNK(st.st_mode), f'refusing symlink: {path}')
    require(stat.S_ISREG(st.st_mode), f'not a regular file: {path}')
    exts = VIDEO_EXTS if kind == 'video' else IMAGE_EXTS
    require(raw.suffix.lower() in exts,
            f'unsupported {kind} file type {raw.suffix or "(none)"}: expected {", ".join(exts)}')
    probe = _ffprobe()
    require(probe, 'ffprobe is required to validate imported media')
    # Restrict demuxers to self-contained media, including for desktop uploads.
    formats = 'mov,matroska' if kind == 'video' else 'png_pipe,jpeg_pipe,webp_pipe,image2'
    try:
        result = subprocess.run([probe, '-v', 'error', '-protocol_whitelist', 'file',
                                 '-format_whitelist', formats, '-select_streams', 'v:0',
                                 '-read_intervals', '%+#1', '-show_entries', 'frame=width,height',
                                 '-of', 'json', str(raw.absolute())],
                                capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired as error:
        raise Refusal('media validation timed out') from error
    require(result.returncode == 0 and json.loads(result.stdout).get('frames'),
            f'no decodable {kind} frame')
    return raw


def read_slots(root):
    """Return parsed 07_clips/slots.json when this production is in import mode, else None."""
    root = Path(root).resolve()
    try:
        path = safe(root, SLOTS_FILE)
    except Refusal:
        return None
    if not path.is_file() or path.is_symlink():
        return None
    try:
        doc = parse_json(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise Refusal(f'{SLOTS_FILE} is damaged ({error}); restore it from 07_clips/rev/ or undo the hand edit') from error
    validate(doc, 'slots')
    require(len(set(doc['order'])) == len(doc['order']) == len(doc['slots'])
            and set(doc['order']) == set(doc['slots']), 'slot order must contain each slot exactly once')
    return doc if doc.get('mode') == 'import' else None


def is_import_mode(root):
    return read_slots(root) is not None


def clip_order(root, active=None):
    """Single source of truth for clip order: slots.json in import mode, shot board in pipeline mode."""
    root = Path(root).resolve()
    slots_doc = read_slots(root)
    if slots_doc is not None:
        return {'mode': 'import', 'order': list(slots_doc['order']), 'slots': slots_doc, 'board': None}
    if active is None:
        active = approvals(records(root, 'approvals'))
    try:
        board_path = approved_file(root, active, '03', '03_shotboard/shotboard.json')
    except (Refusal, OSError):
        board_path = None
    if board_path is None:
        return {'mode': 'pipeline', 'order': [], 'slots': None, 'board': None}
    board = parse_json(board_path.read_text(encoding='utf-8'))
    detailed = {shot['id'] for shot in board.get('shots', []) if not shot.get('outline_only')}
    order = [clip['clip'] for clip in board.get('clip_plan', [])
             if not detailed or detailed.intersection(clip['shots'])]
    return {'mode': 'pipeline', 'order': order, 'slots': None, 'board': board}


def init_import_slots(root, *, fps=24, width=1344, height=768):
    """Initialize 07_clips/slots.json and 07_clips/route.json for a start='import' production."""
    root = Path(root).resolve()
    doc = {'mode': 'import', 'fps': int(fps), 'width': width, 'height': height, 'order': [], 'slots': {}}
    validate(doc, 'slots')
    atomic(safe(root, SLOTS_FILE), json_bytes(doc))
    route_doc = {'default': 'imported', 'clips': {}}
    validate(route_doc, 'route')
    atomic(safe(root, routes.FILE), json_bytes(route_doc))
    return doc


def _reopen_step07_if_approved(root, *, host='studio', model='owner, in Vibe2 Studio', reason='slot list edited', locked=False):
    import approve as approvals_mod
    with nullcontext() if locked else approvals_mod.lock(root):
        rows = records(root, 'approvals')
        jobs = records(root, 'jobs')
        active = approvals(rows)
        if ('07', None) not in active:
            approvals_mod.rebuild(root, rows, jobs)
            return
        expected = approvals_mod.prior_from_state(root, '07', None)
        ns = argparse.Namespace(
            command='reopen', step='07', item=None, files=[],
            owner_note=reason, host=host, model=model,
        )
        approvals_mod.decision(root, ns, rows, jobs, expected)


def _next_slot_number(root, doc):
    used = []
    for cid in list(doc.get('order', [])) + list(doc.get('slots', {}).keys()):
        if re.fullmatch(CLIP, cid):
            used.append(int(cid[1:]))
    takes_dir = safe(root, '10_takes')
    if takes_dir.is_dir():
        for child in takes_dir.iterdir():
            if child.is_dir() and re.fullmatch(CLIP, child.name):
                used.append(int(child.name[1:]))
    history = safe(root, '07_clips/rev/sequence')
    for snapshot in history.glob('*/slots.json'):
        try:
            saved = parse_json(existing(root, snapshot.relative_to(root)).read_text())
            validate(saved, 'slots')
        except (OSError, ValueError):
            continue
        used.extend(int(cid[1:]) for cid in saved['order'] if re.fullmatch(CLIP, cid))
    return max(used, default=0) + 1


def insert_slots(root, after=None, count=1, *, who, host='studio', model='owner, in Vibe2 Studio'):
    import approve
    import _undo
    root = Path(root).resolve()
    require(isinstance(count, int) and 1 <= count <= 50, 'count must be an integer between 1 and 50')
    with approve.lock(root), changes.locked(root):
        doc = read_slots(root)
        require(doc is not None, 'slots.json is only editable in import mode')
        if after is not None and after != '':
            require(after in doc['order'], f'unknown slot: {after}')
            pos = doc['order'].index(after) + 1
        else:
            pos = 0
        start = _next_slot_number(root, doc)
        require(start + count - 1 <= 99, 'slot limit (C99) exceeded')
        new_ids = [f'C{start + i:02d}' for i in range(count)]
        doc['order'][pos:pos] = new_ids
        for cid in new_ids:
            doc['slots'][cid] = {'label': '', 'images': [], 'route': 'imported'}
        validate(doc, 'slots')
        _undo.save_order(root, "insert slots", who)
        base = changes.current_hash(root, SLOTS_FILE)
        changes.write_file(
            root, SLOTS_FILE, json_bytes(doc),
            base_hash=base, who=who,
            reason=f'insert slot(s) {", ".join(new_ids)}',
        )
        _reopen_step07_if_approved(root, host=host, model=model, reason=f'Inserted slot(s) {", ".join(new_ids)}', locked=True)
    return {'slots': new_ids, 'order': doc['order']}


def remove_slot(root, slot_id, *, who, host='studio', model='owner, in Vibe2 Studio'):
    import takes as takes_mod
    import approve
    import _undo
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    with approve.lock(root), changes.locked(root):
        doc = read_slots(root)
        require(doc is not None, 'slots.json is only editable in import mode')
        require(slot_id in doc['slots'], f'unknown slot: {slot_id}')
        require(not takes_mod.take_folders(root, slot_id),
                f'cannot remove {slot_id}: slot already has takes')
        for folder in ('07_clips', '08_blender', '10_takes'):
            directory = safe(root, f'{folder}/{slot_id}')
            require(not directory.exists() or not any(directory.iterdir()), f'{slot_id} has files')
        slot_entry = doc['slots'][slot_id]
        require(not any(img.get('file') for img in slot_entry.get('images', [])),
                f'cannot remove {slot_id}: slot has filled image(s)')
        ff_dir = safe(root, f'09_first_frames/{slot_id}')
        if ff_dir.is_dir():
            require(not any(ff_dir.iterdir()), f'cannot remove {slot_id}: slot has files in 09_first_frames/{slot_id}')
        doc['order'] = [cid for cid in doc['order'] if cid != slot_id]
        del doc['slots'][slot_id]
        validate(doc, 'slots')
        _undo.save_order(root, "remove slot", who)
        base = changes.current_hash(root, SLOTS_FILE)
        changes.write_file(
            root, SLOTS_FILE, json_bytes(doc),
            base_hash=base, who=who,
            reason=f'remove empty slot {slot_id}',
        )
        _reopen_step07_if_approved(root, host=host, model=model, reason=f'Removed empty slot {slot_id}', locked=True)
    return {'removed': slot_id, 'order': doc['order']}


def add_image_slot(root, slot_id, role='first_frame', *, who):
    import approve
    import _undo
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    require(role in ('first_frame', 'reference'), 'role must be first_frame or reference')
    with approve.lock(root), changes.locked(root):
        doc = read_slots(root)
        require(doc is not None, 'slots.json is only editable in import mode')
        require(slot_id in doc['slots'], f'unknown slot: {slot_id}')
        imgs = doc['slots'][slot_id].setdefault('images', [])
        nums = [int(m.group(1)) for img in imgs
                if (m := re.fullmatch(rf'{slot_id}-I([1-9][0-9]*)', img.get('id', '')))]
        img_id = f'{slot_id}-I{max(nums, default=0) + 1}'
        entry = {'id': img_id, 'role': role, 'file': None, 'status': 'empty'}
        imgs.append(entry)
        validate(doc, 'slots')
        _undo.save_order(root, "add image slot", who)
        base = changes.current_hash(root, SLOTS_FILE)
        changes.write_file(
            root, SLOTS_FILE, json_bytes(doc),
            base_hash=base, who=who,
            reason=f'add {role} image slot {img_id}',
        )
        _reopen_step07_if_approved(root, reason=f'Added image slot {img_id}', locked=True)
    return {'image': entry}


def save_image(root, data, rel, *, previous, history, item, who):
    from _undo import preserve
    dest = safe(root, rel)
    if previous:
        preserve(root, previous, history, 'image replaced', step='09', item=item, host=who['host'])
    dest.parent.mkdir(parents=True, exist_ok=True)
    atomic(dest, data)


def slot_version(root, cid):
    """Compare the displayed slot to its state under both writer locks."""
    import takes
    folders = takes.take_folders(root, cid)
    meta = (read_slots(root) or {}).get('slots', {}).get(cid, {})
    images = [changes.current_hash(root, im['file']) for im in meta.get('images', []) if im.get('file')]
    versions = []
    for tid, (state, folder) in sorted(folders.items()):
        path = safe(root, (folder / 'take.mp4').relative_to(root))
        versions.append((tid, state, path.stat().st_mtime_ns if path.is_file() else None))
    events = [row['time'] for row in records(root, 'approvals') if row['step'] == '10'
              and (row.get('item') or '').startswith(cid + '/')]
    return hashlib.sha256(json_bytes([meta, images, versions, events, routes.for_clip(routes.read(root), cid)])).hexdigest()


def edit_version(root, doc):
    # An edit approval also accepts the particular takes it covers.
    metadata = changes.current_hash(root, f"{EDITS_DIR}/{doc['id']}/edit.json")
    covered = [slot_version(root, cid) for cid in doc['covers']]
    return hashlib.sha256(json_bytes([metadata, covered])).hexdigest()


def check_version(root, cid, expected):
    if expected is not None:
        current = slot_version(root, cid)
        if current != expected:
            raise changes.Conflict(current, expected)


def fill_slot(root, slot_id, src_path, *, image_id=None, origin=None, who, source_name=None, tool=None, base_hash=None):
    import approve
    import _undo
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    if base_hash is None:
        base_hash = slot_version(root, slot_id)
    if image_id:
        require(isinstance(image_id, str) and re.fullmatch(IMAGE_ID, image_id), 'invalid image slot ID')
        src = validate_external_media(str(src_path), 'image', root)
        with approve.lock(root), changes.locked(root):
            check_version(root, slot_id, base_hash)
            doc = read_slots(root)
            require(doc is not None, 'slots.json is only editable in import mode')
            require(slot_id in doc['slots'], f'unknown slot: {slot_id}')
            imgs = doc['slots'][slot_id].get('images', [])
            entry = next((item for item in imgs if item['id'] == image_id), None)
            require(entry is not None, f'unknown image slot: {image_id}')
            rel = f'09_first_frames/{slot_id}/{image_id}{src.suffix.lower()}'
            save_image(root, src.read_bytes(), rel, previous=entry.get('file'), history=f'09_first_frames/{slot_id}/history',
                       item=f'{slot_id}/{image_id}', who=who)
            entry['file'] = rel
            entry['status'] = 'filled'
            entry['origin'] = origin or str(src)
            if tool:
                entry['external_tool'] = tool
            else:
                entry.pop('external_tool', None)
            validate(doc, 'slots')
            _undo.save_order(root, "fill slot", who)
            base = changes.current_hash(root, SLOTS_FILE)
            changes.write_file(
                root, SLOTS_FILE, json_bytes(doc),
                base_hash=base, who=who,
                reason=f'fill image slot {image_id}',
            )
            _reopen_step07_if_approved(root, reason=f'Filled image slot {image_id}', locked=True)
        return {'slot': slot_id, 'image': entry}

    # Clip fill -> takes.file_take (copies into a new take; original never moved or changed)
    src = validate_external_media(str(src_path), 'video', root)
    with approve.lock(root), changes.locked(root):
        check_version(root, slot_id, base_hash)
        require(origin == 'external' or
                (is_import_mode(root) and routes.for_clip(routes.read(root), slot_id) == 'imported'),
                'fill needs an imported slot')
        report = _undo.file_replacement(root, slot_id, src, origin=origin or str(src),
                                        source_name=source_name, tool=tool, host=who['host'])
        req_rel = report['folder'] + '/request.json'
        changes.record(root, req_rel, who=who, reason=f'fill clip slot {slot_id} ({report["take"]})')
    return {'slot': slot_id, **report}


def request_prompt(root, slot_id, kind, *, image_id=None, who, host='studio', model='owner, in Vibe2 Studio'):
    import approve as approvals_mod
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    require(kind in ('clip', 'image'), 'kind must be clip or image')
    if image_id is not None:
        require(isinstance(image_id, str) and re.fullmatch(IMAGE_ID, image_id), 'invalid image slot ID')
    entry = {
        'slot': slot_id,
        'kind': kind,
        'image': image_id or None,
        'time': changes.timestamp(),
    }
    with changes.locked(root):
        doc = read_slots(root)
        require(doc and slot_id in doc['slots'], 'unknown import slot')
        if kind == 'image':
            require(any(i['id'] == image_id for i in doc['slots'][slot_id]['images']), 'unknown image')
        req_path = safe(root, REQUESTS_FILE)
        prior = req_path.read_text(encoding='utf-8') if req_path.is_file() else ''
        new_text = prior + json.dumps(entry, ensure_ascii=False, sort_keys=True) + '\n'
        base = changes.current_hash(root, REQUESTS_FILE)
        changes.write_file(
            root, REQUESTS_FILE, new_text,
            base_hash=base, who=who,
            reason=f'request {kind} prompt for {slot_id}' + (f' ({image_id})' if image_id else ''),
        )
    step = '09' if kind == 'image' else '10'
    question = (f'Write image prompt for {slot_id} ({image_id})'
                if kind == 'image' and image_id
                else f'Write {kind} prompt for {slot_id}')
    ns = argparse.Namespace(step=step, question=question, host=host, model=model)
    with approvals_mod.lock(root):
        rows = records(root, 'approvals')
        jobs = records(root, 'jobs')
        approvals_mod.refresh_selections(root, rows)
        qrow = approvals_mod.ask(root, ns, rows, jobs)
    return {'request': entry, 'question': qrow}


def read_requests(root):
    root = Path(root).resolve()
    try:
        path = safe(root, REQUESTS_FILE)
    except Refusal:
        return []
    if not path.is_file() or path.is_symlink():
        return []
    out = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            try:
                out.append(parse_json(line))
            except (Refusal, ValueError):
                pass
    return out


# ---------- Edits (11_edit/edits/E##/) ----------

def _contiguous_in_order(covers, order):
    if not covers or not order:
        return False
    if len(set(covers)) != len(covers):
        return False
    if any(cid not in order for cid in covers):
        return False
    first = order.index(covers[0])
    return order[first:first + len(covers)] == list(covers)


def _approved_take_ids(active):
    chosen = {}
    for (step, item), _row in active.items():
        if step == '10' and item and '/' in item:
            clip, take = item.split('/', 1)
            chosen[clip] = max(chosen.get(clip, ''), take)
    return chosen


def list_edits(root):
    root = Path(root).resolve()
    base = safe(root, EDITS_DIR)
    if not base.is_dir():
        return []
    out = []
    for folder in sorted(base.iterdir()):
        if not folder.is_dir() or folder.is_symlink() or not re.fullmatch(EDIT_ID, folder.name):
            continue
        meta = safe(root, f'{EDITS_DIR}/{folder.name}/edit.json')
        if not meta.is_file() or meta.is_symlink():
            continue
        try:
            doc = parse_json(meta.read_text(encoding='utf-8'))
            validate(doc, 'edit_clip')
            out.append(doc)
        except (Refusal, OSError, ValueError):
            continue
    return out


def timeline_edits(root, active, order):
    """Use only owner decisions and frozen coverage for playback and assembly."""
    import edit
    from _undo import retired
    hidden = retired(root)
    drafts = {doc['id']: doc for doc in list_edits(root) if doc['id'] not in hidden}
    decisions = {item: row for (step, item), row in latest(records(root, 'approvals')).items()
                 if step == '11' and item and row['kind'] == 'approve'}
    for eid in sorted(drafts.keys() | decisions.keys()):
        if eid not in decisions:
            yield drafts[eid], 'filled'
            continue
        row = decisions[eid]
        doc = drafts.get(eid, {'id': eid, 'label': eid, 'covers': [], 'origin': '',
                               'file': f'{EDITS_DIR}/{eid}/edit.mp4'})
        try:
            require(('11', eid) in active, 'inactive edit')
            entries = {Path(out['path']).name: out for out in row['outputs']}
            doc = parse_json(edit.frozen(root, entries['edit.json']).read_text())
            doc['file'] = entries['edit.mp4']['path']
            edit.frozen(root, entries['edit.mp4'])
            status = edit_status(doc, order, active, edit.selected_takes(root, active))
            if status == 'approved':
                for cid, take in doc['cover_takes'].items():
                    if take:
                        edit.approved_take(root, active, cid, take)
        except (ValueError, OSError, KeyError):
            status = 'stale'
        yield doc, status


def _stale_edit_details(root, edit_doc, order, active, selected=None):
    """Describe why an approved edit is stale and list Bin keys that can restore its covered takes."""
    from _undo import entries as bin_entries
    covers = edit_doc.get('covers') or []
    reasons = []
    restore_items = []
    if not _contiguous_in_order(covers, order):
        missing = [cid for cid in covers if cid not in order]
        if missing:
            reasons.append(f'covered slot(s) removed: {", ".join(missing)}')
        else:
            reasons.append(f'covered slots {", ".join(covers)} are no longer contiguous')
    current_takes = selected if selected is not None else _approved_take_ids(active)
    recorded = edit_doc.get('cover_takes') or {}
    bin_keys = {key for key, _row in bin_entries(root)}
    for cid in covers:
        cur = current_takes.get(cid)
        rec = recorded.get(cid)
        if cur != rec:
            reasons.append(f'{cid} changed (was {rec or "none"}, now {cur or "empty"})')
            if rec and f'{cid}/{rec}' in bin_keys:
                restore_items.append(f'{cid}/{rec}')
    if not reasons:
        reasons.append('A covered take, route or sequence order changed')
    return '; '.join(reasons), restore_items


def edit_status(edit_doc, order, active, selected=None):
    """Compute effective status of an edit clip per §5 staleness rules."""
    eid = edit_doc['id']
    covers = edit_doc.get('covers') or []
    is_approved = ('11', eid) in active
    if not is_approved:
        return 'filled'
    if not _contiguous_in_order(covers, order):
        return 'stale'
    current_takes = selected if selected is not None else _approved_take_ids(active)
    recorded = edit_doc.get('cover_takes') or {}
    for cid in covers:
        cur = current_takes.get(cid)
        rec = recorded.get(cid)
        if cur != rec:
            return 'stale'
    return 'approved'


def add_edit(root, src_path, covers, label, *, who):
    root = Path(root).resolve()
    src = validate_external_media(str(src_path), 'video', root)
    require(isinstance(covers, list) and covers and all(isinstance(c, str) and re.fullmatch(CLIP, c) for c in covers),
            'covers must be a non-empty list of clip IDs')
    info = clip_order(root)
    require(info['mode'] == 'import', 'edits require import mode')
    order = info['order']
    require(_contiguous_in_order(covers, order),
            f'covers {", ".join(covers)} must be a contiguous run in clip order ({", ".join(order)})')
    lbl = (label or '+'.join(covers)).strip()
    require(bool(lbl), 'label must not be empty')
    with changes.locked(root):
        existing_edits = list_edits(root)
        next_num = max((int(e['id'][1:]) for e in existing_edits), default=0) + 1
        require(next_num <= 99, 'edit limit (E99) exceeded')
        eid = f'E{next_num:02d}'
        rel_video = f'{EDITS_DIR}/{eid}/edit.mp4'
        rel_meta = f'{EDITS_DIR}/{eid}/edit.json'
        vpath = safe(root, rel_video)
        require(not vpath.parent.exists(), 'edit folder already exists')
        from _media_preview import browser_copy
        import tempfile
        vpath.parent.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=vpath.parent.parent) as scratch:
            staged = Path(scratch) / eid
            staged.mkdir()
            shutil.copyfile(src, staged / 'edit.mp4')
            browser_copy(staged / 'edit.mp4')
            staged.rename(vpath.parent)
        dur, frames = probe_video(vpath)
        doc = {
            'id': eid,
            'label': lbl,
            'covers': list(covers),
            'file': rel_video,
            'origin': str(src),
            'duration_s': dur,
            'decoded_frames': frames,
            'status': 'filled',
            'cover_takes': {},
            'alone': False,
        }
        validate(doc, 'edit_clip')
        changes.write_file(
            root, rel_meta, json_bytes(doc),
            base_hash=None, who=who,
            reason=f'add edit {eid} covering {", ".join(covers)}',
        )
    return {'edit': doc}


def approve_slot_or_edit(root, **kwargs):
    import approve
    with approve.lock(root), changes.locked(root):
        return _approve_locked(root, **kwargs)


def _approve_locked(root, *, base_hash=None, slot_id=None, edit_id=None, take=None, owner_note, host='studio', model='owner, in Vibe2 Studio'):
    import approve as approvals_mod
    import takes as takes_mod
    root = Path(root).resolve()
    require(isinstance(owner_note, str) and owner_note.strip(), 'owner_note is required')
    require(bool(slot_id) ^ bool(edit_id), 'provide either slot or edit')

    doc = read_slots(root)
    if slot_id:
        require(slot_id in clip_order(root)['order'], 'unknown clip')
        require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
        check_version(root, slot_id, base_hash)
        folders = takes_mod.take_folders(root, slot_id)
        candidates = [(tid, st, fp) for tid, (st, fp) in folders.items() if st in ('review', 'approved')]
        if take is not None:
            candidates = [candidate for candidate in candidates if candidate[0] == take]
        require(candidates, f'{slot_id} has no take to approve')
        take_id, state, folder = max(candidates, key=lambda x: x[0])
        import edit
        request = parse_json(existing(root, folder.relative_to(root) / 'request.json').read_text())
        validate(request, 'take_request')
        edit.check_request(request, slot_id, take_id, routes.read(root))
        existing(root, folder.relative_to(root) / 'take.mp4')
        rows = records(root, 'approvals')
        if state == 'review':
            res = takes_mod.decide(root, slot_id, take_id, 'approve')
            files = res['files']
        else:
            files = sorted(p.relative_to(root).as_posix() for p in folder.iterdir() if p.is_file())
        item = f'{slot_id}/{take_id}'
        try:
            jobs = records(root, 'jobs')
            approvals_mod.refresh_selections(root, rows)
            expected = approvals_mod.prior_from_state(root, '10', item)
            ns = argparse.Namespace(
                command='approve', step='10', item=item, files=files,
                owner_note=owner_note.strip(), host=host, model=model,
            )
            result = approvals_mod.decision(root, ns, rows, jobs, expected)
        except Exception:
            if state == 'review' and latest(records(root, 'approvals')).get(('10', item)) == latest(rows).get(('10', item)):
                safe(root, f'10_takes/{slot_id}/approved/{take_id}').rename(folder)
            raise
        return {'slot': slot_id, 'take': take_id, 'approval': result}

    # Edit approval
    require(doc, 'edit approvals require import mode')
    require(isinstance(edit_id, str) and re.fullmatch(EDIT_ID, edit_id), 'invalid edit ID')
    from _undo import retired
    require(edit_id not in retired(root), 'restore this edit before approving')
    rel_meta = f'{EDITS_DIR}/{edit_id}/edit.json'
    rel_video = f'{EDITS_DIR}/{edit_id}/edit.mp4'
    meta_path = existing(root, rel_meta)
    existing(root, rel_video)
    doc = parse_json(meta_path.read_text(encoding='utf-8'))
    validate(doc, 'edit_clip')
    if base_hash is not None:
        current = edit_version(root, doc)
        if base_hash != current:
            raise changes.Conflict(current, base_hash)
    active = approvals(records(root, 'approvals'))
    order = clip_order(root, active)['order']
    covers = doc['covers']
    require(_contiguous_in_order(covers, order),
            f'cannot approve {edit_id}: covered slots {", ".join(covers)} are no longer contiguous')
    import edit
    current_takes = edit.selected_takes(root, active)
    for cid in covers:
        if cid in current_takes:
            edit.approved_take(root, active, cid, current_takes[cid])
    for other, status in timeline_edits(root, active, order):
        if other['id'] != edit_id and status == 'approved':
            require(not set(other['covers']).intersection(covers), 'overlapping approved edits')
    cover_takes = {cid: current_takes.get(cid) for cid in covers}
    doc['cover_takes'] = cover_takes
    doc['alone'] = any(v is None for v in cover_takes.values())
    doc['status'] = 'approved'
    doc['approved_at'] = changes.timestamp()
    doc['owner_note'] = owner_note.strip()
    validate(doc, 'edit_clip')
    with changes.locked(root):
        base = changes.current_hash(root, rel_meta)
        changes.write_file(
            root, rel_meta, json_bytes(doc),
            base_hash=base, who={'host': host},
            reason=f'approve edit {edit_id}',
        )
    with changes.locked(root):
        rows = records(root, 'approvals')
        jobs = records(root, 'jobs')
        approvals_mod.refresh_selections(root, rows)
        expected = approvals_mod.prior_from_state(root, '11', edit_id)
        ns = argparse.Namespace(
            command='approve', step='11', item=edit_id, files=[rel_meta, rel_video],
            owner_note=owner_note.strip(), host=host, model=model,
        )
        result = approvals_mod.decision(root, ns, rows, jobs, expected)
    return {'edit': edit_id, 'approval': result}


def collect_slots_data(root, active=None, route_data=None):
    """Build the §2 `slots` payload for build_studio.collect() in both import and pipeline modes."""
    import takes as takes_mod
    root = Path(root).resolve()
    if active is None:
        active = approvals(records(root, 'approvals'))
    if route_data is None:
        route_data = routes.read(root)
    info = clip_order(root, active)
    mode = info['mode']
    order = info['order']
    slots_doc = info['slots']
    board = info['board']
    fps = (slots_doc.get('fps', 24) if slots_doc else (board.get('fps', 24) if board else 24))
    reqs = read_requests(root)
    req_by_slot = {}
    for r in reqs:
        sid = r.get('slot')
        if sid:
            req_by_slot.setdefault(sid, []).append({
                'kind': r.get('kind'),
                'image': r.get('image'),
                'time': r.get('time'),
            })
    import edit
    try:
        approved_takes = edit.selected_takes(root, active)
    except (OSError, ValueError):
        approved_takes = _approved_take_ids(active)
    approval_rows = records(root, 'approvals')
    import _undo
    superseded = {key for key, event in _undo.entries(root)
                  if event['step'] == '10' and event['kind'] == 'preserve'}
    discarded = {row['item'] for row in approval_rows
                 if row['kind'] in ('discard', 'reject') and row['step'] == '10' and row['item']}
    board_notes = ({c['clip']: c.get('note', '') for c in board.get('clip_plan', [])}
                   if board else {})
    slot_rows = []
    for cid in order:
        meta = (slots_doc['slots'].get(cid, {}) if slots_doc else {})
        label = meta.get('label', '') or board_notes.get(cid, '')
        folders = takes_mod.take_folders(root, cid)
        folders = {tid: value for tid, value in folders.items()
                   if value[0] != 'review' or f'{cid}/{tid}' not in superseded}
        app_take = approved_takes.get(cid)
        chosen_take = None
        chosen_state = None
        chosen_dir = None
        restored = {row['item'].split('/')[-1] for row in approval_rows
                    if row['kind'] == 'restore' and row['step'] == '10'
                    and (row.get('item') or '').startswith(cid + '/')}
        if app_take in folders and not any(st == 'review' and (t > app_take or t in restored)
                                           for t, (st, _) in folders.items()):
            chosen_take = app_take
            chosen_state, chosen_dir = folders[app_take]
        else:
            review_or_app = [(tid, st, fp) for tid, (st, fp) in folders.items() if st in ('approved', 'review')]
            if not app_take:
                last = max((item.split('/')[-1] for item in discarded if item.startswith(cid + '/')), default='')
                review_or_app = [entry for entry in review_or_app if entry[0] > last or entry[0] in restored]
            if review_or_app:
                chosen_take, chosen_state, chosen_dir = max(review_or_app,
                    key=lambda candidate: (candidate[1] == 'review' and candidate[0] in restored, candidate[0]))

        clip_obj = None
        source = None
        if chosen_dir is not None:
            chosen_dir = safe(root, chosen_dir.relative_to(root))
            vfile = safe(root, (chosen_dir / 'take.mp4').relative_to(root))
            rfile = safe(root, (chosen_dir / 'request.json').relative_to(root))
            req_doc = parse_json(rfile.read_text(encoding='utf-8')) if rfile.is_file() else {}
            t_route = req_doc.get('route') or routes.for_clip(route_data, cid)
            source = 'imported' if t_route == 'imported' else 'generated'
            dur_s, _ = probe_video(vfile)
            if dur_s is None and req_doc.get('decoded_frames'):
                dur_s = round(req_doc['decoded_frames'] / fps, 3)
            clip_obj = {
                'file': (vfile.with_name('browser.mp4') if vfile.with_name('browser.mp4').is_file() else vfile).relative_to(root).as_posix(),
                'take': chosen_take,
                'origin': req_doc.get('origin') or req_doc.get('source_name') or vfile.name,
                'duration_s': dur_s,
                'has_audio': edit.has_audio(vfile) if source == 'imported' else False,
            }
            if app_take and chosen_take == app_take:
                cur_route = routes.for_clip(route_data, cid)
                status = 'stale' if (req_doc.get('route') and req_doc.get('route') != cur_route) else 'approved'
            else:
                status = 'filled'
        else:
            status = 'empty'

        if slots_doc is not None:
            images = [
                {
                    'id': img['id'],
                    'role': img['role'],
                    'file': img.get('file'),
                    'status': img.get('status', 'filled' if img.get('file') else 'empty'),
                }
                for img in meta.get('images', [])
            ]
        else:
            ff = safe(root, f'09_first_frames/{cid}/first_frame.png')
            if ff.is_file() and not ff.is_symlink():
                images = [{
                    'id': f'{cid}-I1',
                    'role': 'first_frame',
                    'file': f'09_first_frames/{cid}/first_frame.png',
                    'status': 'approved' if ('09', cid) in active else 'filled',
                }]
            else:
                images = []

        playback = clip_obj
        if chosen_take != app_take and app_take in folders:
            video = folders[app_take][1] / 'take.mp4'
            preview = video.with_name('browser.mp4')
            duration, _ = probe_video(video)
            playback = dict(file=(preview if preview.is_file() else video).relative_to(root).as_posix(),
                            take=app_take, duration_s=duration, has_audio=edit.has_audio(video))

        slot_rows.append({
            'id': cid,
            'version': slot_version(root, cid),
            'label': label,
            'status': status,
            'source': source,
            'clip': clip_obj,
            'playback': playback,
            'images': images,
            'requests': req_by_slot.get(cid, []),
        })

    edits_rows = []
    try:
        selected = edit.selected_takes(root, active)
    except (OSError, ValueError):
        selected = {}
    for ed, st in timeline_edits(root, active, order):
        dur = ed.get('duration_s')
        if dur is None:
            vpath = safe(root, ed['file'])
            dur, _ = probe_video(vpath)
        preview = safe(root, f"{EDITS_DIR}/{ed['id']}/browser.mp4")
        if st == 'stale':
            reason, restore_items = _stale_edit_details(root, ed, order, active, selected)
        else:
            reason, restore_items = '', []
        edits_rows.append({
            'id': ed['id'],
            'version': edit_version(root, ed),
            'label': ed['label'],
            'file': preview.relative_to(root).as_posix() if preview.is_file() else ed['file'],
            'covers': ed['covers'],
            'status': st,
            'reason': reason,
            'restore_items': restore_items,
            'origin': ed.get('origin'),
            'duration_s': dur,
        })

    return {
        'mode': mode,
        'fps': fps,
        'width': (slots_doc or {}).get('width'),
        'height': (slots_doc or {}).get('height'),
        'slots': slot_rows,
        'edits': edits_rows,
    }

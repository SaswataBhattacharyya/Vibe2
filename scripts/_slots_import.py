"""Shared import-mode slot board, clip-order resolver, and edit-clip helpers (§2–§5).

One function (clip_order) decides clip order: 07_clips/slots.json in import mode,
approved 03_shotboard/shotboard.json in pipeline mode. Nothing reads both.
"""
import argparse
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
             '-show_entries', 'stream=nb_frames,r_frame_rate,duration:format=duration',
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


def validate_external_media(path, kind):
    """Validate an external file for fill/edit: regular file, never a symlink, video/image ext."""
    require(isinstance(path, str) and path.strip(), 'path is required')
    raw = Path(path.strip()).expanduser()
    try:
        st = os.lstat(raw)
    except OSError as error:
        raise Refusal(f'missing file: {path}') from error
    require(not stat.S_ISLNK(st.st_mode), f'refusing symlink: {path}')
    require(stat.S_ISREG(st.st_mode), f'not a regular file: {path}')
    exts = VIDEO_EXTS if kind == 'video' else IMAGE_EXTS
    require(raw.suffix.lower() in exts,
            f'unsupported {kind} file type {raw.suffix or "(none)"}: expected {", ".join(exts)}')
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
    doc = parse_json(path.read_text(encoding='utf-8'))
    validate(doc, 'slots')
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


def init_import_slots(root, *, fps=24):
    """Initialize 07_clips/slots.json and 07_clips/route.json for a start='import' production."""
    root = Path(root).resolve()
    doc = {'mode': 'import', 'fps': int(fps), 'order': [], 'slots': {}}
    validate(doc, 'slots')
    atomic(safe(root, SLOTS_FILE), json_bytes(doc))
    route_doc = {'default': 'imported', 'clips': {}}
    validate(route_doc, 'route')
    atomic(safe(root, routes.FILE), json_bytes(route_doc))
    return doc


def _reopen_step07_if_approved(root, *, host='studio', model='owner, in Vibe2 Studio', reason='slot list edited'):
    import approve as approvals_mod
    with approvals_mod.lock(root):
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
    return max(used, default=0) + 1


def insert_slots(root, after=None, count=1, *, who, host='studio', model='owner, in Vibe2 Studio'):
    root = Path(root).resolve()
    require(isinstance(count, int) and 1 <= count <= 50, 'count must be an integer between 1 and 50')
    with changes.locked(root):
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
        base = changes.current_hash(root, SLOTS_FILE)
        changes.write_file(
            root, SLOTS_FILE, json_bytes(doc),
            base_hash=base, who=who,
            reason=f'insert slot(s) {", ".join(new_ids)}',
        )
    _reopen_step07_if_approved(root, host=host, model=model, reason=f'Inserted slot(s) {", ".join(new_ids)}')
    return {'slots': new_ids, 'order': doc['order']}


def remove_slot(root, slot_id, *, who, host='studio', model='owner, in Vibe2 Studio'):
    import takes as takes_mod
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    with changes.locked(root):
        doc = read_slots(root)
        require(doc is not None, 'slots.json is only editable in import mode')
        require(slot_id in doc['slots'], f'unknown slot: {slot_id}')
        require(not takes_mod.take_folders(root, slot_id),
                f'cannot remove {slot_id}: slot already has takes')
        slot_entry = doc['slots'][slot_id]
        require(not any(img.get('file') for img in slot_entry.get('images', [])),
                f'cannot remove {slot_id}: slot has filled image(s)')
        ff_dir = safe(root, f'09_first_frames/{slot_id}')
        if ff_dir.is_dir():
            require(not any(ff_dir.iterdir()), f'cannot remove {slot_id}: slot has files in 09_first_frames/{slot_id}')
        doc['order'] = [cid for cid in doc['order'] if cid != slot_id]
        del doc['slots'][slot_id]
        validate(doc, 'slots')
        base = changes.current_hash(root, SLOTS_FILE)
        changes.write_file(
            root, SLOTS_FILE, json_bytes(doc),
            base_hash=base, who=who,
            reason=f'remove empty slot {slot_id}',
        )
    _reopen_step07_if_approved(root, host=host, model=model, reason=f'Removed empty slot {slot_id}')
    return {'removed': slot_id, 'order': doc['order']}


def add_image_slot(root, slot_id, role='first_frame', *, who):
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    require(role in ('first_frame', 'reference'), 'role must be first_frame or reference')
    with changes.locked(root):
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
        base = changes.current_hash(root, SLOTS_FILE)
        changes.write_file(
            root, SLOTS_FILE, json_bytes(doc),
            base_hash=base, who=who,
            reason=f'add {role} image slot {img_id}',
        )
    return {'image': entry}


def fill_slot(root, slot_id, src_path, *, image_id=None, origin=None, who):
    import takes as takes_mod
    root = Path(root).resolve()
    require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
    if image_id:
        require(isinstance(image_id, str) and re.fullmatch(IMAGE_ID, image_id), 'invalid image slot ID')
        src = validate_external_media(str(src_path), 'image')
        with changes.locked(root):
            doc = read_slots(root)
            require(doc is not None, 'slots.json is only editable in import mode')
            require(slot_id in doc['slots'], f'unknown slot: {slot_id}')
            imgs = doc['slots'][slot_id].get('images', [])
            entry = next((item for item in imgs if item['id'] == image_id), None)
            require(entry is not None, f'unknown image slot: {image_id}')
            rel = f'09_first_frames/{slot_id}/{image_id}{src.suffix.lower()}'
            dest = safe(root, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic(dest, src.read_bytes())
            entry['file'] = rel
            entry['status'] = 'filled'
            entry['origin'] = origin or str(src)
            validate(doc, 'slots')
            base = changes.current_hash(root, SLOTS_FILE)
            changes.write_file(
                root, SLOTS_FILE, json_bytes(doc),
                base_hash=base, who=who,
                reason=f'fill image slot {image_id}',
            )
        return {'slot': slot_id, 'image': entry}

    # Clip fill -> takes.file_take (copies into a new take; original never moved or changed)
    src = validate_external_media(str(src_path), 'video')
    report = takes_mod.file_take(root, slot_id, src, origin=origin or str(src))
    with changes.locked(root):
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


def edit_status(edit_doc, order, active):
    """Compute effective status of an edit clip per §5 staleness rules."""
    eid = edit_doc['id']
    covers = edit_doc.get('covers') or []
    is_approved = (('11', eid) in active) or (edit_doc.get('status') == 'approved')
    if not is_approved:
        return 'filled'
    if not _contiguous_in_order(covers, order):
        return 'stale'
    current_takes = _approved_take_ids(active)
    recorded = edit_doc.get('cover_takes') or {}
    for cid in covers:
        cur = current_takes.get(cid)
        rec = recorded.get(cid)
        if cur != rec:
            return 'stale'
    return 'approved'


def add_edit(root, src_path, covers, label, *, who):
    root = Path(root).resolve()
    src = validate_external_media(str(src_path), 'video')
    require(isinstance(covers, list) and covers and all(isinstance(c, str) and re.fullmatch(CLIP, c) for c in covers),
            'covers must be a non-empty list of clip IDs')
    info = clip_order(root)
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
        vpath.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, vpath)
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


def approve_slot_or_edit(root, *, slot_id=None, edit_id=None, owner_note, host='studio', model='owner, in Vibe2 Studio'):
    import approve as approvals_mod
    import takes as takes_mod
    root = Path(root).resolve()
    require(isinstance(owner_note, str) and owner_note.strip(), 'owner_note is required')
    require(bool(slot_id) ^ bool(edit_id), 'provide either slot or edit')

    if slot_id:
        require(isinstance(slot_id, str) and re.fullmatch(CLIP, slot_id), 'invalid slot ID')
        folders = takes_mod.take_folders(root, slot_id)
        candidates = [(tid, st, fp) for tid, (st, fp) in folders.items() if st in ('review', 'approved')]
        require(candidates, f'{slot_id} has no take to approve')
        take_id, state, folder = max(candidates, key=lambda x: x[0])
        if state == 'review':
            res = takes_mod.decide(root, slot_id, take_id, 'approve')
            files = res['files']
        else:
            files = sorted(p.relative_to(root).as_posix() for p in folder.iterdir() if p.is_file())
        item = f'{slot_id}/{take_id}'
        with approvals_mod.lock(root):
            rows = records(root, 'approvals')
            jobs = records(root, 'jobs')
            approvals_mod.refresh_selections(root, rows)
            expected = approvals_mod.prior_from_state(root, '10', item)
            ns = argparse.Namespace(
                command='approve', step='10', item=item, files=files,
                owner_note=owner_note.strip(), host=host, model=model,
            )
            result = approvals_mod.decision(root, ns, rows, jobs, expected)
        return {'slot': slot_id, 'take': take_id, 'approval': result}

    # Edit approval
    require(isinstance(edit_id, str) and re.fullmatch(EDIT_ID, edit_id), 'invalid edit ID')
    rel_meta = f'{EDITS_DIR}/{edit_id}/edit.json'
    rel_video = f'{EDITS_DIR}/{edit_id}/edit.mp4'
    meta_path = existing(root, rel_meta)
    existing(root, rel_video)
    doc = parse_json(meta_path.read_text(encoding='utf-8'))
    validate(doc, 'edit_clip')
    active = approvals(records(root, 'approvals'))
    order = clip_order(root, active)['order']
    covers = doc['covers']
    require(_contiguous_in_order(covers, order),
            f'cannot approve {edit_id}: covered slots {", ".join(covers)} are no longer contiguous')
    current_takes = _approved_take_ids(active)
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
    with approvals_mod.lock(root):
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
    approved_takes = _approved_take_ids(active)
    board_notes = ({c['clip']: c.get('note', '') for c in board.get('clip_plan', [])}
                   if board else {})
    slot_rows = []
    for cid in order:
        meta = (slots_doc['slots'].get(cid, {}) if slots_doc else {})
        label = meta.get('label', '') or board_notes.get(cid, '')
        folders = takes_mod.take_folders(root, cid)
        app_take = approved_takes.get(cid)
        chosen_take = None
        chosen_state = None
        chosen_dir = None
        if app_take and app_take in folders:
            chosen_take = app_take
            chosen_state, chosen_dir = folders[app_take]
        else:
            review_or_app = [(tid, st, fp) for tid, (st, fp) in folders.items() if st in ('approved', 'review')]
            if review_or_app:
                chosen_take, chosen_state, chosen_dir = max(review_or_app, key=lambda x: x[0])

        clip_obj = None
        source = None
        if chosen_dir is not None:
            vfile = chosen_dir / 'take.mp4'
            rfile = chosen_dir / 'request.json'
            req_doc = parse_json(rfile.read_text(encoding='utf-8')) if rfile.is_file() else {}
            t_route = req_doc.get('route') or routes.for_clip(route_data, cid)
            source = 'imported' if t_route == 'imported' else 'generated'
            dur_s, _ = probe_video(vfile)
            if dur_s is None and req_doc.get('decoded_frames'):
                dur_s = round(req_doc['decoded_frames'] / fps, 3)
            clip_obj = {
                'file': vfile.relative_to(root).as_posix(),
                'take': chosen_take,
                'origin': req_doc.get('origin') or req_doc.get('source_name') or vfile.name,
                'duration_s': dur_s,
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

        slot_rows.append({
            'id': cid,
            'label': label,
            'status': status,
            'source': source,
            'clip': clip_obj,
            'images': images,
            'requests': req_by_slot.get(cid, []),
        })

    edits_rows = []
    for ed in list_edits(root):
        st = edit_status(ed, order, active)
        dur = ed.get('duration_s')
        if dur is None:
            vpath = safe(root, ed['file'])
            dur, _ = probe_video(vpath)
        edits_rows.append({
            'id': ed['id'],
            'label': ed['label'],
            'file': ed['file'],
            'covers': ed['covers'],
            'status': st,
            'origin': ed.get('origin'),
            'duration_s': dur,
        })

    return {
        'mode': mode,
        'fps': fps,
        'slots': slot_rows,
        'edits': edits_rows,
    }

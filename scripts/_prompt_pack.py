"""Reference packs and external results for Studio prompt cards."""
from contextlib import contextmanager
from math import gcd
import hashlib
import os
from pathlib import PurePosixPath
import re
import shutil
import stat
from zipfile import ZIP_STORED, ZipFile

import clips
from _production import approvals, atomic, safe, working
from _schema import Refusal, parse_json, require

IMAGE = {'.png', '.jpg', '.jpeg', '.webp'}
SHEET_KIND = {'CHR': 'character', 'PRP': 'prop', 'SET': 'location'}
SHEET = r'04_bible/(character|prop|location)/([A-Za-z0-9_]+)/prompt\.md'
PANEL = r'05_storyboard/(P[0-9]{3})\.prompt\.md'
FIRST = r'09_first_frames/(C[0-9]{2})/first_frame\.prompt\.md'
CLIP = r'10_takes/(C[0-9]{2})/h3\.prompt\.txt'


def reference(root, path, label, kind, why):
    name = PurePosixPath(path).name if path else 'Unspecified file'
    status = 'missing'
    if path:
        try:
            target = safe(root, path)
            status = 'ready' if target.is_file() else 'missing'
        except (Refusal, OSError, RuntimeError):
            status = 'refused'
    return dict(path=path if status != 'refused' else None,
                name=name, label=label, kind=kind, why=why, status=status,
                image=PurePosixPath(name).suffix.lower() in IMAGE)


def sheet_images(root, rows):
    selected = {}
    for (step, item), row in approvals(rows).items():
        if step != '06' or row['kind'] != 'select' or not item:
            continue
        choice = next((entry for entry in row['outputs'] if entry['path'].endswith('/selected.json')), None)
        if choice:
            try:
                doc = parse_json(safe(root, choice['path']).read_text(encoding='utf-8'))
                path = doc['file']
                # Prefer the exact image frozen with this selection.
                selected[item] = next((entry['path'] for entry in row['outputs']
                                       if working(entry['path']) == path), path)
            except (Refusal, OSError, ValueError, KeyError):
                continue
    return selected


def from_trace(root, trace, selected):
    sources = dict.fromkeys(source for line in (trace or {}).get('lines', []) for source in line['sources'])
    refs = []
    for source in sources:
        if source in selected:
            kind = SHEET_KIND.get(source.split('_', 1)[0], 'image')
            refs.append(reference(root, selected[source], f'<Picture {len(refs) + 1}>', kind, source))
    return refs


def from_clip(root, document):
    refs = []
    for entry in (document or {}).get('references', []):
        label = entry.get('label', '')
        match = re.fullmatch(r'<(Picture|Video|Audio) [1-9][0-9]*>', label)
        if match:
            kind = entry.get('kind') or {'Picture': 'first_frame', 'Video': 'guide', 'Audio': 'audio'}[match[1]]
            refs.append(reference(root, entry.get('file'), label, kind, entry.get('why') or entry.get('role', '')))
    return refs


def add_packs(root, items, *, rows, board, slots, refs, route, stale, state):
    selected = sheet_images(root, rows)
    try:
        plan = clips.plan(root)
    except (Refusal, OSError, KeyError, ValueError):
        plan = {'fps': board.get('fps') or slots.get('fps') or 24, 'clips': []}
    lengths = {entry['clip']: entry for entry in plan['clips']}
    width, height = slots.get('width') or 1344, slots.get('height') or 768
    divisor = gcd(width, height)
    for item in items:
        path = item['prompt']
        clip = re.fullmatch(CLIP, path)
        first = re.fullmatch(FIRST, path)
        panel = re.fullmatch(PANEL, path)
        sheet = re.fullmatch(SHEET, path)
        drop = item.get('drop')
        identifier = item['item']
        if clip:
            identifier = clip[1]
            drop = {'slot': identifier, 'media': 'video'}
        elif first:
            identifier = first[1]
            drop = {'media': 'image', 'path': f'09_first_frames/{identifier}/first_frame.png'}
        elif panel:
            identifier = panel[1]
            drop = {'media': 'image', 'path': f'05_storyboard/{identifier}.png'}
        elif sheet:
            identifier = sheet[2]
            drop = {'media': 'image', 'path': str(PurePosixPath(path).parent / 'candidates' / 'external.png')}
        item['item'] = identifier
        mode = lengths.get(identifier, {}).get('route') or route['clips'].get(identifier, route['default'])
        is_clip = bool(clip or (drop and drop['media'] == 'video'))
        video = is_clip or item['target'] == 'blender'
        audio = item['target'] == 'bgm'
        document = None
        if is_clip:
            kind = {'direct_h3': 'clip prompt (H3 direct)', 'blender': 'clip prompt (Blender-guided)',
                    'imported': 'clip prompt (Sequence)'}.get(mode, 'clip prompt')
            documents = refs.get(identifier, {})
            document = documents.get('direct' if mode == 'direct_h3' else 'blender' if mode == 'blender' else '')
            bring = from_clip(root, document) if mode in ('direct_h3', 'blender') else from_trace(root, item['trace'], selected)
        else:
            kind = (f'{sheet[1]} sheet prompt' if sheet else 'storyboard panel prompt' if panel else
                    'first-frame prompt' if first else 'image prompt (Sequence)' if drop else
                    {'blender': 'Blender guide prompt', 'bgm': 'music prompt'}.get(item['target'], 'image prompt'))
            bring = from_trace(root, item['trace'], selected)
        fps = plan['fps']
        frames = lengths.get(identifier, {}).get('request_frames') or (document or {}).get('request_frames')
        make = 'audio' if audio else f'{"video" if video else "image"}, {width}×{height}, {width // divisor}:{height // divisor}'
        if video:
            make += f', {fps} fps'
            if frames:
                make += f', {frames} frames ({frames / fps:.2f} s)'
        step = '10' if is_clip else '09' if first or (drop and 'slot' in drop) else '04' if sheet else '05'
        def affects_prompt(row):
            ref = row.get('path') or row.get('file')
            if ref and working(ref) == path:
                return True
            return str(row.get('step')) == step and row.get('item') in (None, identifier)

        stale_match = any(affects_prompt(row) for row in [*stale.get('items', []), *state.get('stale', [])])
        item.update(kind=kind, make=make, bring=bring, drop=drop, stale=bool(item['trace_stale'] or stale_match))
        if drop and drop.get('slot'):
            from _slots_import import slot_version
            item['version'] = slot_version(root, drop['slot'])
        if drop and drop.get('path'):
            try:
                result = safe(root, drop['path'])
                from _changes import current_hash
                item['version'] = current_hash(root, drop['path']) or 'missing'
                if result.is_file():
                    item['external_result'] = drop['path']
            except Refusal:
                item['drop'] = None


@contextmanager
def open_reference(root, ref):
    """Open only a regular file below root, refusing links at every component."""
    rel = ref.get('path')
    require(rel, 'reference has no file')
    parts = safe(root, rel).relative_to(root).parts
    flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        with os.fdopen(os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=directory), 'rb') as source:
            require(stat.S_ISREG(os.fstat(source.fileno()).st_mode), 'reference is not a regular file')
            yield source
    finally:
        os.close(directory)


def zip_references(root, bring, target):
    with ZipFile(target, 'w', compression=ZIP_STORED) as archive:
        for ref in bring:
            if ref['status'] != 'ready':
                continue
            name = f"{ref['label'][1:-1]} - {ref['kind']} - {ref['name']}"
            name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', name)
            with open_reference(root, ref) as source, archive.open(name, 'w', force_zip64=True) as dest:
                shutil.copyfileobj(source, dest)


def import_result(root, drop, source, *, tool, filename, who, base_hash=None):
    """File a drop using the same validation and storage as Sequence."""
    import subprocess
    import approve
    import timing
    import _changes as changes
    import _slots_import as sequence

    if 'slot' in drop:
        return sequence.fill_slot(root, drop['slot'], source, image_id=drop.get('image'),
                                  origin='external', tool=tool, source_name=filename, who=who, base_hash=base_hash)
    rel = drop['path']
    result = safe(root, rel)
    source = sequence.validate_external_media(str(source), 'image', root)
    original = image_bytes = source.read_bytes()
    if source.suffix.lower() != '.png':
        try:
            converted = subprocess.run(
                [timing.audio_tool('path'), '-nostdin', '-v', 'error', '-protocol_whitelist', 'file',
                 '-format_whitelist', 'jpeg_pipe,webp_pipe,image2', '-i', str(source),
                 '-frames:v', '1', '-c:v', 'png', '-f', 'image2pipe', 'pipe:1'],
                capture_output=True, timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Refusal('could not convert image to PNG') from error
        require(converted.returncode == 0 and converted.stdout.startswith(b'\x89PNG'), 'could not convert image to PNG')
        image_bytes = converted.stdout
    with approve.lock(root), changes.locked(root):
        current = changes.current_hash(root, rel) or 'missing'
        if base_hash is not None and current != base_hash:
            raise changes.Conflict(current, base_hash)
        if source.suffix.lower() != '.png':
            name = hashlib.sha256(original).hexdigest() + source.suffix.lower()
            saved = safe(root, result.parent.relative_to(root) / 'originals' / name)
            saved.parent.mkdir(parents=True, exist_ok=True)
            if not saved.exists():
                atomic(saved, original)
        sequence.save_image(root, image_bytes, rel, previous=rel if result.is_file() else None,
                            history=f'{result.parent.relative_to(root).as_posix()}/history', item=rel, who=who)
        description = f'Imported external image {filename}'
        if tool:
            description += f' from {tool}'
        changes.record(root, rel, who=who, reason=description)
    return {'file': rel, 'origin': 'external'}

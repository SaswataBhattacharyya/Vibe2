"""Timeline audio placement in seconds, shared by Studio and FFmpeg post."""
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

import _changes as changes
from _production import existing, json_bytes, safe
from _schema import parse_json, require

FILE = '12_audio/timeline.json'
KINDS = {'dialogue', 'sfx', 'music'}
EXTENSIONS = {'.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac'}


def read(root):
    path = safe(root, FILE)
    return parse_json(path.read_text()) if path.is_file() else {'tracks': [], 'muted': []}


def hash_now(root):
    return changes.current_hash(root, FILE)


def save(root, doc, reason, base):
    return changes.write_file(root, FILE, json_bytes(doc), base_hash=base,
                              who={'host': 'studio'}, reason=reason)


def duration(path):
    from timing import audio_tool
    result = subprocess.run([audio_tool('ffprobe'), '-v', 'error', '-protocol_whitelist', 'file',
                             '-format_whitelist', 'wav,mp3,mov,flac,ogg,aac', '-select_streams', 'a:0',
                             '-show_entries', 'stream=duration:format=duration', '-of', 'json', str(path)],
                            capture_output=True, text=True, timeout=20)
    require(result.returncode == 0, 'cannot read audio')
    data = parse_json(result.stdout)
    require(data.get('streams'), 'no audio stream')
    value = float(data['streams'][0].get('duration', data.get('format', {}).get('duration', 0)))
    require(math.isfinite(value) and value > 0, 'audio duration is unavailable')
    return value


def add(root, source, kind, at, label):
    from _undo import evidence, rebuild
    require(kind in KINDS, 'unknown sound track')
    at = number(at, 0, 86400)
    source = Path(source)
    require(source.suffix.lower() in EXTENSIONS, 'unsupported audio file')
    length = duration(source)
    identifier = uuid.uuid4().hex
    rel = f'12_audio/timeline/{identifier}{source.suffix.lower()}'
    target = safe(root, rel)
    import approve
    with approve.lock(root), changes.locked(root):
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            staged = Path(temp) / target.name
            shutil.copyfile(source, staged)
            require(staged.stat().st_size == source.stat().st_size, 'audio source changed during copy')
            staged.rename(target)
        doc = read(root)
        row = dict(id=identifier, kind=kind, file=rel, label=label, start=at, trim_in=0,
                   trim_out=length, duration=length, gain_db=-12 if kind == 'music' else 0,
                   sha256=evidence(root, rel)['sha256'])
        doc['tracks'].append(row)
        save(root, doc, 'add timeline sound', hash_now(root))
        rebuild(root)
    return row


def number(value, low, high):
    require(type(value) in (int, float) and math.isfinite(value) and low <= value <= high,
            f'value must be between {low} and {high}')
    return value


def update(root, body):
    import approve
    from _undo import event, evidence, rebuild
    with approve.lock(root), changes.locked(root):
        base = body.get('base_hash')
        if base != hash_now(root):
            raise changes.Conflict(hash_now(root), base)
        doc = read(root)
        operation = body.get('action')
        if operation == 'mute':
            import _slots_import
            clip = body.get('clip')
            require(clip in _slots_import.clip_order(root)['order'], 'unknown clip')
            require(type(body.get('muted')) is bool, 'mute value must be boolean')
            muted = set(doc['muted'])
            if body['muted']:
                muted.add(clip)
            else:
                muted.discard(clip)
            doc['muted'] = sorted(muted)
        else:
            row = next((row for row in doc['tracks'] if row['id'] == body.get('id')), None)
            require(row is not None, 'sound is no longer on the timeline')
            if operation == 'remove':
                reason = body.get('reason')
                require(isinstance(reason, str) and reason.strip(), 'a reason is required')
                from _production import atomic
                history = f"12_audio/timeline/{row['id']}-{uuid.uuid4().hex}.json"
                atomic(safe(root, history), json_bytes(row))
                event(root, 'preserve', '12', row['id'], reason.strip(),
                      [evidence(root, history), {'path': row['file'], 'sha256': row['sha256']}])
                doc['tracks'].remove(row)
            else:
                require(operation == 'place', 'unknown sound action')
                for key, low, high in [('start', 0, 86400), ('trim_in', 0, row['duration']),
                                       ('trim_out', 0, row['duration']), ('gain_db', -60, 12)]:
                    row[key] = number(body.get(key, row[key]), low, high)
                require(row['trim_in'] < row['trim_out'], 'trim ends must leave some audio')
        save(root, doc, 'update timeline sound', base)
        rebuild(root)


def restore_track(root, row):
    doc = read(root)
    require(all(track['id'] != row['id'] for track in doc['tracks']), 'sound is already on the timeline')
    existing(root, row['file'])
    doc['tracks'].append(row)
    save(root, doc, 'restore timeline sound', hash_now(root))

"""Read production paths, snapshots and logs using shared conventions."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path, PurePosixPath

from _schema import Refusal, parse_json, validate

STEPS = {
    '01': ('00_brief', '01_direction'), '02': ('02_screenplay',),
    '03': ('03_shotboard',), '04': ('04_bible',), '05': ('05_storyboard',),
    '06': ('04_bible', '05_storyboard'), '07': ('07_audio',),
    '08': ('08_blender',), '09': ('09_clips',), '10': ('09_clips',),
    '11': ('10_takes',), '12': ('11_edit',),
}
POSITIVE = {'approve', 'select'}
CLIP = r'C[0-9]{2}'
TAKE = r'T[0-9]{3}'
SHEET = r'(?:CHR|PRP|SET)_[A-Za-z0-9_]+'
PANEL = r'P[0-9]{3}'


def safe(root, name):
    text = str(name)
    path = PurePosixPath(text)
    if (not path.parts or path.is_absolute() or '\\' in text or '\x00' in text or
            re.match(r'^[A-Za-z]:', text) or '..' in path.parts):
        raise Refusal(f'invalid production-relative path: {text}')
    candidate = root.joinpath(*path.parts)
    if not candidate.resolve().is_relative_to(root) or any(
            current.is_symlink() for current in (candidate, *candidate.parents)
            if current != root and current.is_relative_to(root)):
        raise Refusal(f'linked or escaping production path: {text}')
    return candidate


def existing(root, name):
    path = safe(root, name)
    if not path.is_file():
        raise Refusal(f'missing file: {name}')
    return path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(data):
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode()


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(dir=path.parent, prefix='.vibe2-')
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def records(root, name):
    path = safe(root, 'log/' + name + '.jsonl')
    kind = {'approvals': 'approval_line', 'jobs': 'job_line'}[name]
    rows = []
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            row = parse_json(line)
            validate(row, kind)
            rows.append(row)
    return rows


def working(name):
    path = PurePosixPath(name)
    parts = path.parts
    if 'rev' in parts:
        index = parts.index('rev')
        return PurePosixPath(*parts[:index], *parts[index + 2:]).as_posix()
    return name


def latest(rows):
    return {(row['step'], row['item']): row for row in rows}


def approvals(rows):
    active = {}
    for row in sorted(latest(rows).values(), key=lambda row: row['step']):
        if row['kind'] not in POSITIVE:
            continue
        paths = {entry['path']: entry['sha256']
                 for decision in active.values() for entry in decision['outputs']}
        if not all(paths.get(entry['path']) == entry['sha256'] for entry in row['inputs']):
            continue
        active[(row['step'], row['item'])] = row
    return active


if __name__ == '__main__':
    import argparse

    argparse.ArgumentParser(description=__doc__).parse_args()

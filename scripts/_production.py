"""Read production paths, snapshots and logs using shared conventions."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path, PurePosixPath

from _schema import Refusal, parse_json, require, validate

STEPS = {
    '01': ('00_brief', '01_direction'), '02': ('02_screenplay',),
    '03': ('03_shotboard',), '04': ('04_bible',), '05': ('05_storyboard',),
    '06': ('04_bible', '05_storyboard'), '07': ('07_clips',),
    '08': ('08_blender',), '09': ('09_first_frames',), '10': ('10_takes',),
    '11': ('11_edit',), '12': ('12_audio',),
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


DELIVERABLES = frozenset({'11_edit/locked_cut.mp4', '11_edit/cue_sheet.json',
                          '12_audio/final.mp4', '12_audio/mix.wav'})


def output_path(root, name, *, official=None, suffix=None):
    """Where a tool may write a media output.

    Never inside a frozen revision (rev/<NNN>/). An official output (the locked cut, the final
    film) is written only at its own path; any other output, such as a preview, never at the path
    of an official deliverable. Paths are compared after normalising (./, //).
    """
    path = safe(root, name)
    relative = PurePosixPath(path.relative_to(root).as_posix())
    require('rev' not in relative.parts, f'{relative} is inside a frozen revision')
    if official is not None:
        require(relative.as_posix() == official, f'this output is always written to {official}')
    else:
        require(relative.as_posix() not in DELIVERABLES,
                f'{relative} is an official deliverable: a preview cannot write it')
    require(suffix is None or path.suffix.lower() == suffix, f'output must be a {suffix} file')
    return path


def existing(root, name):
    path = safe(root, name)
    if not path.is_file():
        raise Refusal(f'missing file: {name}')
    return path


def approved_file(root, active, step, name):
    for (number, _), row in active.items():
        if number == step:
            for entry in row['outputs']:
                if working(entry['path']) == name:
                    return existing(root, entry['path'])
    return None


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


HOSTS = ('claude-code', 'claude-desktop', 'codex', 'antigravity', 'studio', 'other')


def legacy_host(value):
    """Early trial logs wrote hosts as free text ("Claude Code (desktop)", "Codex Desktop").
    Read them as the nearest real host, never as the Studio; the log itself is not rewritten."""
    if not isinstance(value, str) or value in HOSTS:
        return value
    text = value.lower()
    if 'claude code' in text or 'claude-code' in text:
        return 'claude-code'
    if 'claude' in text:
        return 'claude-desktop'
    for host in ('codex', 'antigravity'):
        if host in text:
            return host
    return 'other'


def records(root, name):
    path = safe(root, 'log/' + name + '.jsonl')
    kind = {'approvals': 'approval_line', 'jobs': 'job_line'}[name]
    rows = []
    if path.exists():
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            row = parse_json(line)
            if 'host' in row and row['host'] != legacy_host(row['host']):
                row = dict(row, host=legacy_host(row['host']))
            try:
                validate(row, kind)
            except Refusal as error:
                raise Refusal(f'log/{name}.jsonl line {number}: {error}') from error
            rows.append(row)
    return rows


def working(name, kind='approve'):
    path = PurePosixPath(name)
    parts = path.parts
    if len(parts) == 3 and parts[0] == 'rev':
        return parts[2]  # a root-level file (project.json) frozen in rev/<NNN>/
    if parts and parts[0] != 'rev' and 'rev' in parts:
        index = parts.index('rev')
        parent = parts[:index]
        if (parent[0] == '05_storyboard' and len(parent) == 2
                and (parent[1] == 'panels' or re.fullmatch(PANEL, parent[1]))):
            parent = parent[:-1]
        elif parent[0] == '10_takes' and len(parent) == 3 and re.fullmatch(TAKE, parent[2]):
            clip, take = parent[1:]
            parent = ('10_takes', clip, 'discarded' if kind == 'reject' else 'approved', take)
        return PurePosixPath(*parent, *parts[index + 2:]).as_posix()
    return name


def latest(rows):
    return {(row['step'], row['item']): row for row in rows
            if row['kind'] not in {'question', 'restore', 'preserve', 'archive'}}


def approvals(rows):
    active = {}
    # A step-06 panel can read selections from the same step even on a later reapproval.
    for row in sorted(latest(rows).values(), key=lambda row: (row['step'], row['kind'] != 'select')):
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

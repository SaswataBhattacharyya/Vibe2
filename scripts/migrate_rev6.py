"""Snapshot a legacy production's exact pins and initialize Rev 6 metadata."""
import argparse
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

import _library as lib
from _changes import timestamp
from _production import atomic, json_bytes, safe
from _profiles import LAYERS, ROOT as LEGACY_ROOT, read_profile
from _schema import Refusal, require, validate

DIRECTION = '01_direction/direction.json'


def initialize(root):
    for rel, body in {'log/changes.jsonl': b'', 'feedback/signals.jsonl': b'',
                      'settings/overrides.json': json_bytes({'rules': []}),
                      'settings/stale.json': json_bytes({'items': []})}.items():
        path = safe(root, rel)
        if not path.exists():
            atomic(path, body)
    safe(root, 'feedback/proposals').mkdir(parents=True, exist_ok=True)


def snapshot_legacy(root, pins, source=None):
    source = (source or LEGACY_ROOT).resolve()
    base = safe(root, 'settings/pinned/legacy')
    copies = {}
    for kind, (folder, filename, _) in LAYERS.items():
        id_, version = (pins[kind][key] for key in ('id', 'version'))
        directory = Path(folder) / id_
        rel = directory / 'versions' / version / filename
        dest = safe(base, rel)
        archive = safe(source, rel)
        active = safe(source, directory / filename)
        if dest.is_file() and not (archive.is_file() or active.is_file()):
            path = dest
        else:
            path = archive if archive.is_file() else active
        data = read_profile(path, kind, id_)
        require(data['version'] == version, f'version mismatch for {id_}: expected {version}')
        body = path.read_bytes()
        require(not dest.exists() or dest.read_bytes() == body, f'legacy snapshot differs: {rel}')
        copies[dest] = body
    for path, body in copies.items():
        if not path.exists():
            atomic(path, body)


def route_moves(root):
    candidates = [('route.json', '07_clips/route.json')]
    for path in safe(root, '09_clips').glob('C[0-9][0-9]/refs_direct.json'):
        candidates.append((path.relative_to(root).as_posix(), f'07_clips/{path.parent.name}/{path.name}'))
    result = []
    for before, after in candidates:
        old, new = safe(root, before), safe(root, after)
        if old.is_file():
            require(not new.exists() or new.read_bytes() == old.read_bytes(),
                    f'migration refuses to overwrite {after}')
            result.append((old, new))
    return result


def migrate(root, *, legacy_source=None):
    root = Path(root).resolve()
    require(root.is_dir(), 'production directory does not exist')
    file = safe(root, 'project.json')
    if file.exists():
        lib.project(root)
        return {'unchanged': True}
    approved = lib.approved(root)
    saved = lib.approved_file(root, approved, '01', DIRECTION)
    path = saved or safe(root, DIRECTION)
    require(path.is_file(), 'legacy direction is missing; there are no profile versions to snapshot')
    direction = lib.read(path)
    validate(direction, 'direction')
    pins = {kind: direction[kind] for kind in LAYERS}
    slug = direction.get('production', root.name)
    require(re.fullmatch(lib.ID, slug), 'invalid legacy production slug')
    project = {'name': slug, 'slug': slug, 'created': timestamp()[:10],
               'preset_format': 'profiles-0', 'pinned': pins}
    validate(project, 'project')
    moves = route_moves(root)
    snapshot_legacy(root, pins, source=legacy_source)
    initialize(root)
    for old, new in moves:
        new.parent.mkdir(parents=True, exist_ok=True)
        if new.exists():
            old.unlink()
        else:
            old.replace(new)
    atomic(file, json_bytes(project))
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('production', type=Path)
    args = parser.parse_args()
    try:
        print(json_bytes(migrate(args.production)).decode(), end='')
        return 0
    except (Refusal, OSError, ValueError, KeyError) as error:
        print(f'Refused: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

"""Create a Vibe2 production, optionally seeding working files from an example."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import _library as library
import _slots_import as slots_import
from migrate_rev6 import initialize
from settings import all_pins, library_project
from _config import load_config
from _production import STEPS, atomic, json_bytes, safe
from _schema import Refusal, parse_json, require
from approve import DecisionParser, report_error

REPO = Path(__file__).resolve().parents[1]
SLUG = r'[a-z0-9]+(?:-[a-z0-9]+)*'


def working_steps(path):
    folder = path.parts[0]
    if folder == '04_bible':
        return {'06'} if path.name == 'selected.json' or path.suffix.lower() in (
            '.png', '.jpg', '.jpeg', '.webp') else {'04'}
    if folder == '05_storyboard':
        return {'06'} if path.suffix == '.png' else {'05'}
    return {step for step, folders in STEPS.items() if folder in folders}


def seed_files(example, steps):
    require(re.fullmatch(SLUG, example), 'invalid example name')
    root = safe(REPO, Path('examples') / example)
    require(root.is_dir(), f'unknown example: {example}')
    folders = {folder for step in steps for folder in STEPS[step]}
    files = {}
    for folder in sorted(folders):
        for path in sorted(safe(root, folder).rglob('*')):
            name = path.relative_to(root)
            if (set(name.parts) & {'rev', 'log', 'state.json', 'movie_log.html'}
                    or not working_steps(name).intersection(steps)):
                continue
            path = safe(root, name)
            if not path.is_file():
                continue
            body = path.read_bytes()
            if path.suffix == '.md':
                body = re.sub(rb'\A<!-- EXAMPLE DATA[^\r\n]*-->[^\S\r\n]*(?:\r?\n|$)', b'', body)
            elif path.suffix == '.json':
                data = parse_json(body.decode())
                if isinstance(data, dict) and data.get('example') is True:
                    del data['example']
                    body = json_bytes(data)
            files[name] = body
    return files


def create(slug, path=None, example=None, steps=(), *, name=None, presets=None, start='brief'):
    require(re.fullmatch(SLUG, slug), 'slug must be lowercase words joined by hyphens')
    require(start in ('brief', 'import'), 'start must be brief or import')
    require(bool(example) == bool(steps), '--from-example and --steps must be used together')
    require(not (start == 'import' and example), 'start=import cannot be combined with --from-example')
    require(all(step in STEPS for step in steps), 'seed steps must be 01 through 12')
    if path is None:
        path = Path(load_config()['productions_root']) / slug
    root = path.resolve()
    require(not root.exists() or (root.is_dir() and not any(root.iterdir())),
            f'production path is not an empty folder: {root}')
    files = seed_files(example, steps) if example else {}
    project = library_project(slug, name or slug, presets)
    pins = list(all_pins(project))
    for kind, id_, version in pins:
        library.chain(kind, id_, version)
    direction = Path('01_direction/direction.json')
    if direction in files:
        doc = parse_json(files[direction].decode())
        doc['production'] = slug
        for kind in ('type', 'style', 'look'):
            doc[kind] = project['pinned'][kind]
        files[direction] = json_bytes(doc)
    root.mkdir(parents=True, exist_ok=True)
    try:
        (root / 'log').mkdir()
    except FileExistsError as error:
        raise Refusal(f'production path is already initialized: {root}') from error
    for name, body in files.items():
        atomic(safe(root, name), body)
    for kind, id_, version in pins:
        library.pin(root, kind, id_, version)
    initialize(root)
    if start == 'import':
        slots_import.init_import_slots(root)
    atomic(safe(root, 'project.json'), json_bytes(project))
    result = subprocess.run([sys.executable, str(REPO / 'scripts' / 'approve.py'),
                             str(root), 'rebuild'], capture_output=True, text=True)
    if result.returncode:
        raise OSError(f'initial rebuild failed: {result.stderr.strip()}')
    out = {'production': str(root), 'seeded_steps': sorted(set(steps))}
    if start == 'import':
        out['start'] = 'import'
    return out


def main():
    cli = DecisionParser(description=__doc__)
    cli.add_argument('slug')
    cli.add_argument('--path', type=Path)
    cli.add_argument('--from-example')
    cli.add_argument('--name')
    cli.add_argument('--start', choices=('brief', 'import'), default='brief')
    for kind in library.KINDS:
        cli.add_argument('--' + kind)
    cli.add_argument('--steps', type=lambda value: value.split(','), default=())
    args = cli.parse_args()
    try:
        presets = {kind: getattr(args, kind) for kind in library.KINDS if getattr(args, kind)}
        print(json.dumps(create(args.slug, args.path, args.from_example, args.steps,
                                name=args.name, presets=presets, start=args.start)))
        return 0
    except (Refusal, json.JSONDecodeError) as error:
        return report_error(error, 2)
    except (OSError, UnicodeError) as error:
        return report_error(error, 1)


if __name__ == '__main__':
    sys.exit(main())

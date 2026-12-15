"""Read or set how clips are made after the storyboard: Blender guide or direct H3."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

from _production import CLIP, atomic, json_bytes, safe
from _schema import Refusal, parse_json, require, validate

ROUTES = ('blender', 'direct_h3', 'imported')
DEFAULT = 'blender'
FILE = '07_clips/route.json'
LEGACY = 'route.json'  # before plan revision 6; migrate_rev6.py moves it
HOSTS = ('claude-code', 'claude-desktop', 'codex', 'antigravity', 'studio', 'other')


def read(root):
    """The production's route; Blender for every clip when nothing was chosen."""
    path = safe(root, FILE)
    if not path.is_file():
        path = safe(root, LEGACY)
    if not path.is_file():
        return {'default': DEFAULT, 'clips': {}}
    data = parse_json(path.read_text(encoding='utf-8'))
    validate(data, 'route')
    return data


def for_clip(route, clip):
    return route['clips'].get(clip, route['default'])


def plan(root, clips):
    """Route per clip, for the clips the shot board plans."""
    route = read(root)
    return {clip: for_clip(route, clip) for clip in clips}


def needs_blender(root, clips):
    """Steps 07 and 08 are needed only while some clip still uses the Blender guide."""
    return any(mode == 'blender' for mode in plan(root, clips).values())


def set_route(root, mode, *, clip=None, owner_note, host, model):
    """Record an owner's route choice. clip=None sets the production default.

    Choosing the default's value for a clip removes that clip's override."""
    require(mode in ROUTES, f'route must be one of {", ".join(ROUTES)}')
    require(host in HOSTS, 'unknown host')
    require(owner_note and owner_note.strip(), 'route change needs the owner note')
    require(clip is None or re.fullmatch(CLIP, clip), 'invalid clip ID')
    from approve import lock, rebuild
    from _production import records
    with lock(root):
        return _set_route(root, mode, clip, owner_note, host, model, rebuild, records)


def _set_route(root, mode, clip, owner_note, host, model, rebuild, records):
    route = read(root)
    before = for_clip(route, clip) if clip else route['default']
    if clip is None:
        route['default'] = mode
        route['clips'] = {key: value for key, value in route['clips'].items() if value != mode}
    elif mode == route['default']:
        route['clips'].pop(clip, None)
    else:
        route['clips'][clip] = mode
    moment = datetime.now(timezone.utc).isoformat(timespec='seconds')
    route.update(updated=moment, host=host, model=model, owner_note=owner_note.strip())
    validate(route, 'route')
    atomic(safe(root, FILE), json_bytes(route))
    line = {'time': moment, 'clip': clip, 'from': before, 'to': mode, 'host': host,
            'model': model, 'owner_note': owner_note.strip()}
    log = safe(root, 'log/route.jsonl')
    prior = log.read_bytes() if log.is_file() else b''
    atomic(log, prior + json.dumps(line, sort_keys=True, ensure_ascii=False).encode() + b'\n')
    # Step requirements follow the route (08 skipped, 09 needed or not): refresh the state now.
    if safe(root, 'state.json').is_file():
        rebuild(root, records(root, 'approvals'), records(root, 'jobs'))
    return route


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('production', type=Path)
    sub = cli.add_subparsers(dest='command', required=True)
    sub.add_parser('show')
    change = sub.add_parser('set')
    change.add_argument('mode', choices=ROUTES)
    change.add_argument('--clip')
    change.add_argument('--owner-note', required=True)
    change.add_argument('--host', required=True, choices=[host for host in HOSTS if host != 'studio'])
    change.add_argument('--model', required=True)
    args = cli.parse_args()
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        if args.command == 'set':
            result = set_route(root, args.mode, clip=args.clip, owner_note=args.owner_note,
                               host=args.host, model=args.model)
        else:
            result = read(root)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

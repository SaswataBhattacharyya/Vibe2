"""List Vibe2 profiles or resolve the layers for an approved direction."""
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

from _production import POSITIVE, approved_file, latest, records, safe
from _schema import Refusal, parse_json, require, validate
from approve import DecisionParser, report_error

ROOT = Path(__file__).resolve().parents[1] / 'profiles'
LAYERS = {
    'type': ('types', 'profile.json', '*/profile.json'),
    'style': ('styles', 'style.json', '*/*/style.json'),
    'look': ('looks', 'look.json', '*/look.json'),
}
METADATA = ('id', 'version', 'layer', 'summary')
ACCUMULATE = {'cut_motivation_rules', 'anti_patterns', 'review_questions', 'examples'}


def read_profile(path, layer, profile_id):
    require(path.is_file(), f'unknown {layer} profile: {profile_id}')
    data = parse_json(path.read_text(encoding='utf-8'))
    validate(data, 'profile_' + layer)
    require(data['id'] == profile_id, f'{layer} profile ID does not match its path: {profile_id}')
    return data


def catalog():
    for layer, (folder, filename, pattern) in LAYERS.items():
        for path in sorted(safe(ROOT, folder).glob(pattern)):
            name = path.relative_to(ROOT / folder).parent.as_posix()
            data = read_profile(safe(ROOT, Path(folder) / name / filename), layer, name)
            yield {key: data[key] for key in ('layer', 'id', 'version', 'summary')}


def merge_objects(earlier, later):
    result = dict(earlier)
    for key, value in later.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            value = merge_objects(result[key], value)
        elif key in ACCUMULATE and key in result:
            value = result[key] + value
        result[key] = value
    return result


def resolve(root, shot=None):
    root = root.resolve()
    require(root.is_dir(), 'production directory does not exist')
    approved = latest(row for row in records(root, 'approvals') if row['kind'] in POSITIVE)
    path = approved_file(root, approved, '01', '01_direction/direction.json')
    require(path is not None, 'production has no approved direction')
    direction = parse_json(path.read_text(encoding='utf-8'))
    validate(direction, 'direction')
    result = {}
    sources = {}
    layers = {}
    for layer, (folder, filename, _) in LAYERS.items():
        choice = direction[layer]
        name = choice['id']
        pattern = r'[a-z0-9]+(?:-[a-z0-9]+)*'
        if layer == 'style':
            pattern = pattern + '/' + pattern
        require(re.fullmatch(pattern, name), f'invalid {layer} profile ID: {name}')
        data = read_profile(safe(ROOT, Path(folder) / name / filename), layer, name)
        require(data['version'] == choice['version'],
                f"version mismatch for {name}: requested {choice['version']}, found {data['version']}")
        if layer == 'style':
            require(data['parent_type'] == direction['type']['id'],
                    f"{name} belongs to {data['parent_type']}, not {direction['type']['id']}")
        layers[layer] = {key: data.pop(key) for key in METADATA}
        source = f"{name}@{choice['version']}"
        result = merge_objects(result, data)
        for key in data:
            if key in ACCUMULATE:
                sources.setdefault(key, []).append(source)
            else:
                sources[key] = source
    result['layers'] = layers
    sources['layers'] = [f"{item['id']}@{item['version']}" for item in layers.values()]
    if shot:
        require(re.fullmatch(r'S[0-9]{2}', shot), f'invalid shot ID: {shot}')
        targets = {shot}
        board_path = approved_file(root, approved, '03', '03_shotboard/shotboard.json')
        if board_path:
            board = parse_json(board_path.read_text(encoding='utf-8'))
            targets.update(item['scene'] for item in board['shots'] if item['id'] == shot)
        result['overrides'] = [item for item in direction['overrides']
                               if targets.intersection(item['applies_to'])]
        sources['overrides'] = path.relative_to(root).as_posix()
    return {**result, '_sources': sources}


def main():
    cli = DecisionParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    commands.add_parser('list', help='list the available type, style and look profiles')
    command = commands.add_parser('resolve', help='resolve the approved production direction')
    command.add_argument('production', type=Path)
    command.add_argument('--shot')
    command.add_argument('--json', action='store_true')
    args = cli.parse_args()
    try:
        if args.command == 'list':
            for item in list(catalog()):
                print('{layer} {id}@{version}  {summary}'.format(**item))
        else:
            result = resolve(args.production, args.shot)
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                sources = result.pop('_sources')
                for key, value in result.items():
                    source = sources[key]
                    print(f'{key} ({", ".join(source) if isinstance(source, list) else source})')
                    print(json.dumps(value, indent=2, ensure_ascii=False))
        return 0
    except (Refusal, json.JSONDecodeError) as error:
        return report_error(error, 2)
    except (OSError, UnicodeError) as error:
        return report_error(error, 1)


if __name__ == '__main__':
    sys.exit(main())

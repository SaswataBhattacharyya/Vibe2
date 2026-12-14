"""List Vibe2 profiles or resolve the layers for an approved direction."""
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

from _production import POSITIVE, approved_file, latest, records
from _profiles import catalog, resolve_layers
from _schema import Refusal, parse_json, require
from approve import DecisionParser, report_error

def resolve(root, shot=None):
    root = root.resolve()
    require(root.is_dir(), 'production directory does not exist')
    approved = latest(row for row in records(root, 'approvals') if row['kind'] in POSITIVE)
    path = approved_file(root, approved, '01', '01_direction/direction.json')
    require(path is not None, 'production has no approved direction')
    direction = parse_json(path.read_text(encoding='utf-8'))
    result, sources = resolve_layers(direction)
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

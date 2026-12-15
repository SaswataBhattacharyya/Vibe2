"""Read and write a production's working-file changes."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from _changes import Conflict, record, require_agent_host, set_json, since, write_file
from _schema import Refusal, parse_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('since', 'peek', 'record', 'write'):
        command = commands.add_parser(name)
        command.add_argument('production', type=Path)
        if name in {'since', 'peek'}:
            command.add_argument('--reader', required=True)
            command.add_argument('--peek', action='store_true')
            command.add_argument('--json', action='store_true')
        else:
            command.add_argument('--file', required=True)
            command.add_argument('--who-host', required=True)
            command.add_argument('--who-model')
            command.add_argument('--reason', required=True)
        if name == 'write':
            command.add_argument('--base-hash', required=True)
            command.add_argument('--path', default='')
            source = command.add_mutually_exclusive_group()
            source.add_argument('--content')
            source.add_argument('--value', type=parse_json, default=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.command in {'since', 'peek'}:
            require_agent_host(args.reader)
            result = since(args.production, args.reader, peek=args.peek or args.command == 'peek')
            if not args.json:
                for row in result:
                    print(f"{row['file']} · {row['summary']} ({row['who']['host']})")
                return 0
        else:
            require_agent_host(args.who_host)
            who = {'host': args.who_host}
            if args.who_model:
                who['model'] = args.who_model
            options = {'who': who, 'reason': args.reason}
            if args.command == 'record':
                result = record(args.production, args.file, **options)
            else:
                options['base_hash'] = None if args.base_hash == 'null' else args.base_hash
                if hasattr(args, 'value'):
                    result = set_json(args.production, args.file, args.path, args.value, **options)
                else:
                    content = args.content if args.content is not None else sys.stdin.buffer.read()
                    result = write_file(args.production, args.file, content, path=args.path, **options)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Conflict as error:
        print(json.dumps({'error': str(error), 'current_hash': error.current_hash}), file=sys.stderr)
        return 2
    except (Refusal, OSError, ValueError) as error:
        print(f'Refused: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

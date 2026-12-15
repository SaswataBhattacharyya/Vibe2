"""Record owner feedback and explicit Teach choices."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

from _changes import get_value, pointer_tokens, timestamp
from _library import FOLDERS, ID, MODELS, read
from _production import safe
from _schema import Refusal, parse_json, require, validate

WHAT = ('story', 'coverage', 'camera', 'timing', 'performance', 'light', 'sound',
        'continuity', 'look', 'model_behavior')


@contextmanager
def feedback_lock(root):
    require(root.is_dir(), 'production directory does not exist')
    path = safe(root, 'feedback/signals.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def signal_rows(root):
    path = safe(Path(root).resolve(), 'feedback/signals.jsonl')
    result = []
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            row = parse_json(line)
            validate(row, 'signal_line')
            result.append(row)
    return result


def target(text):
    kind, sep, id_ = text.partition(':')
    require(sep and kind in FOLDERS and re.fullmatch(ID, id_) and
            (kind != 'model' or id_ in MODELS), 'invalid Teach target')
    return {'kind': kind, 'id': id_}


def verify_teach(teach, who, *, trusted_studio=False):
    if teach.get('on'):
        require(teach.get('target'), 'Teach needs a target')
        target('{kind}:{id}'.format(**teach['target']))
        require((trusted_studio and who['host'] == 'studio') or who.get('owner_note', '').strip(),
                'Teach requires the owner’s words in --owner-words')


def append(root, row):
    validate(row, 'signal_line')
    with safe(root, 'feedback/signals.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    return row


def _add(root, data, existing, *, trusted_studio=False):
    row = dict(data)
    number = max((int(item['id'][1:]) for item in existing if 'id' in item), default=0) + 1
    doc = safe(root, 'project.json')
    pins = read(doc).get('pinned', {}) if doc.is_file() else {}
    row.setdefault('pinned', {key: f'{value["id"]}@{value["version"]}' for key, value in pins.items()})
    row.setdefault('trace', [])
    row.setdefault('what', [])
    row.setdefault('note', '')
    row.setdefault('kind', 'feedback')
    row.setdefault('teach', {'on': False})
    verify_teach(row['teach'], row['who'], trusted_studio=trusted_studio)
    if row['kind'] == 'feedback':
        require(row['what'], 'choose at least one feedback category')
    return append(root, {**row, 'id': f'F{number:04}', 'time': timestamp()})


def add(root, data, *, trusted_studio=False, deduplicate_edit=False):
    root = Path(root).resolve()
    require(data.get('kind', 'feedback') != 'teach', 'use feedback teach to toggle a signal')
    with feedback_lock(root):
        existing = signal_rows(root)
        if deduplicate_edit:
            for row in existing:
                if row['kind'] == 'edit' and row['change_seq'] == data['change_seq'] and row['item'] == data['item']:
                    return row
        return _add(root, data, existing, trusted_studio=trusted_studio)


def effective(root, *, teach_only=False, item=None):
    signals = {}
    for row in signal_rows(root):
        if row['kind'] == 'teach':
            if row['signal'] in signals:
                signals[row['signal']]['teach'] = row['teach']
        else:
            signals[row['id']] = row
    return [row for row in signals.values()
            if (not teach_only or row['teach']['on']) and (item is None or row['item']['id'] == item)]


def teach(root, signal, target_, *, who, trusted_studio=False):
    root = Path(root).resolve()
    selection = {'on': target_ is not None, 'target': target_}
    require((trusted_studio and who['host'] == 'studio') or who.get('owner_note', '').strip(),
            'changing Teach requires the owner’s words in --owner-words')
    verify_teach(selection, who, trusted_studio=trusted_studio)
    with feedback_lock(root):
        require(any(row.get('id') == signal for row in signal_rows(root)), f'unknown signal: {signal}')
        return append(root, {'kind': 'teach', 'signal': signal, 'who': who,
                             'time': timestamp(), 'teach': selection})


def import_retakes(root, *, who):
    root = Path(root).resolve()
    result = []
    folder = safe(root, '10_takes')
    with feedback_lock(root):
        existing = signal_rows(root)
        seen = {row.get('source') for row in existing}
        for path in sorted(folder.glob('C[0-9][0-9]/discarded/T[0-9][0-9][0-9]/reason.md')):
            rel = path.relative_to(root).as_posix()
            if rel in seen:
                continue
            clip, take = path.parts[-4], path.parts[-2]
            note = safe(root, rel).read_text(encoding='utf-8').strip()
            row = _add(root, {'who': who, 'kind': 'retake', 'item': {'type': 'take',
                       'id': f'{clip}/{take}', 'step': '10'}, 'source': rel, 'note': note,
                       'what': [key for key in WHAT if re.search(rf'\b{key}\b', note)]}, existing)
            existing.append(row)
            result.append(row)
    return result


def capture_edit(root, change, before=None, after=None):
    if change['who']['host'] != 'studio' and not change['who'].get('owner_note'):
        return
    if before is None or after is None or before == after:
        return
    from trace import approved_traces, record_prompt_edit
    path = change['path']
    if change['reason'] != 'compile prompt trace':
        record_prompt_edit(root, change['file'], before, after, change_seq=change['seq'],
                           who=change['who'])
    if change['file'] != '03_shotboard/shotboard.json' or not path.startswith('/'):
        return
    parts = pointer_tokens(path)
    if len(parts) < 3 or parts[0] != 'shots':
        return
    shot = get_value(parse_json(before.decode()), parts[:2])
    prefix = shot['id'] + '.' + '.'.join(parts[2:])
    found = {ref for _, trace in approved_traces(root) for line in trace['lines'] for ref in line['sources']
             if ref == prefix or ref.startswith(prefix + '.') or prefix.startswith(ref + '.')}
    if found:
        add(root, {'kind': 'edit', 'who': change['who'], 'item': {
            'type': 'shot', 'id': shot['id'], 'step': '03'}, 'note': change['summary'],
            'change_seq': change['seq'], 'trace': sorted(found)})

def step_for(rel):
    from _production import STEPS
    first = Path(rel).parts[0]
    return next((step for step, folders in STEPS.items() if first in folders), '01')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('add', 'teach', 'list', 'import-retakes'):
        cmd = commands.add_parser(name)
        cmd.add_argument('production', type=Path)
        if name in ('teach', 'import-retakes'):
            cmd.add_argument('--host', default='other')
            cmd.add_argument('--model', default='feedback.py')
            cmd.add_argument('--owner-note')
        if name in ('add', 'teach'):
            cmd.add_argument('--owner-words')
        if name == 'add':
            cmd.add_argument('--teach', type=target)
            cmd.add_argument('--signal', help='JSON signal body (defaults to stdin)')
        elif name == 'teach':
            cmd.add_argument('id')
            cmd.add_argument('--target', required=True)
        elif name == 'list':
            cmd.add_argument('--teach', action='store_true')
            cmd.add_argument('--item')
    args = parser.parse_args()
    try:
        if args.command == 'add':
            data = parse_json(args.signal or sys.stdin.read())
            who = data['who']
            require(who['host'] != 'studio', 'Studio identity is internal only')
            if args.teach:
                data['teach'] = {'on': True, 'target': args.teach}
            if data.get('teach', {}).get('on'):
                require(args.owner_words and args.owner_words.strip(), 'Teach requires --owner-words')
                who['owner_note'] = args.owner_words
            result = add(args.production, data)
        elif args.command == 'list':
            result = effective(args.production, teach_only=args.teach, item=args.item)
        else:
            require(args.host != 'studio', 'Studio identity is internal only')
            who = {'host': args.host, 'model': args.model}
            if args.owner_note:
                who['owner_note'] = args.owner_note
            if args.command == 'teach':
                require(args.owner_words and args.owner_words.strip(), 'Teach requires --owner-words')
                who['owner_note'] = args.owner_words
                result = teach(args.production, args.id, None if args.target == 'off' else target(args.target), who=who)
            else:
                result = import_retakes(args.production, who=who)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        print(f'Refused: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

"""Serialize editing, log append and reader cursors for a production."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
from threading import local

from _production import atomic, digest, json_bytes, safe
from _schema import Refusal, parse_json, require, validate


class Conflict(Refusal):
    def __init__(self, current_hash, base_hash):
        self.current_hash, self.base_hash = current_hash, base_hash
        super().__init__(f'file changed: current hash {current_hash}, base hash {base_hash}')


def require_agent_host(host):
    require(host != 'studio', 'Studio identity is internal only')


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def file_hash(path):
    return 'sha256:' + digest(path.read_bytes()) if path.is_file() else None


def current_hash(root, rel):
    return file_hash(safe(Path(root).resolve(), rel))


def working_file(root, rel):
    path = safe(root, rel)
    parts = path.relative_to(root).parts
    require('rev' not in parts and parts[0] not in {'log', 'state.json'}
            and parts[:2] != ('settings', 'pinned'), f'cannot edit protected path: {rel}')
    require(not path.exists() or path.is_file(), f'not a file: {rel}')
    return path


TRANSACTION = 'settings/transaction.json'
_LOCKS = local()


@contextmanager
def locked(root, *, recover=False):
    root = Path(root).resolve()
    require(root.is_dir(), 'production directory does not exist')
    held = getattr(_LOCKS, 'held', {})
    if held.get(root) == os.getpid():
        yield
        return
    path = safe(root, 'log/changes.lock')
    path.parent.mkdir(exist_ok=True)
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        require(recover or not safe(root, TRANSACTION).exists(),
                'settings change interrupted: run settings.py recover')
        held[root] = os.getpid()
        _LOCKS.held = held
        try:
            yield
        finally:
            del held[root]

def rows(root):
    path = safe(Path(root).resolve(), 'log/changes.jsonl')
    result = []
    if path.exists():
        for index, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            row = parse_json(line)
            validate(row, 'change_line')
            require(row['seq'] == index, 'change log sequence mismatch')
            result.append(row)
    return result


def append(root, row):
    path = safe(root, 'log/changes.jsonl')
    prior = path.read_bytes() if path.is_file() else b''
    line = json.dumps(row, ensure_ascii=False, allow_nan=False).encode() + b'\n'
    atomic(path, prior + line)


def pointer_tokens(pointer):
    require(pointer == '' or (pointer.startswith('/') and not re.search(r'~(?![01])', pointer)),
            f'invalid JSON Pointer: {pointer}')
    return [part.replace('~1', '/').replace('~0', '~') for part in pointer.split('/')[1:]]


def index(container, token, *, adding=False):
    if isinstance(container, dict):
        return token
    require(isinstance(container, list) and (re.fullmatch(r'0|[1-9][0-9]*', token)
            or adding and token == '-'), f'invalid JSON array index: {token}')
    number = len(container) if token == '-' else int(token)
    require(number < len(container) or adding and number == len(container), 'JSON array index outside range')
    return number


def get_value(document, tokens):
    for token in tokens:
        key = index(document, token)
        require(key in document if isinstance(document, dict) else True, f'unknown JSON field: {token}')
        document = document[key]
    return document


def summary(before, after, pointer):
    if pointer.startswith('#L'):
        return 'edited lines ' + pointer[2:].replace('-L', '–')
    if pointer and before is not None:
        tokens = pointer_tokens(pointer)
        try:
            old, new = (parse_json(body.decode()) for body in (before, after))
            parent = get_value(new, tokens[:-1])
            label = parent.get('id', '') if isinstance(parent, dict) else ''
            values = [get_value(data, tokens) for data in (old, new)]
            if all(not isinstance(value, (dict, list)) for value in values):
                display = ' → '.join(json.dumps(value, ensure_ascii=False) for value in values)
                return f'{label} {tokens[-1]} {display}'.strip()
        except (Refusal, UnicodeError, json.JSONDecodeError):
            pass
    if after is not None:
        try:
            old = before.decode().splitlines() if before else []
            new = after.decode().splitlines()
            start = next((i for i, pair in enumerate(zip(old, new), 1) if pair[0] != pair[1]),
                         min(len(old), len(new)) + 1)
            end = len(new)
            while end > start and old and old[-1] == new[end - 1]:
                old.pop()
                end -= 1
            if end:
                return f'edited lines {min(start, end)}–{end}'
        except UnicodeError:
            pass
    return 'edited file'


def make_row(root, rel, before, after, who, reason, pointer, message):
    row = {'seq': len(rows(root)) + 1, 'time': timestamp(), 'who': who, 'file': rel,
           'path': pointer, 'before': before, 'after': after, 'summary': message, 'reason': reason}
    validate(row, 'change_line')
    return row


def _write(root, rel, transform, *, base_hash, who, reason, path):
    root = Path(root).resolve()
    target = working_file(root, rel)
    require(not path or (target.suffix == '.json' and path.startswith('/')
                         or target.suffix != '.json' and re.fullmatch(r'#L[1-9][0-9]*(?:-L[1-9][0-9]*)?', path)),
            'invalid change location')
    if target.suffix == '.json':
        pointer_tokens(path)
    with locked(root):
        target = working_file(root, rel)
        before = target.read_bytes() if target.is_file() else None
        actual = 'sha256:' + digest(before) if before is not None else None
        if actual != base_hash:
            raise Conflict(actual, base_hash)
        after = transform(before)
        row = make_row(root, target.relative_to(root).as_posix(), actual, 'sha256:' + digest(after),
                       who, reason, path, summary(before, after, path))
        atomic(target, after)
        append(root, row)
    # Feedback is a derived record. Keep its lock separate from the file-write lock.
    from feedback import capture_edit
    capture_edit(root, row, before, after)
    return row


def write_file(root, rel, content, *, base_hash, who, reason, path=''):
    body = content.encode() if isinstance(content, str) else content
    require(isinstance(body, bytes), 'file content must be bytes or text')
    return _write(root, rel, lambda _: body, base_hash=base_hash, who=who, reason=reason, path=path)


def set_json(root, rel, pointer, value, *, base_hash, who, reason):
    tokens = pointer_tokens(pointer)

    def replace(body):
        if not tokens:
            return json_bytes(value)
        require(body is not None, 'JSON file does not exist')
        doc = parse_json(body.decode())
        parent = get_value(doc, tokens[:-1])
        key = index(parent, tokens[-1])
        require(not isinstance(parent, dict) or key in parent, 'JSON field does not exist')
        parent[key] = value
        return json_bytes(doc)

    return _write(root, rel, replace, base_hash=base_hash, who=who, reason=reason, path=pointer)


def record(root, rel, *, who, reason):
    root = Path(root).resolve()
    with locked(root):
        target = working_file(root, rel)
        name = target.relative_to(root).as_posix()
        before = next((row['after'] for row in reversed(rows(root)) if row['file'] == name), None)
        after = file_hash(target)
        row = make_row(root, name, before, after, who, reason, '', 'edited file')
        append(root, row)
    from feedback import capture_edit
    capture_edit(root, row)
    return row


def since(root, reader, *, peek=False):
    require(re.fullmatch(r'[a-zA-Z0-9_-]+', reader), 'invalid reader name')
    root = Path(root).resolve()
    cursor = safe(root, f'log/cursors/{reader}.json')

    def read():
        all_rows = rows(root)
        seq = parse_json(cursor.read_text())['seq'] if cursor.is_file() else 0
        require(type(seq) is int and 0 <= seq <= len(all_rows), 'invalid reader cursor')
        if not peek and all_rows[seq:]:
            atomic(cursor, json_bytes({'seq': len(all_rows)}))
        return all_rows[seq:]

    if peek:
        return read()
    with locked(root):
        return read()

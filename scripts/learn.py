"""Turn explicit Teach signals into reviewable, versioned proposals."""
import argparse
from copy import deepcopy
import difflib
import fcntl
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True

import _library as lib
from _changes import current_hash, get_value, index, pointer_tokens, require_agent_host, rows, timestamp, write_file
from _production import atomic, json_bytes, safe, working
from _schema import Refusal, require, validate
from feedback import effective, feedback_lock, target
from trace import approved_traces, inspect_trace, item_for, trace_sources


def proposals(root):
    root = Path(root).resolve()
    return [lib.read(safe(root, path.relative_to(root))) for path in
            sorted(safe(root, 'feedback/proposals').glob('PRP-*/proposal.json'))]


def evidence(root):
    """Verify cited Teach signals before exposing or applying them as evidence."""
    root = Path(root).resolve()
    signals = effective(root, teach_only=True)
    cited = [signal for signal in signals if signal['trace']]
    if not cited:
        return {signal['id']: signal for signal in signals}, {}

    approved = [(working(info['prompt']), trace) for info, trace in approved_traces(root)
                if trace is not None]
    log = {change['seq']: change for change in rows(root)}
    valid, untraced = {}, {}
    for signal in signals:
        refs = set(signal['trace'])
        if not refs:
            valid[signal['id']] = signal
            continue
        item = signal['item']
        if item['type'] == 'prompt':
            prompt = item['id']
            trace, reason = inspect_trace(root, prompt)
            candidates = [trace] if trace is not None else []
            candidates.extend(trace for name, trace in approved if name == prompt)
            # For edits, the evidence is the prompt before the save. A verified
            # history copy with the recorded before hash remains usable.
            change = log.get(signal.get('change_seq'))
            if change and change['file'] == prompt:
                item_id = item_for(Path(prompt))
                for target_ in lib.MODELS:
                    folder = safe(root, f'prompts/history/{target_}/{item_id}')
                    for file in folder.glob('*.txt'):
                        copy, _ = inspect_trace(root, prompt, prompt_file=file.relative_to(root).as_posix())
                        if copy and 'sha256:' + copy['sha256'] == change['before']:
                            candidates.append(copy)
        else:
            candidates = [trace for _, trace in approved]
            reason = None
        if refs <= {source for trace in candidates for source in trace_sources(trace)}:
            valid[signal['id']] = signal
        else:
            untraced[signal['id']] = reason or 'citations are absent from verified prompt traces'
    return valid, untraced


def require_evidence(untraced, ids):
    for id_ in ids:
        require(id_ not in untraced, f'{id_} is untraced: {untraced.get(id_)}')


def pending(root):
    used = {id_ for proposal in proposals(root) for id_ in proposal['evidence']}
    result = {}
    valid, _ = evidence(root)
    for signal in valid.values():
        if signal['id'] not in used:
            key = '{kind}:{id}'.format(**signal['teach']['target'])
            result.setdefault(key, []).append(signal)
    return result


def apply_changes(document, changes):
    result = deepcopy(document)
    for change in changes:
        tokens = pointer_tokens(change['path'])
        require(len(tokens) > 1 and tokens[0] == 'fields', 'changes must target a preset field')
        op = change['op']
        require(op in {'add', 'replace', 'remove'} and (op == 'remove' or 'value' in change),
                'invalid preset patch operation')
        if 'fields' not in result:
            result['fields'] = {}
        parent = get_value(result, tokens[:-1])
        key = index(parent, tokens[-1], adding=op == 'add')
        if op == 'add' and isinstance(parent, list):
            parent.insert(key, deepcopy(change['value']))
        elif op == 'add':
            parent[key] = deepcopy(change['value'])
        else:
            require(not isinstance(parent, dict) or key in parent, 'patch field does not exist')
            if op == 'remove':
                del parent[key]
            else:
                parent[key] = deepcopy(change['value'])
    return result


def candidate(selection, changes, *, library=None):
    kind, id_ = selection['kind'], selection['id']
    base = lib.load(kind, id_, selection['from_version'], library=library)
    # Validate the paths even for removals, whose keys will be absent in the resulting preset.
    table = lib.ownership()
    for change in changes:
        tokens = pointer_tokens(change['path'])
        require(len(tokens) > 1 and tokens[0] == 'fields', 'changes must target a preset field')
        end = next((i for i, token in enumerate(tokens[1:], 1)
                    if token == '-' or token.isdecimal()), len(tokens))
        field = '.'.join(tokens[1:end])
        if kind == 'model':
            require(field == 'rules' or field.startswith('rules.'), 'model patches must target rules')
            continue
        mode, _ = lib.permission(kind, field, table)
        if end == len(tokens) and mode is None and isinstance(change.get('value'), dict):
            for path, value in lib.leaves(change['value'], field):
                lib.check_modulation(kind, path, value, table, library=library)
        else:
            require(mode, f'{kind} is not allowed to set {field}')
    if kind != 'model':
        lib.check_override_fields(kind, base['fields'], apply_changes(base, changes)['fields'], table)
    updated = apply_changes(base, changes)
    updated['version'] = selection['to_version']
    return base, lib.validate_preset(updated, library=library)


def draft(root, selection, signals, bump, changes, *, who, library=None, project_only_hint=False):
    root = Path(root).resolve()
    kind, id_ = selection['kind'], selection['id']
    require(id_ != 'normal', 'fork first with a name')
    require(signals and len(set(signals)) == len(signals) and changes, 'provide unique signals and changes')
    with feedback_lock(root):
        active, untraced = evidence(root)
        require_evidence(untraced, signals)
        require(all(id_ in active and active[id_]['teach']['target'] == selection for id_ in signals),
                'all signals must be Teach-on for the selected target')
        used = {id_ for row in proposals(root) for id_ in row['evidence']}
        require(not used.intersection(signals), 'a signal is already in a proposal')
        current = lib.newest(kind, id_, library)
        versions = {**selection, 'from_version': current, 'to_version': lib.bump(current, bump)}
        old, new = candidate(versions, changes, library=library)
        number = max((int(row['id'].split('-')[1]) for row in proposals(root)), default=0) + 1
        id_ = f'PRP-{number:03}'
        row = {'id': id_, 'status': 'draft', 'target': versions, 'changes': changes,
               'evidence': signals, 'project_only_hint': project_only_hint,
               'fixture': {'old': None, 'new': None, 'notes': ''}, 'created': timestamp(), 'who': who}
        validate(row, 'proposal')
        folder = safe(root, f'feedback/proposals/{id_}')
        diff = difflib.unified_diff(json_bytes(old['fields']).decode().splitlines(),
                                    json_bytes(new['fields']).decode().splitlines(),
                                    fromfile=current, tofile=versions['to_version'], lineterm='')
        atomic(folder / 'diff.md', ('```diff\n' + '\n'.join(diff) + '\n```\n').encode())
        atomic(folder / 'proposal.json', json_bytes(row))
    return row


def proposal_path(proposal):
    path = Path(proposal).absolute()
    if path.name != 'proposal.json':
        path = path / 'proposal.json'
    require(path.parent.parent.name == 'proposals' and path.parent.parent.parent.name == 'feedback',
            'proposal must be inside feedback/proposals')
    root = path.parents[3].resolve()
    return root, safe(root, path.relative_to(path.parents[3]))


def fixture(proposal, old, new, *, notes=''):
    root, path = proposal_path(proposal)
    with feedback_lock(root):
        row = lib.read(path)
        require(row['status'] in {'draft', 'fixture_ready'}, 'proposal is already decided')
        paths = []
        for location in (old, new):
            location = Path(location)
            if location.is_absolute():
                require(location.is_relative_to(root), 'fixture directory must be inside the production')
                location = location.relative_to(root)
            folder = safe(root, location)
            require(folder.is_dir() and any(folder.iterdir()), f'fixture directory is empty or missing: {location}')
            paths.append(folder.relative_to(root).as_posix())
        require(paths[0] != paths[1], 'provide separate old and new fixture directories')
        row['fixture'] = {'old': paths[0], 'new': paths[1], 'notes': notes}
        row['status'] = 'fixture_ready'
        atomic(path, json_bytes(row))
    return row


def publish_version(library, row, new, who):
    selection = row['target']
    kind, id_, version = selection['kind'], selection['id'], selection['to_version']
    folder = lib.directory(kind, id_, version, library=library)
    source = lib.directory(kind, id_, selection['from_version'], library=library)
    new['learned_from'] = list(dict.fromkeys(new['learned_from'] + row['evidence']))
    new['created'], new['created_by'] = timestamp(), who
    heading = f'## {version} · {timestamp()[:10]} · {who["host"]}'
    changes = '\n'.join(f'- {item["op"]} `{item["path"]}`' for item in row['changes'])
    with safe(library, 'log.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        require(not folder.exists(), f'library version already exists: {id_}@{version}')
        with tempfile.TemporaryDirectory(dir=source.parent, prefix='.learn-') as temp:
            stage = Path(temp) / version
            stage.mkdir()
            for rel, body in lib.tree_contents(source).items():
                atomic(stage / rel, body)
            atomic(stage / 'preset.json', json_bytes(new))
            old_changelog = stage / 'changelog.md'
            old_text = old_changelog.read_text(encoding='utf-8') if old_changelog.is_file() else ''
            atomic(old_changelog, (heading + '\n\n' + changes + '\n\n' + old_text).encode())
            stage.rename(folder)
        with safe(library, 'log.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'kind': 'learned', 'target': selection, 'time': timestamp(),
                                     'who': who, 'evidence': row['evidence']}) + '\n')
            stream.flush()
            os.fsync(stream.fileno())


def decide(proposal, decision, *, owner_note, host, model, library=None):
    root, path = proposal_path(proposal)
    require(owner_note.strip(), 'owner note is required')
    require(decision in {'approve', 'reject', 'project-only'}, 'unknown proposal decision')
    who = {'host': host, 'model': model, 'owner_note': owner_note}
    with feedback_lock(root):
        row = lib.read(path)
        require(row['status'] in {'draft', 'fixture_ready'}, 'proposal is already decided')
        require(row['target']['id'] != 'normal', 'fork first with a name')
        selection = {k: row['target'][k] for k in ('kind', 'id')}
        if decision != 'reject':
            active, untraced = evidence(root)
            require_evidence(untraced, row['evidence'])
            votes = {signal['id']: signal['teach']['target'] for signal in active.values()}
            require(all(votes.get(id_) == selection for id_ in row['evidence']),
                    'all signals must still be Teach-on for the selected target')
        if decision == 'approve':
            require(row['status'] == 'fixture_ready', 'run the old and new fixtures first')
            _, new = candidate(row['target'], row['changes'], library=library)
            publish_version((library or lib.LIBRARY).resolve(), row, new, who)
        elif decision == 'project-only':
            candidate(row['target'], row['changes'], library=library)
            rel = 'settings/overrides.json'
            hash_ = current_hash(root, rel)
            data = lib.read(safe(root, rel)) if hash_ else {'rules': []}
            data['rules'].append({'proposal': row['id'], 'scope': 'preset',
                                  'target': selection, 'changes': row['changes']})
            write_file(root, rel, json_bytes(data), base_hash=hash_, who=who, reason='project-only learning')
        row['status'] = {'approve': 'approved', 'reject': 'rejected', 'project-only': 'project_only'}[decision]
        row['who'] = who
        validate(row, 'proposal')
        atomic(path, json_bytes(row))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('pending', 'draft', 'fixture', 'decide'):
        cmd = commands.add_parser(name)
        cmd.add_argument('production' if name in ('pending', 'draft') else 'proposal', type=Path)
        if name in ('draft', 'decide'):
            cmd.add_argument('--host', required=name == 'decide', default='other')
            cmd.add_argument('--model', required=name == 'decide', default='learn.py')
        if name == 'draft':
            cmd.add_argument('--target', required=True)
            cmd.add_argument('--signals', required=True)
            cmd.add_argument('--bump', choices=('patch', 'minor', 'major'), required=True)
            cmd.add_argument('--changes', type=Path, required=True)
        elif name == 'fixture':
            cmd.add_argument('--old', required=True)
            cmd.add_argument('--new', required=True)
            cmd.add_argument('--notes', default='')
        elif name == 'decide':
            cmd.add_argument('decision', choices=('approve', 'reject', 'project-only'))
            cmd.add_argument('--owner-note', required=True)
    args = parser.parse_args()
    try:
        if hasattr(args, 'host'):
            require_agent_host(args.host)
        if args.command == 'pending':
            result = pending(args.production)
        elif args.command == 'draft':
            root = args.production.resolve()
            result = draft(root, target(args.target), args.signals.split(','), args.bump,
                           lib.read(safe(root, args.changes)), who={'host': args.host, 'model': args.model})
        elif args.command == 'fixture':
            result = fixture(args.proposal, args.old, args.new, notes=args.notes)
        else:
            result = decide(args.proposal, args.decision, owner_note=args.owner_note, host=args.host, model=args.model)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        print(f'Refused: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

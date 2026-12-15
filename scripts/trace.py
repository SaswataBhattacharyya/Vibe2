"""Compile annotated prompt sources and inspect frozen prompt provenance."""
import argparse
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True

from _changes import current_hash, locked, rows, timestamp, write_file
from _library import ID, VERSION, MODELS, approved, board, flatten, get_field, model_fields, project, read
from _production import digest, json_bytes, safe, working
from _trace_check import check_trace, pinned_presets
from _schema import Refusal, parse_json, require

MARKER = re.compile(r'⟦([^⟦⟧]+)⟧|\[\[src:\s*(.*?)\]\]')
PRESET = re.compile(rf'(type|genre|style|look)\.({ID})@({VERSION})#(.+)')
MODEL_RULE = re.compile(rf'({ID})@({VERSION})#([A-Za-z0-9_-]+)')
ITEM = re.compile(r'P[0-9]{3}|C[0-9]{2}|(?:CHR|PRP|SET)_[A-Za-z0-9_]+')


def model_rule(root, ref):
    match = MODEL_RULE.fullmatch(ref)
    require(match is not None, f'invalid model rule: {ref}')
    model, version, id_ = match.groups()
    require(project(root).get('models', {}).get(model) == version, f'unpinned model rule: {ref}')
    fields = model_fields(root, model, version)
    require(any(rule['id'] == id_ for rule in fields.get('rules', [])), f'unknown model rule: {ref}')


def check_reference(root, ref):
    match = PRESET.fullmatch(ref)
    if match:
        kind, id_, version, field = match.groups()
        require((kind, id_, version) in pinned_presets(root), f'trace cites an unpinned preset: {ref}')
        fields, _, _ = flatten(kind, id_, version, root=root)
        sentinel = object()
        require(get_field(fields, field, sentinel) is not sentinel or
                any(rule.get('id') == field for rule in fields.get('rules', []) if isinstance(rule, dict)),
                f'unknown preset field: {ref}')
        return
    match = re.fullmatch(r'(S[0-9]{2}|SC[0-9]{2})\.(.+)', ref)
    if match:
        tag, field = match.groups()
        data = board(root)
        items = data.get('shots', []) if tag.startswith('S') and not tag.startswith('SC') else data.get('scenes', [])
        if isinstance(items, dict):
            items = [{'id': key, **item} for key, item in items.items()]
        require(any(item['id'] == tag and get_field(item, field) is not None for item in items),
                f'unknown approved shot-board field: {ref}')
        return
    match = re.fullmatch(r'(override|change)#([0-9]+)', ref)
    if match:
        kind, number = match[1], int(match[2])
        if kind == 'override':
            path = safe(root, 'settings/overrides.json')
            require(path.is_file() and number < len(read(path)['rules']), f'unknown override: {ref}')
        else:
            require(1 <= number <= len(rows(root)), f'unknown change: {ref}')
        return
    require(re.fullmatch(r'(?:CHR|PRP|SET)_[A-Za-z0-9_]+', ref) and
            any(step == '06' and item == ref and row['kind'] == 'select'
                for (step, item), row in approved(root).items()), f'unknown reference: {ref}')


def item_for(path):
    for part in reversed(path.parts):
        token = part.split('.', 1)[0]
        if ITEM.fullmatch(token):
            return token
    return path.name.split('.', 1)[0]


def writer(root, who, reason):
    def write(rel, body):
        return write_file(root, rel, body, base_hash=current_hash(root, rel), who=who, reason=reason)
    return write


def target_for(rel):
    path = Path(rel)
    if path.parts[0] == '08_blender':
        return 'blender'
    if 'first_frame' in path.name or 'first-frame' in path.name:
        return 'first-frame'
    if path.parts[0] == '12_audio' or 'bgm' in path.name:
        return 'bgm'
    if path.name.startswith('h3'):
        return 'h3'
    return 'image'


def publish(root, out, target, trace, body, src, who):
    require(target in MODELS, 'invalid prompt target')
    prompt = safe(root, out)
    out = prompt.relative_to(root).as_posix()
    trace_rel = out + '.trace.json'
    item = item_for(prompt.relative_to(root))
    check_trace(root, out, body, trace)
    write = writer(root, who, 'compile prompt trace' if src else 'register pasted prompt')
    if src is not None:
        write(out, body)
    write(trace_rel, json_bytes(trace))
    stamp = timestamp().replace(':', '').replace('.', '-')
    history = f'prompts/history/{target}/{item}/{stamp}-{trace["sha256"][:8]}.txt'
    write(history, body)
    write(history + '.trace.json', json_bytes(trace))
    index_path = safe(root, 'prompts/index.json')
    index_hash = current_hash(root, 'prompts/index.json')
    index = read(index_path) if index_path.is_file() else {'items': []}
    index['items'] = sorted([row for row in index['items'] if row['prompt'] != out] +
                            [{'target': target, 'item': item, 'prompt': out, 'trace': trace_rel, 'src': src}],
                            key=lambda row: row['prompt'])
    write_file(root, 'prompts/index.json', json_bytes(index), base_hash=index_hash,
               who=who, reason='update prompt index')
    return trace


def build(root, src, out, target, *, who=None):
    root = Path(root).resolve()
    path = safe(root, src)
    require(path.name.endswith('.src.md') and path.is_file(), 'prompt source must be a .src.md file')
    require(safe(root, out) != path, 'prompt output must differ from its source')
    project_data = project(root)
    version = project_data.get('models', {}).get(target)
    output, lines, applied = [], [], []
    for number, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        match = MARKER.search(raw)
        text = raw.rstrip()
        sources = []
        if match:
            require(not raw[match.end():].strip(), f'{src}:{number}: marker must end the line')
            text = raw[:match.start()].rstrip()
            refs = [item.strip() for item in (match[1] or match[2]).split(';')]
            if len(refs) == 1 and refs[0].startswith('rule '):
                require(not text, f'{src}:{number}: a rule marker needs its own line')
                rule = refs[0][5:].strip()
                require(rule.startswith(f'{target}@{version}#'), f'rule does not match pinned prompt target: {rule}')
                if rule not in applied:
                    applied.append(rule)
                continue
            sources = list(dict.fromkeys(refs))
        require('⟦' not in text and '⟧' not in text and '[[src:' not in text,
                f'{src}:{number}: malformed source marker')
        output.append(text)
        lines.append({'n': len(output), 'text_sha256': digest(text.encode()), 'sources': sources})
    while output and not output[-1]:
        output.pop()
        lines.pop()
    body = ('\n'.join(output) + '\n').encode() if output else b''
    if not lines:
        lines.append({'n': 1, 'text_sha256': digest(b''), 'sources': []})
    trace = {'prompt': safe(root, out).relative_to(root).as_posix(), 'sha256': digest(body),
             'target': target, 'model_rules': f'{target}@{version}' if version else None,
             'lines': lines, 'applied_rules': applied, 'untraced': False}
    with locked(root):
        return publish(root, out, target, trace, body, path.relative_to(root).as_posix(),
                       who or {'host': 'other', 'model': 'trace.py'})


def untraced(root, prompt, *, target=None, who=None):
    root = Path(root).resolve()
    path = safe(root, prompt)
    target = target or target_for(prompt)
    version = project(root).get('models', {}).get(target)
    with locked(root):
        body = path.read_bytes()
        trace = {'prompt': path.relative_to(root).as_posix(), 'sha256': digest(body), 'target': target,
                 'model_rules': f'{target}@{version}' if version else None,
                 'lines': [{'n': n, 'text_sha256': digest(line.encode()), 'sources': []}
                           for n, line in enumerate(body.decode('utf-8').removesuffix('\n').split('\n'), 1)],
                 'applied_rules': [], 'untraced': True}
        return publish(root, prompt, target, trace, body, None, who or {'host': 'other', 'model': 'trace.py'})


def inspect_trace(root, prompt_name, *, prompt_file=None, trace_file=None, body=None,
                  hashes=None):
    """Return (verified provenance, reason). The filenames are production-relative."""
    root = Path(root).resolve()
    prompt_file = prompt_name if prompt_file is None else prompt_file
    trace_file = prompt_file + '.trace.json' if trace_file is None else trace_file
    try:
        prompt = safe(root, prompt_file)
        sidecar = safe(root, trace_file)
        require(prompt.is_file(), 'prompt file is missing')
        require(sidecar.is_file(), 'trace file is missing')
        body = prompt.read_bytes() if body is None else body
        trace_bytes = sidecar.read_bytes()
        if hashes is not None:
            require(digest(body) == hashes.get(prompt_file) and
                    digest(trace_bytes) == hashes.get(trace_file),
                    'prompt and trace must match their approved output hashes')
        trace = parse_json(trace_bytes.decode('utf-8'))
        check_trace(root, prompt_name, body, trace)
        require(not trace['untraced'], 'prompt was registered without sources')
        return trace, None
    except (Refusal, OSError, ValueError, TypeError, KeyError) as error:
        return None, str(error)


def prompt_index(root):
    """Read the Studio prompt index and attach only verified working traces."""
    root = Path(root).resolve()
    index = safe(root, 'prompts/index.json')
    items = []
    for row in read(index)['items'] if index.is_file() else []:
        trace, reason = inspect_trace(root, row['prompt'], trace_file=row['trace'])
        items.append({**row, 'untraced': trace is None, 'provenance': trace, 'reason': reason})
    return {'items': items}


def changed_line_ranges(old_text, new_text, trace):
    """Describe changes with inclusive one-based ranges and cited old sources."""
    old = old_text.splitlines(keepends=True)
    new = new_text.splitlines(keepends=True)
    sources = {line['n']: line['sources'] for line in trace['lines']}
    ranges = []
    for op, i, j, k, end in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op != 'equal':
            ranges.append({'old': [i + 1, j] if i < j else None,
                           'new': [k + 1, end] if k < end else None,
                           'sources': sorted({ref for n in range(i + 1, j + 1)
                                              for ref in sources.get(n, [])})})
    return ranges


def record_prompt_edit(root, prompt, old_text, new_text, *, change_seq, who):
    """Record cited changes from a saved prompt once per change-log sequence."""
    from feedback import add, step_for
    root = Path(root).resolve()
    old = old_text.encode() if isinstance(old_text, str) else old_text
    new = new_text.decode() if isinstance(new_text, bytes) else new_text
    path = safe(root, prompt)
    rel = path.relative_to(root).as_posix()
    trace, _ = inspect_trace(root, rel, body=old)
    if trace is None:
        return []
    ranges = changed_line_ranges(old.decode(), new, trace)
    if ranges:
        add(root, {'kind': 'edit', 'who': who, 'item': {'type': 'prompt', 'id': rel,
             'step': step_for(rel)}, 'change_seq': change_seq,
             'note': json.dumps(ranges, ensure_ascii=False),
             'trace': sorted({ref for region in ranges for ref in region['sources']})},
            deduplicate_edit=True)
    return ranges


def explain(prompt, line):
    path = Path(prompt).absolute()
    root = next((parent for parent in path.parents
                 if (parent / 'project.json').is_file() or (parent / 'state.json').is_file()), None)
    if root is None:
        trace, reason = None, 'prompt is outside a production'
    else:
        rel = path.relative_to(root).as_posix()
        trace, reason = inspect_trace(root, working(rel), prompt_file=rel)
    if trace is None:
        return {'untraced': True, 'reason': reason, 'n': line, 'sources': []}
    require(1 <= line <= len(trace['lines']), 'line outside prompt')
    return trace['lines'][line - 1]


def approved_traces(root):
    """Yield approved sidecars, including invalid ones as (diagnostic, None)."""
    root = Path(root).resolve()
    for (step, item), row in sorted(approved(root).items(), key=lambda x: (x[0][0], x[0][1] or '')):
        hashes = {file['path']: file['sha256'] for file in row['outputs']}
        for rel in sorted(hashes):
            if not rel.endswith('.trace.json'):
                continue
            prompt = rel.removesuffix('.trace.json')
            trace, reason = inspect_trace(root, working(prompt), prompt_file=prompt,
                                          trace_file=rel, hashes=hashes)
            info = {'step': step, 'item': item, 'prompt': prompt, 'trace': rel}
            if trace is None:
                info.update(untraced=True, reason=reason)
            yield info, trace


def trace_sources(trace):
    return {source for line in trace['lines'] for source in line['sources']} | set(trace['applied_rules'])


def cites(root, prefix):
    result = []
    for info, trace in approved_traces(root):
        if trace is None:
            result.append({**info, 'sources': []})
            continue
        sources = sorted(source for source in trace_sources(trace) if source.startswith(prefix))
        if sources:
            result.append({**info, 'sources': sources})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('build', 'untraced', 'explain', 'cites'):
        cmd = commands.add_parser(name)
        if name != 'explain':
            cmd.add_argument('production', type=Path)
        if name == 'build':
            cmd.add_argument('src')
            cmd.add_argument('--out', required=True)
            cmd.add_argument('--target', required=True, choices=MODELS)
        elif name == 'cites':
            cmd.add_argument('prefix')
        else:
            cmd.add_argument('prompt')
            if name == 'explain':
                cmd.add_argument('--line', required=True, type=int)
            else:
                cmd.add_argument('--target', choices=MODELS)
    args = parser.parse_args()
    try:
        if args.command == 'build':
            result = build(args.production, args.src, args.out, args.target)
        elif args.command == 'cites':
            result = cites(args.production, args.prefix)
        elif args.command == 'explain':
            result = explain(args.prompt, args.line)
        else:
            result = untraced(args.production, args.prompt, target=args.target)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (Refusal, OSError, ValueError) as error:
        print(f'Refused: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

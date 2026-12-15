"""One check for a prompt trace, used when it is compiled, approved and read (rev 6 §6).

A trace is valid for a prompt only when it names that prompt, its sha256 is the prompt's bytes,
each line's text_sha256 is that line of the prompt, and every citation and applied model rule is a
real, pinned source of this production: a preset field of a pinned preset version, an approved
shot-board field, an override or change that exists, or a selected sheet.
"""
from pathlib import Path, PurePosixPath
import re

from _production import digest, safe
from _schema import parse_json, require, validate

PRESET = re.compile(r'(type|genre|style|look)\.([a-z0-9]+(?:-[a-z0-9]+)*)@([0-9]+\.[0-9]+\.[0-9]+)#(.+)')


def pinned_presets(root):
    """(kind, id, version) for every preset version this production pins."""
    path = safe(root, 'project.json')
    require(path.is_file(), 'a traced prompt needs project.json')
    doc = parse_json(path.read_text(encoding='utf-8'))
    pins = {(kind, doc['pinned'][kind]['id'], doc['pinned'][kind]['version'])
            for kind in ('type', 'style', 'look') if kind in doc.get('pinned', {})}
    pins |= {('genre', item['id'], item['version']) for item in doc.get('genres_available', [])}
    return pins


def check_trace(root, prompt_name, prompt_bytes, trace):
    """Refuse a trace that does not describe these prompt bytes with real, pinned sources."""
    import trace as traces  # the reference checks live with the compiler
    root = Path(root).resolve()
    validate(trace, 'trace')
    require(PurePosixPath(trace['prompt']) == PurePosixPath(prompt_name),
            f'trace names {trace["prompt"]}, not {prompt_name}')
    require(trace['sha256'] == digest(prompt_bytes), f'trace does not match {prompt_name}: rebuild it')
    text = prompt_bytes.decode('utf-8')
    lines = text.split('\n')[:-1] if text.endswith('\n') else text.split('\n')
    require([row['n'] for row in trace['lines']] == list(range(1, len(trace['lines']) + 1)),
            'trace lines must be numbered 1, 2, 3 …')
    require(len(trace['lines']) == len(lines), f'trace has {len(trace["lines"])} lines, the prompt {len(lines)}')
    pins = pinned_presets(root)
    for row, line in zip(trace['lines'], lines):
        require(row['text_sha256'] == digest(line.encode()), f'trace line {row["n"]} does not match the prompt')
        for ref in row['sources']:
            match = PRESET.fullmatch(ref)
            if match:
                require(match.groups()[:3] in pins, f'trace cites an unpinned preset: {ref}')
            traces.check_reference(root, ref)
    for rule in trace['applied_rules']:
        traces.model_rule(root, rule)


def check_trace_file(root, prompt_name, prompt_bytes, trace_bytes):
    check_trace(root, prompt_name, prompt_bytes, parse_json(trace_bytes.decode('utf-8')))

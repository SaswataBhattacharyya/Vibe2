"""Preview the impact of a change using only frozen production records."""
import argparse
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
import json
from pathlib import Path, PurePosixPath
import re
import sys

# A preview must not create Python cache files, including on its first run.
sys.dont_write_bytecode = True

from _production import CLIP, PANEL, POSITIVE, SHEET, TAKE, existing, latest, records, safe, working
from _schema import parse_json, require

SCENE = r'SC[0-9]{2}'
SHOT = r'S[0-9]{2}'
LINE = r'L[0-9]{3}'
CUE = r'Q[0-9]{3}'
SPEAKER = r'\(S[0-9]\)'
STABLE = re.compile(
    rf'(?<!\w)(?:{CLIP}/{TAKE}|{SCENE}|{SHOT}|{PANEL}|{CLIP}|{TAKE}|'
    rf'{SHEET}|{LINE}|{CUE}|{SPEAKER})(?!\w)'
)
CONTEXT = re.compile(rf'^\s*(?:[#>]+\s+.*(?:{SCENE}|{SHOT})\b|>\s+.*{SPEAKER})')
KINDS = ('line', 'camera', 'length', 'image')
# Other text is reported for review, except for the unrelated steps in the
# worked examples (conventions section 8).
EXCLUDED = {'line': {'04', '05'}, 'camera': {'07'}, 'image': {'07', '08'}}
BINARY_SUFFIXES = {'.blend', '.png', '.jpg', '.jpeg', '.webp', '.exr', '.gif',
                   '.mp4', '.mov', '.webm', '.wav', '.mp3', '.flac', '.ogg', '.zip'}


@dataclass(frozen=True)
class Output:
    step: str
    item: str | None
    revision: str
    path: str
    frozen: str
    sha256: str


def tokens(text):
    return set(STABLE.findall(text))


def diff_ids(before, after):
    ids = set()
    lines = {'before': [], 'after': []}
    for tag, a, b, c, d in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        for label, text, start, end in (('before', before, a, b), ('after', after, c, d)):
            lines[label].extend(range(start + 1, end + 1))
            if start == end:
                continue
            changed_ids = set().union(*(tokens(line) for line in text[start:end]))
            for line in reversed(text[:start]):
                if CONTEXT.search(line):
                    changed_ids.update(tokens(line))
                    break
            if any(re.fullmatch(LINE, key) for key in changed_ids):
                changed_ids = {key for key in changed_ids if not re.fullmatch(SPEAKER, key)}
            ids.update(changed_ids)
    return ids, lines


class Preview:
    def __init__(self, root, rows):
        self.root = root
        self.approved = latest(row for row in rows if row['kind'] in POSITIVE)
        self.discarded = {key: row for key, row in latest(rows).items() if row['kind'] == 'reject'}
        self.outputs = defaultdict(list)
        for (step, item), row in self.approved.items():
            for entry in row['outputs']:
                path = working(entry['path'])
                self.outputs[step].append(Output(step, item, row['revision'], path,
                                                 entry['path'], entry['sha256']))
        self.affected = {}
        self.text = {}

    def read(self, output):
        if output.frozen not in self.text:
            self.text[output.frozen] = existing(self.root, output.frozen).read_text(encoding='utf-8')
        return self.text[output.frozen]

    def files(self, step, name):
        return (output for output in self.outputs[step]
                if PurePosixPath(output.path).name == name)

    def data(self, step, name):
        for output in self.files(step, name):
            yield output, parse_json(self.read(output))

    def changed(self, path):
        relative = safe(self.root, path).relative_to(self.root).as_posix()
        candidates = [output for files in self.outputs.values() for output in files
                      if output.path == relative]
        require(candidates, f'no latest approved snapshot for {relative}')
        # A path can also be approved in a later step, with its own revision numbers.
        output = max(candidates, key=lambda candidate: candidate.step)
        before = self.read(output).splitlines()
        after = existing(self.root, relative).read_text(encoding='utf-8').splitlines()
        return diff_ids(before, after)

    def add(self, output, record, action='redo', *, path=None, item=None):
        path = output.path if path is None else path
        item = output.item if item is None else item
        key = (output.step, item, path, record)
        if key not in self.affected or action == 'redo':
            self.affected[key] = {'step': output.step, 'item': item, 'path': path,
                                  'record': record, 'action': action, 'revision': output.revision}

    def timing(self, ids, kinds):
        shots, hard_cues, audio = set(), set(), set()
        if 'line' in kinds:
            # Soft cues originate at the shot board, not in the screenplay.
            screenplay_ids = set().union(*(tokens(self.read(output))
                                           for output in self.files('02', 'screenplay.md')))
            hard_cues.update(key for key in ids & screenplay_ids if re.fullmatch(CUE, key))
        for output, data in self.data('07', 'timing.json'):
            if 'line' in kinds:
                for entry in data['lines'] + data['cues']:
                    speaker = f"({entry.get('speaker_tag', '')})"
                    if not ids.intersection((entry['id'], speaker)):
                        continue
                    audio.add(entry['id'])
                    self.add(output, entry['id'])
                    if entry.get('file'):
                        self.add(output, entry['id'], path=str(
                            safe(self.root, entry['file']).relative_to(self.root)))
                    if entry.get('sync') == 'hard':
                        hard_cues.add(entry['id'])
                    elif entry.get('sync') == 'soft':
                        hard_cues.discard(entry['id'])
                    if 'sync' not in entry or entry['id'] in hard_cues:
                        shots.update(shot for key in ('shot', 'continues_into')
                                     if (shot := entry.get(key)))
        return shots, hard_cues, audio

    def shotboard(self, ids, kinds, audio, hard_cues, shots, sheets):
        panels = set()
        image_panels = set()
        for output, data in self.data('03', 'shotboard.json'):
            for shot in data['shots']:
                shot_id = shot['id']
                if ids.intersection((shot_id, shot['scene'])) or ids.intersection(shot.get('panels', [])):
                    shots.add(shot_id)
                    field = next((kind for kind in ('camera', 'length') if kind in kinds), None)
                    record = {'camera': 'camera', 'length': 'intended_frames'}.get(field)
                    self.add(output, f'{shot_id}.{record}' if field and not shot.get('outline_only')
                             else shot_id, 'review')
                if set(shot.get('dialogue', [])) & (ids | audio) and 'line' in kinds:
                    shots.add(shot_id)
                    self.add(output, f'{shot_id}.dialogue', 'review')
                if set(shot.get('cues', [])) & hard_cues:
                    shots.add(shot_id)
                    self.add(output, f'{shot_id}.cues', 'review')
                if not shot.get('outline_only') and shot_id in shots:
                    panels.update(shot.get('panels', []))
                if sheets.intersection(shot.get('sheets', [])):
                    image_panels.update(shot.get('panels', []))
        return panels, image_panels

    def blender(self, shots, kinds):
        if not shots:
            return
        if 'length' in kinds:
            for output, data in self.data('07', 'timing.json'):
                for shot in data['shots']:
                    if shot['id'] in shots:
                        self.add(output, shot['id'])
        if kinds.intersection(('line', 'camera', 'length')):
            for output, data in self.data('08', 'cut_list.json'):
                for shot in data['shots']:
                    if shot['id'] in shots:
                        self.add(output, shot.get('camera', shot['id']) if 'camera' in kinds else shot['id'])
            for output in self.files('08', 'master.blend'):
                for shot in sorted(shots):
                    self.add(output, shot)

    def images(self, ids, kinds, panels, image_panels, sheets):
        for output in self.outputs['05']:
            match = re.match(PANEL, PurePosixPath(output.path).name)
            if not match:
                continue
            panel = match[0]
            cited = set()
            if sheets and output.path.endswith('.prompt.md'):
                citation = re.search(r'^\*\*Cites:\*\*(.*)$', self.read(output), re.MULTILINE)
                if citation:
                    cited = tokens(citation[1]) & sheets
            camera_panel = 'camera' in kinds and (panel in ids or panel in panels)
            if panel in ids or camera_panel or panel in image_panels or cited:
                action = 'redo' if camera_panel and output.path.endswith('.prompt.md') else 'review'
                self.add(output, panel, action, item=panel)

        hashes = {(entry['path'], entry['sha256']) for (_, item), row in self.approved.items()
                  if row['kind'] == 'select' and item in sheets
                  for entry in row['outputs'] if PurePosixPath(entry['path']).suffix != '.json'}
        for step in ('06', '09'):
            for output in self.outputs[step]:
                if step == '09' and PurePosixPath(output.path).name != 'first_frame.png':
                    continue
                row = self.approved[(step, output.item)]
                panel = PurePosixPath(output.path).stem
                if step == '06' and re.fullmatch(PANEL, panel) and (
                        panel in ids or ('camera' in kinds and panel in panels)
                        or self.cites(row, hashes)):
                    self.add(output, panel, item=panel)
                if step == '09' and self.cites(row, hashes):
                    self.add(output, 'first frame')
        return hashes

    @staticmethod
    def cites(row, hashes):
        return any((entry['path'], entry['sha256']) in hashes for entry in row['inputs'])

    def clips(self, ids, kinds, shots, sheets, audio):
        related = set()
        image_clips = set()
        for output, data in self.data('10', 'refs.json'):
            clip = data['clip']
            matches = {shot['id'] for shot in data['shots']} & shots
            direct = clip in ids
            contains = sorted({reference['label'] for reference in data['references']
                               if 'line' in kinds and (ids | audio).intersection(
                                   reference.get('contains', []))})
            if direct or contains or (matches and kinds.intersection(('line', 'camera', 'length'))):
                related.add(clip)
                for label in contains or [clip]:
                    self.add(output, label)
            if sheets.intersection(data.get('inputs', {}).get('sheets', [])):
                image_clips.add(clip)
                self.add(output, 'inputs.sheets', 'review')
        for output in self.files('09', 'first_frame.prompt.md'):
            if sheets and (output.item in image_clips or sheets & tokens(self.read(output))):
                self.add(output, 'first frame', 'review')
            if output.item in related and kinds.intersection(('camera', 'length')):
                self.add(output, 'first frame', 'review')
        if kinds.intersection(('camera', 'length')):
            for output in self.outputs['09']:
                if output.item in related and PurePosixPath(output.path).name == 'first_frame.png':
                    self.add(output, 'first frame')
        return related

    def takes(self, ids, clips, hashes):
        for (step, item), row in (self.approved | self.discarded).items():
            if step != '10' or '/' not in item:
                continue
            clip, _, take = item.partition('/')
            if (clip not in clips and not ids.intersection((clip, item, take))
                    and not self.cites(row, hashes)):
                continue
            for entry in row['outputs']:
                path = working(entry['path'], row['kind'])
                output = Output(step, item, row['revision'], path, entry['path'], entry['sha256'])
                if row['kind'] == 'reject':
                    # A rejected take is one immutable review record, irrespective of its files.
                    discard = '/'.join(PurePosixPath(path).parts[:4])
                    self.add(output, take, 'none (discarded)', path=discard)
                else:
                    self.add(output, take or clip)

    def mentions(self, ids, kind):
        covered = {(entry['step'], entry['path']) for entry in self.affected.values()}
        patterns = {key: re.compile(rf'(?<!\w){re.escape(key)}(?!\w)') for key in ids}
        for step, outputs in self.outputs.items():
            if step in EXCLUDED.get(kind, ()):
                continue
            for output in outputs:
                path = PurePosixPath(output.path)
                if (step, output.path) in covered:
                    continue
                content = ''
                if path.suffix.lower() not in BINARY_SUFFIXES:
                    try:
                        content = self.read(output)
                    except UnicodeDecodeError:
                        pass
                for token, pattern in sorted(patterns.items()):
                    if pattern.search(output.path) or pattern.search(content):
                        self.add(output, token, 'review')

    def report(self, ids, kind, changed_lines=None):
        kinds = set(KINDS) if kind == 'unknown' else {kind}
        if ids:
            sheets = {key for key in ids if 'image' in kinds and re.fullmatch(SHEET, key)}
            shots, hard_cues, audio = self.timing(ids, kinds)
            shots.update(key for key in ids if re.fullmatch(SHOT, key))
            if kinds.intersection(('camera', 'length')):
                for _, data in self.data('10', 'refs.json'):
                    if data['clip'] in ids:
                        shots.update(shot['id'] for shot in data['shots'])
            panels, image_panels = self.shotboard(ids, kinds, audio, hard_cues, shots, sheets)
            self.blender(shots, kinds)
            hashes = self.images(ids, kinds, panels, image_panels, sheets)
            clips = self.clips(ids, kinds, shots, sheets, audio)
            self.takes(ids, clips, hashes)
            self.mentions(ids, kind)

        affected = sorted(self.affected.values(), key=lambda entry: (
            entry['step'], entry['item'] or '', entry['path'], entry['record']))
        approved_steps = {step for step, _ in self.approved}
        report = {'ids': sorted(ids), 'kind': kind, 'affected': affected,
                  'unaffected_steps': sorted(approved_steps - {entry['step'] for entry in affected})}
        if changed_lines is not None:
            report['changed_lines'] = changed_lines
            if not ids:
                report['message'] = 'no traced records'
        return report


def display(report):
    print('IDs: ' + (', '.join(report['ids']) or 'none') + ' · Kind: ' + report['kind'])
    if 'message' in report:
        print(report['message'])
        for version, lines in report['changed_lines'].items():
            print(version + ': ' + (', '.join(map(str, lines)) or '—'))
    if report['affected']:
        fields = ('step', 'item', 'path', 'record', 'action', 'revision')
        rows = [fields] + [tuple(entry[key] or '—' for key in fields)
                           for entry in report['affected']]
        widths = [max(map(len, column)) for column in zip(*rows)]
        for row in rows:
            print('  '.join(value.ljust(width) for value, width in zip(row, widths)).rstrip())
    print('Unaffected approved steps: ' + (', '.join(report['unaffected_steps']) or 'none'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('production', type=Path)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--id', action='append')
    target.add_argument('--changed', metavar='PATH')
    parser.add_argument('--kind', choices=KINDS, default='unknown')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try:
        root = args.production.resolve()
        require(root.is_dir(), 'production directory does not exist')
        if args.id:
            for value in args.id:
                require(STABLE.fullmatch(value), f'invalid stable ID: {value}')
        preview = Preview(root, records(root, 'approvals'))
        ids, changed_lines = (preview.changed(args.changed) if args.changed is not None
                              else (set(args.id), None))
        report = preview.report(ids, args.kind, changed_lines)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            display(report)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Inspect approved image prompts against the files filling their slots."""
import argparse
from collections import defaultdict
from pathlib import PurePosixPath
import re

from _production import PANEL, digest, existing, safe, working
from _schema import parse_json, validate

IMAGES = {'.png', '.jpg', '.jpeg', '.webp'}
KINDS = ('empty', 'unselected', 'changed', 'orphan')


def image_paths(path):
    if not path.is_dir():
        return []
    return [file for file in path.iterdir() if not file.is_symlink() and file.is_file()
            and file.suffix.lower() in IMAGES]


def inspect_slots(root, active):
    report = defaultdict(lambda: {kind: set() for kind in KINDS})
    expected = set()
    named_images = set()
    approved_hashes = {(step, working(entry['path'])): entry['sha256']
                       for (step, _), row in active.items() if step in ('06', '09')
                       for entry in row['outputs']}
    for (step, _), row in active.items():
        for entry in row['outputs']:
            name = PurePosixPath(working(entry['path']))
            sheet = step == '04' and name.name == 'prompt.md'
            panel = step == '05' and re.fullmatch(PANEL + r'\.prompt\.md', name.name)
            first_frame = step == '09' and name.name == 'first_frame.prompt.md'
            if not (sheet or panel or first_frame):
                continue
            prompt = existing(root, entry['path']).read_text(encoding='utf-8')
            match = re.search(r'^\*\*Slot:\*\*[ \t]+\x60([^\x60\r\n]+)\x60', prompt, re.MULTILINE)
            if match:
                safe(root, match[1])
            fallback = 'candidates/' if sheet else name.name.replace('.prompt.md', '.png')
            path = safe(root, name.parent / (match[1] if match else fallback))
            slot = path.relative_to(root).as_posix()
            destination = '09' if first_frame else '06'
            if not sheet:
                expected.add((destination, slot))
                if not path.is_file():
                    report[destination]['empty'].add(slot)
                else:
                    expected_hash = approved_hashes.get((destination, slot))
                    if expected_hash is not None and digest(path.read_bytes()) != expected_hash:
                        report[destination]['changed'].add(slot)
                named_images.add(path)
                continue

            selection = safe(root, name.parent / 'selected.json')
            selected_path = selection.relative_to(root).as_posix()
            expected.add((destination, selected_path))
            candidates = image_paths(path)
            if path.is_file() and path.suffix.lower() in IMAGES:
                candidates.append(path)
            named_images.update(candidates)
            if selection.is_file():
                data = parse_json(selection.read_text(encoding='utf-8'))
                validate(data, 'selected')
                chosen = safe(root, data['file'])
                named_images.add(chosen)
                if not chosen.is_file() or digest(chosen.read_bytes()) != data['sha256']:
                    report[destination]['changed'].add(selected_path)
            elif candidates:
                report[destination]['unselected'].add(selected_path)
            else:
                report[destination]['empty'].add(slot)

    for directory in ('04_bible', '05_storyboard'):
        for image in safe(root, directory).rglob('*'):
            name = image.relative_to(root)
            if ('rev' not in name.parts and image.suffix.lower() in IMAGES
                    and not image.is_symlink() and safe(root, name).is_file()
                    and image not in named_images):
                report['06']['orphan'].add(name.as_posix())
    return ({step: {kind: sorted(paths) for kind, paths in by_kind.items()}
             for step, by_kind in sorted(report.items())}, expected)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()

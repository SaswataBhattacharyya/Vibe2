"""File H3 takes for review and move them to approved or discarded (step 10).

    takes.py file <production> --clip C01 --video <path> [--seed N] [--job-id ID]
        copies the video into 10_takes/C01/review/T###/take.mp4 with the clip's prompt, seed and
        request, and checks the decoded frame count against the clip's H3 length
    takes.py decide <production> --clip C01 --take T001 approve|discard [--reason "..."]
        moves the take to 10_takes/C01/approved/T001/ or discarded/T001/ (reason.md written)
    takes.py list <production>

The owner's decision is still recorded with approve.py (approve --step 10 --item C01/T001, or
reject with --reason). This tool only files media; it generates nothing.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

from _production import CLIP, TAKE, atomic, json_bytes, safe
from _schema import Refusal, require
import clips

STATES = ('review', 'approved', 'discarded')


def take_folders(root, clip):
    found = {}
    for state in STATES:
        base = safe(root, f'10_takes/{clip}/{state}')
        if base.is_dir():
            for path in sorted(base.iterdir()):
                if path.is_dir() and re.fullmatch(TAKE, path.name):
                    found[path.name] = (state, path)
    return found


def file_take(root, clip, video, seed=None, job_id=None, origin=None, *, source_name=None, tool=None):
    require(re.fullmatch(CLIP, clip), 'invalid clip ID')
    entry = next((row for row in clips.plan(root)['clips'] if row['clip'] == clip), None)
    require(entry is not None, f'{clip} is not in the clip plan')
    source = Path(video).expanduser().resolve()
    require(source.is_file(), f'missing video: {video}')
    existing_ids = take_folders(root, clip)
    number = max((int(name[1:]) for name in existing_ids), default=0) + 1
    take = f'T{number:03d}'
    folder = safe(root, f'10_takes/{clip}/review/{take}')
    decoded = clips.frame_count(source)
    require(decoded > 0, 'empty video')
    prompt = safe(root, f'10_takes/{clip}/h3.prompt.txt')
    is_imported = entry['route'] == 'imported'
    ed_frames = max(1, decoded) if is_imported else entry['editorial_frames']
    req_frames = max(1, decoded) if is_imported else entry['request_frames']
    request = {'clip': clip, 'take': take, 'route': entry['route'], 'job_id': job_id,
               'request_frames': req_frames, 'editorial_frames': ed_frames,
               'decoded_frames': decoded, 'source_name': source_name or source.name}
    if origin is not None:
        request['origin'] = origin
    if tool:
        request['external_tool'] = tool
    import tempfile
    from _media_preview import browser_copy
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        staging = Path(temp) / take
        staging.mkdir()
        shutil.copyfile(source, staging / 'take.mp4')
        if origin is not None:
            browser_copy(staging / 'take.mp4')
        (staging / 'h3.prompt.txt').write_bytes(prompt.read_bytes() if prompt.is_file() else b'')
        (staging / 'seed.txt').write_text(f'{seed if seed is not None else "unknown"}\n', encoding='utf-8')
        atomic(staging / 'request.json', json_bytes(request))
        staging.rename(folder)
    report = {'take': f'{clip}/{take}', 'folder': folder.relative_to(root).as_posix(),
              'decoded_frames': decoded, 'request_frames': req_frames}
    if not is_imported and decoded < entry['editorial_frames']:
        report['problem'] = (f'take is {decoded} frames, shorter than the {entry["editorial_frames"]} '
                             'the edit keeps; it cannot be used without a retake')
    elif not is_imported and decoded != entry['request_frames']:
        report['note'] = 'decoded length differs from the request; the edit trims to the editorial length'
    return report


def decide(root, clip, take, decision, reason=None):
    found = take_folders(root, clip)
    require(take in found, f'{clip}/{take} does not exist')
    state, folder = found[take]
    require(state == 'review', f'{clip}/{take} is already {state}')
    target_state = 'approved' if decision == 'approve' else 'discarded'
    if target_state == 'discarded':
        require(reason and reason.strip(), 'a discarded take needs its reason')
        (folder / 'reason.md').write_text(reason.strip() + '\n', encoding='utf-8')
    target = safe(root, f'10_takes/{clip}/{target_state}/{take}')
    target.parent.mkdir(parents=True, exist_ok=True)
    folder.rename(target)
    relative = target.relative_to(root).as_posix()
    files = sorted(path.relative_to(root).as_posix() for path in target.iterdir() if path.is_file())
    if target_state == 'approved':
        record = (f'approve.py <production> approve --step 10 --item {clip}/{take} --files '
                  + ' '.join(files))
    else:
        record = (f'approve.py <production> reject --step 10 --item {clip}/{take} '
                  f'--reason {relative}/reason.md')
    return {'take': f'{clip}/{take}', 'now': target_state, 'files': files, 'record_with': record}


def listing(root):
    result = {}
    for entry in clips.plan(root)['clips']:
        result[entry['clip']] = {take: state for take, (state, _) in take_folders(root, entry['clip']).items()}
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    add = sub.add_parser('file')
    add.add_argument('production', type=Path)
    add.add_argument('--clip', required=True)
    add.add_argument('--video', required=True)
    add.add_argument('--seed', type=int)
    add.add_argument('--job-id')
    pick = sub.add_parser('decide')
    pick.add_argument('production', type=Path)
    pick.add_argument('--clip', required=True)
    pick.add_argument('--take', required=True)
    pick.add_argument('decision', choices=('approve', 'discard'))
    pick.add_argument('--reason')
    show = sub.add_parser('list')
    show.add_argument('production', type=Path)
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        if args.command == 'file':
            result = file_take(root, args.clip, args.video, args.seed, args.job_id)
        elif args.command == 'decide':
            result = decide(root, args.clip, args.take, args.decision, args.reason)
        else:
            result = listing(root)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 3 if 'problem' in result else 0
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except OSError as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

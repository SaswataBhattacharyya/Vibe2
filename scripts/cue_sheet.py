"""Export the locked cut's cue sheet for audio post (step 11).

    cue_sheet.py export <production> [--take C01=<video>] [--partial] [--cut 11_edit/locked_cut.mp4]

Every cut, line, effect and ambience at its master frame, for the clips in the locked cut. Positions
come from the step 07 timing (shot board lengths and estimated line windows). H3 decides where a line
actually falls inside its take: the owner confirms the sheet against the locked cut, and any line
that moved is corrected by hand with "source": "measured". Nothing here generates media.
"""
import argparse
import json
from pathlib import Path
import re
import sys

from _production import CLIP, approvals, atomic, json_bytes, records, safe
from _schema import Refusal, parse_json, require, validate
import clips
import edit
from timing import TIMING

CUE_SHEET = '11_edit/cue_sheet.json'


def export(root, overrides=None, partial=False, cut=edit.LOCKED_CUT):
    plan, chosen, _ = edit.choose_takes(root, overrides or {}, partial)
    fps = plan['fps']
    active = approvals(records(root, 'approvals'))
    timing = clips.approved_json(root, active, '07', TIMING)
    if timing is None and safe(root, TIMING).is_file():
        timing = parse_json(safe(root, TIMING).read_text(encoding='utf-8'))
    start = chosen[0][0]['master_start']
    end = start + sum(entry['editorial_frames'] for entry, _ in chosen) - 1
    rows, events = [], []
    for entry, path in chosen:
        clip_end = entry['master_start'] + entry['editorial_frames'] - 1
        take = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
        rows.append({'clip': entry['clip'], 'take': take, 'master_start': entry['master_start'],
                     'master_end': clip_end})
        for shot in entry['shots']:
            frame = entry['master_start'] + shot['clip_local_start']
            events.append({'kind': 'cut', 'id': shot['id'], 'clip': entry['clip'], 'master_start': frame,
                           'seconds': round((frame - start) / fps, 3), 'source': 'shot board'})

    def inside(first, last):
        return last >= start and first <= end

    for line in (timing or {}).get('lines', []):
        if inside(line['master_start'], line['master_end']):
            events.append({'kind': 'line', 'id': line['id'], 'master_start': line['master_start'],
                           'master_end': line['master_end'], 'seconds': round((line['master_start'] - start) / fps, 3),
                           'text': line['text'], 'speaker': line['speaker'], 'source': 'timing'})
    for cue in (timing or {}).get('cues', []):
        first = cue.get('master_frame', cue.get('master_start'))
        last = cue.get('master_end', first)
        if first is None or not inside(first, last):
            continue
        kind = {'music': 'music_hint', 'ambience': 'ambience'}.get(cue['kind'], 'sfx')
        event = {'kind': kind, 'id': cue['id'], 'master_start': max(first, start),
                 'seconds': round((max(first, start) - start) / fps, 3),
                 'text': cue.get('description', ''), 'source': 'timing'}
        if 'master_end' in cue:
            event['master_end'] = min(last, end)
        events.append(event)
    events.sort(key=lambda event: (event['master_start'], event['kind'] != 'cut', event['id']))
    locked = safe(root, cut)
    total = clips.frame_count(locked) if locked.is_file() else end - start + 1
    data = {'fps': fps, 'locked_cut': cut, 'total_frames': total, 'clips': rows, 'events': events}
    validate(data, 'cue_sheet')
    atomic(safe(root, CUE_SHEET), json_bytes(data))
    if total != end - start + 1:
        data['problem'] = f'locked cut has {total} frames, the clips add up to {end - start + 1}'
    return data


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    command = sub.add_parser('export')
    command.add_argument('production', type=Path)
    command.add_argument('--take', action='append', default=[], metavar='CLIP=VIDEO')
    command.add_argument('--partial', action='store_true')
    command.add_argument('--cut', default=edit.LOCKED_CUT)
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        overrides = {}
        for item in args.take:
            clip, _, video = item.partition('=')
            require(re.fullmatch(CLIP, clip) and video, f'--take must be CLIP=VIDEO, got {item}')
            overrides[clip] = video
        result = export(root, overrides, args.partial, args.cut)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 3 if 'problem' in result else 0
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

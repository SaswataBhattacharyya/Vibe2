"""Plan H3 clips (step 09): lengths, routes, direct-H3 picture drafts and clip checks.

    clips.py plan <production>                 every clip: shots, offsets, editorial and H3 lengths, route
    clips.py draft-direct <production> --clip C01
                                               start 09_clips/C01/refs_direct.json for the agent to edit
    clips.py export <production> --clip C01    Blender clip: copy the rendered guide and its first frame
                                               into 09_clips/C01/ and check the frame count
    clips.py frames <production> <video>       decoded frame count of any video

Lengths come from the approved timing revision (step 07) when there is one, otherwise from the
approved shot board. Nothing here generates media.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys

from _production import approvals, approved_file, atomic, existing, json_bytes, records, safe
from _schema import Refusal, parse_json, request_length, require
import route as routes
from timing import BOARD, TIMING, audio_tool

MAX_REQUEST = 345


def approved_json(root, active, step, name):
    path = approved_file(root, active, step, name)
    return parse_json(path.read_text(encoding='utf-8')) if path else None


def plan(root):
    active = approvals(records(root, 'approvals'))
    board = approved_json(root, active, '03', BOARD)
    require(board is not None, 'no approved shot board')
    timing = approved_json(root, active, '07', TIMING)
    shots = {shot['id']: shot for shot in board['shots']}
    frames = ({shot['id']: shot['frames'] for shot in timing['shots']} if timing
              else {ident: shots[ident]['intended_frames'] for ident in board['order']})
    starts, start = {}, 0
    for ident in board['order']:
        starts[ident] = start
        start += frames[ident]
    route = routes.read(root)
    result = []
    for clip in board['clip_plan']:
        rows, local = [], 0
        for ident in clip['shots']:
            rows.append({'id': ident, 'clip_local_start': local, 'frames': frames[ident]})
            local += frames[ident]
        request = request_length(local)
        entry = {'clip': clip['clip'], 'route': routes.for_clip(route, clip['clip']),
                 'master_start': starts[clip['shots'][0]], 'shots': rows,
                 'cut_offsets': [row['clip_local_start'] for row in rows[1:]],
                 'editorial_frames': local, 'request_frames': request,
                 'pad_tail_frames': request - local, 'seconds': round(request / board['fps'], 3)}
        if request > MAX_REQUEST:
            entry['problem'] = f'compiles to {request} frames (over {MAX_REQUEST}); regroup at an approved cut'
        result.append(entry)
    return {'timing_source': 'step 07' if timing else 'shot board', 'fps': board['fps'], 'clips': result}


def panel_heads(root, active):
    """Approved panels by (shot, frame): '# P003 · S03 frame 0 · title'."""
    heads = {}
    for (step, _), row in active.items():
        if step != '05':
            continue
        for entry in row['outputs']:
            name = PurePosixPath(entry['path']).name
            match = re.fullmatch(r'(P[0-9]{3})\.prompt\.md', name)
            if match:
                text = existing(root, entry['path']).read_text(encoding='utf-8')
                head = re.search(r'^#\s*P[0-9]{3}\s*·\s*(S[0-9]{2})\s+frame\s+([0-9]+)', text, re.MULTILINE)
                if head:
                    heads[(head[1], int(head[2]))] = match[1]
    return heads


def approved_panel_image(root, active, panel):
    for (step, _), row in active.items():
        if step == '06':
            for entry in row['outputs']:
                if PurePosixPath(entry['path']).name == f'{panel}.png':
                    return entry['path']
    return None


def selected_sheets(root, active):
    found = {}
    for (step, item), row in active.items():
        if step == '06' and item and not item.startswith('P'):
            for entry in row['outputs']:
                if entry['path'].endswith('selected.json'):
                    data = parse_json(existing(root, entry['path']).read_text(encoding='utf-8'))
                    found[data['sheet']] = data['file']
    return found


def draft_direct(root, clip_id):
    """A starting proposal. The agent prunes it and writes each `why` before showing the owner."""
    active = approvals(records(root, 'approvals'))
    board = approved_json(root, active, '03', BOARD)
    clip = next((entry for entry in plan(root)['clips'] if entry['clip'] == clip_id), None)
    require(clip is not None, f'{clip_id} is not in the clip plan')
    require(clip['route'] == 'direct_h3', f'{clip_id} uses the Blender guide; switch its route first')
    shots = {shot['id']: shot for shot in board['shots']}
    first = clip['shots'][0]['id']
    references = []
    panel = panel_heads(root, active).get((first, 0))
    image = approved_panel_image(root, active, panel) if panel else None
    if image:
        references.append({'kind': 'first_frame', 'file': image, 'source': panel,
                           'role': 'first frame of [Shot 1]',
                           'why': f'{panel} is the approved panel at {first} frame 0.'})
    sheets = selected_sheets(root, active)
    seen = []
    for row in clip['shots']:
        for sheet in shots[row['id']].get('sheets', []):
            if sheet in sheets and sheet not in seen:
                seen.append(sheet)
    for sheet in seen:
        kind = {'CHR': 'character', 'SET': 'location', 'PRP': 'prop'}[sheet[:3]]
        if kind == 'location' and image:
            continue  # the first frame already shows the place
        references.append({'kind': kind, 'file': sheets[sheet], 'source': sheet,
                           'role': f'{sheet} as on its sheet',
                           'why': 'CHECK: keep only if not clear in the first frame, or it enters later.'})
    for number, entry in enumerate(references, 1):
        entry['label'] = f'<Picture {number}>'
    timing = approved_json(root, active, '07', TIMING) or {}
    in_clip = {row['id'] for row in clip['shots']}
    lines = [line['id'] for line in timing.get('lines', []) if line['shot'] in in_clip]
    if not timing:
        lines = [line for row in clip['shots'] for line in shots[row['id']].get('dialogue', [])]
    legend = board.get('sound_cues', {})
    cues = []
    for row in clip['shots']:
        for cue in shots[row['id']].get('cues', []):
            text = legend.get(cue, {}).get('description', '')
            if cue not in cues and 'music' not in text.lower():
                cues.append(cue)
    sound = '; '.join(f"{cue}: {legend[cue]['description']}" for cue in cues if cue in legend)
    data = {'clip': clip_id, 'route': 'direct_h3', 'fps': board['fps'], 'shots': clip['shots'],
            'editorial_frames': clip['editorial_frames'], 'request_frames': clip['request_frames'],
            'references': references, 'prompt_file': f'09_clips/{clip_id}/h3.prompt.txt',
            'sound': sound, 'dialogue': lines}
    require(references, f'{clip_id}: no approved panel or selected sheet to propose')
    atomic(safe(root, f'09_clips/{clip_id}/refs_direct.json'), json_bytes(data))
    return data


def frame_count(path):
    probe = audio_tool('ffprobe')
    result = subprocess.run([probe, '-v', 'error', '-count_frames', '-select_streams', 'v:0',
                             '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', str(path)],
                            capture_output=True, text=True)
    require(result.returncode == 0 and result.stdout.strip().isdigit(),
            f'{path.name}: could not count frames')
    return int(result.stdout.strip())


def export(root, clip_id):
    clip = next((entry for entry in plan(root)['clips'] if entry['clip'] == clip_id), None)
    require(clip is not None, f'{clip_id} is not in the clip plan')
    require(clip['route'] == 'blender', f'{clip_id} is a direct-H3 clip; it has no Blender guide')
    source = existing(root, f'08_blender/clips/{clip_id}_color.mp4')
    still = existing(root, f'08_blender/clips/{clip_id}_first_frame_blender.png')
    count = frame_count(source)
    require(count == clip['request_frames'],
            f'{clip_id}: Blender clip has {count} frames, expected {clip["request_frames"]}')
    target = safe(root, f'09_clips/{clip_id}')
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target / 'clip.mp4')
    shutil.copyfile(still, target / 'first_frame_blender.png')
    return {'clip': clip_id, 'frames': count, 'files': [f'09_clips/{clip_id}/clip.mp4',
                                                        f'09_clips/{clip_id}/first_frame_blender.png']}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    for name in ('plan', 'draft-direct', 'export', 'frames'):
        command = sub.add_parser(name)
        command.add_argument('production', type=Path)
        if name in ('draft-direct', 'export'):
            command.add_argument('--clip', required=True)
        if name == 'frames':
            command.add_argument('video')
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        if args.command == 'plan':
            result = plan(root)
        elif args.command == 'draft-direct':
            result = draft_direct(root, args.clip)
        elif args.command == 'export':
            result = export(root, args.clip)
        else:
            result = {'video': args.video, 'frames': frame_count(existing(root, args.video))}
        print(json.dumps(result, indent=2, sort_keys=True))
        return 3 if any('problem' in clip for clip in result.get('clips', [])) else 0
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

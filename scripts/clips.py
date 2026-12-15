"""Clips and route (step 07) and the clip records H3 needs (step 10).

    clips.py plan <production> [--write]       every clip: shots, offsets, editorial and H3 lengths, route;
                                               --write saves 07_clips/clip_plan.json for approval
    clips.py draft-direct <production> --clip C01
                                               start 07_clips/C01/refs_direct.json for the agent to edit
    clips.py check-guide <production> --clip C01 [--variant gray|color]
                                               Blender clip: frame count of 08_blender/clips/C01_guide.mp4
    clips.py draft-refs <production> --clip C01
                                               Blender clip: start 10_takes/C01/refs.json from the approved
                                               cut list, guide and first frame
    clips.py frames <production> <video>       decoded frame count of any video

Lengths come from the step 07 timing (approved, else the working 07_clips/timing.json), otherwise
from the approved shot board. Nothing here generates media.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

from _production import approvals, approved_file, atomic, existing, json_bytes, records, safe
from _schema import Refusal, parse_json, request_length, require, validate
import _slots_import as slots_import
import route as routes
from timing import BOARD, CUT_LIST, TIMING, audio_tool

CLIP_PLAN = '07_clips/clip_plan.json'

MAX_REQUEST = 345


def approved_json(root, active, step, name):
    path = approved_file(root, active, step, name)
    return parse_json(path.read_text(encoding='utf-8')) if path else None


def plan(root):
    active = approvals(records(root, 'approvals'))
    info = slots_import.clip_order(root, active)
    route = routes.read(root)
    if info['mode'] == 'import':
        import takes as takes_mod
        slots_doc = info['slots']
        fps = int(slots_doc.get('fps') or 24)
        approved_takes = slots_import._approved_take_ids(active)
        result, master = [], 0
        for cid in info['order']:
            folders = takes_mod.take_folders(root, cid)
            chosen_dir = None
            app_tid = approved_takes.get(cid)
            if app_tid and app_tid in folders:
                chosen_dir = folders[app_tid][1]
            else:
                cands = [(tid, fp) for tid, (st, fp) in folders.items() if st in ('approved', 'review')]
                if cands:
                    chosen_dir = max(cands, key=lambda x: x[0])[1]
            length = fps * 5
            if chosen_dir is not None:
                rfile = chosen_dir / 'request.json'
                if rfile.is_file():
                    rdoc = parse_json(rfile.read_text(encoding='utf-8'))
                    length = max(1, int(rdoc.get('decoded_frames') or rdoc.get('editorial_frames') or length))
                elif (chosen_dir / 'take.mp4').is_file():
                    _, frames = slots_import.probe_video(chosen_dir / 'take.mp4')
                    if frames:
                        length = max(1, frames)
            c_route = routes.for_clip(route, cid)
            req_len = length if c_route == 'imported' else request_length(length)
            result.append({
                'clip': cid,
                'route': c_route,
                'master_start': master,
                'shots': [],
                'cut_offsets': [],
                'editorial_frames': length,
                'request_frames': req_len,
                'pad_tail_frames': max(0, req_len - length),
                'seconds': round(length / fps, 3),
            })
            master += length
        return {'timing_source': 'slots', 'fps': fps, 'default_route': route['default'], 'clips': result}

    board = info['board']
    require(board is not None, 'no approved shot board')
    timing = approved_json(root, active, '07', TIMING)
    if timing is None and safe(root, TIMING).is_file():
        timing = parse_json(safe(root, TIMING).read_text(encoding='utf-8'))
    shots = {shot['id']: shot for shot in board['shots']}
    frames = ({shot['id']: shot['frames'] for shot in timing['shots']} if timing
              else {ident: shots[ident]['intended_frames'] for ident in board['order']})
    starts, start = {}, 0
    for ident in board['order']:
        starts[ident] = start
        start += frames[ident]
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
    return {'timing_source': 'step 07' if timing else 'shot board', 'fps': board['fps'],
            'default_route': route['default'], 'clips': result}


def write_plan(root):
    data = plan(root)
    validate(data, 'clip_plan')
    atomic(safe(root, CLIP_PLAN), json_bytes(data))
    return data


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
    made = approved_file(root, active, '09', f'09_first_frames/{clip_id}/first_frame.png')
    if made:
        image = made.relative_to(root).as_posix()
        references.append({'kind': 'first_frame', 'file': image, 'source': f'{clip_id} first frame',
                           'role': 'first frame of [Shot 1]',
                           'why': f'The approved step-09 first frame of {clip_id}.'})
    elif image:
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
            'references': references, 'prompt_file': f'10_takes/{clip_id}/h3.prompt.txt',
            'sound': sound, 'dialogue': lines}
    require(references, f'{clip_id}: no approved panel or selected sheet to propose')
    atomic(safe(root, f'07_clips/{clip_id}/refs_direct.json'), json_bytes(data))
    return data


def frame_count(path):
    probe = audio_tool('ffprobe')
    result = subprocess.run([probe, '-v', 'error', '-count_frames', '-select_streams', 'v:0',
                             '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', str(path)],
                            capture_output=True, text=True)
    require(result.returncode == 0 and result.stdout.strip().isdigit(),
            f'{path.name}: could not count frames')
    return int(result.stdout.strip())


def clip_entry(root, clip_id, route):
    clip = next((entry for entry in plan(root)['clips'] if entry['clip'] == clip_id), None)
    require(clip is not None, f'{clip_id} is not in the clip plan')
    require(clip['route'] == route, f"{clip_id} uses the {clip['route']} route")
    return clip


def guide_path(clip_id, variant='gray'):
    return f'08_blender/clips/{clip_id}_guide.mp4' if variant == 'gray' else f'08_blender/clips/{clip_id}_guide_{variant}.mp4'


def check_guide(root, clip_id, variant='gray'):
    clip = clip_entry(root, clip_id, 'blender')
    name = guide_path(clip_id, variant)
    count = frame_count(existing(root, name))
    result = {'clip': clip_id, 'guide': name, 'frames': count, 'request_frames': clip['request_frames']}
    if count != clip['request_frames']:
        result['problem'] = f'{name} has {count} frames, expected {clip["request_frames"]}'
    return result


def draft_refs(root, clip_id, variant='gray'):
    """Blender-route clip record for H3 (step 10). The agent fills pad_source and roles before approval."""
    active = approvals(records(root, 'approvals'))
    clip = clip_entry(root, clip_id, 'blender')
    cuts = approved_file(root, active, '08', CUT_LIST)
    require(cuts is not None, 'needs an approved step 08 cut list')
    revision = cuts.relative_to(root).parent.as_posix()
    cut_list = parse_json(cuts.read_text(encoding='utf-8'))
    ranges = {shot['id']: shot for shot in cut_list['shots']}
    rows, local = [], 0
    for row in clip['shots']:
        frames = ranges[row['id']]['master_end'] - ranges[row['id']]['master_start'] + 1
        rows.append({'id': row['id'], 'clip_local_start': local, 'frames': frames})
        local += frames
    request = request_length(local)
    first = approved_file(root, active, '09', f'09_first_frames/{clip_id}/first_frame.png')
    board = approved_json(root, active, '03', BOARD)
    shots = {shot['id']: shot for shot in board['shots']}
    sheets = []
    for row in rows:
        sheets += [sheet for sheet in shots[row['id']].get('sheets', []) if sheet not in sheets]
    data = {'clip': clip_id, 'fps': board['fps'], 'cut_list_revision': revision,
            'master_start': ranges[rows[0]['id']]['master_start'], 'shots': rows,
            'cut_offsets': [row['clip_local_start'] for row in rows[1:]],
            'editorial_frames': local, 'request_frames': request, 'reference_frames': request,
            'decoded_frames': None, 'pad_tail_frames': request - local,
            'pad_source': 'CHECK: name the rendered outgoing action in the tail.',
            'trim': {'keep_from': 0, 'keep_frames': local, 'applied': False},
            'guide_variant': 'A' if variant == 'gray' else 'C',
            'references': [
                {'label': '<Video 1>', 'file': guide_path(clip_id, variant),
                 'role': 'Camera movement, cuts, timing and blocking (silent guide)',
                 'retention': 'fully_preserved', 'include_paired_soundtrack': False},
                {'label': '<Picture 1>', 'file': f'09_first_frames/{clip_id}/first_frame.png',
                 'role': 'First frame of [Shot 1]', 'retention': 'fully_preserved'}],
            'inputs': {'first_frame_blender': f'08_blender/clips/{clip_id}_first_frame_blender.png',
                       'sheets': sheets, 'continuity_anchor': None},
            'checks': {'compiled_within_limit': request <= MAX_REQUEST, 'limit_frames': MAX_REQUEST}}
    if first is None:
        data['pad_source'] += ' First frame not approved yet (step 09).'
    validate(data, 'refs')
    atomic(safe(root, f'10_takes/{clip_id}/refs.json'), json_bytes(data))
    return data


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    for name in ('plan', 'draft-direct', 'check-guide', 'draft-refs', 'frames'):
        command = sub.add_parser(name)
        command.add_argument('production', type=Path)
        if name == 'plan':
            command.add_argument('--write', action='store_true')
        if name in ('draft-direct', 'check-guide', 'draft-refs'):
            command.add_argument('--clip', required=True)
        if name in ('check-guide', 'draft-refs'):
            command.add_argument('--variant', choices=('gray', 'color'), default='gray')
        if name == 'frames':
            command.add_argument('video')
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        if args.command == 'plan':
            result = write_plan(root) if args.write else plan(root)
        elif args.command == 'draft-direct':
            result = draft_direct(root, args.clip)
        elif args.command == 'check-guide':
            result = check_guide(root, args.clip, args.variant)
        elif args.command == 'draft-refs':
            result = draft_refs(root, args.clip, args.variant)
        else:
            result = {'video': args.video, 'frames': frame_count(existing(root, args.video))}
        print(json.dumps(result, indent=2, sort_keys=True))
        return 3 if 'problem' in result or any('problem' in clip for clip in result.get('clips', [])) else 0
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

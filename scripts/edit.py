"""Stitch the approved H3 takes into the locked cut (step 11).

    edit.py assemble <production>                         the locked cut, from approved takes only
    edit.py assemble <production> --preview [--take C01=<video>] [--partial] [--out 11_edit/preview.mp4]

Each clip's take is trimmed to the clip's editorial length (the H3 padding is at the tail) and the
takes are joined in clip order with their own H3 sound.

The locked cut uses only what the owner approved: the approved clip timing (step 07) and, per clip,
the take named in 11_edit/edit.json or else the latest approved take, read from its frozen revision
and checked against the hash in the approval record. A preview may use any video (--take) or only
some clips (--partial, consecutive clips); it is written to 11_edit/preview.mp4, never to the locked
cut. Music and other audio post happen on the locked cut at step 12 (audio_post.py). Nothing here
generates media.

11_edit/edit.json (optional): {"takes": {"C01": "T002"}, "take_gain_db": 0, "notes": ["..."]}
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from _production import CLIP, TAKE, approvals, digest, existing, latest, output_path, records, safe
from _schema import Refusal, parse_json, require
import _slots_import as slots_import
import clips
import route
from timing import SAMPLE_RATE, audio_tool

VIDEO = ('.mp4', '.mov', '.webm')
DEFAULT_PICTURE = (1344, 768)
EDIT = '11_edit/edit.json'
LOCKED_CUT = '11_edit/locked_cut.mp4'
PREVIEW = '11_edit/preview.mp4'


def frozen(root, entry):
    """A frozen approved file, refused if its bytes no longer match the approval record."""
    path = existing(root, entry['path'])
    require(digest(path.read_bytes()) == entry['sha256'], f"{entry['path']} changed after it was approved")
    return path


def approved_take(root, active, clip, take=None):
    """The approved take's frozen video: the named take, or the latest approved one."""
    rows = {item.partition('/')[2]: row for (step, item), row in active.items()
            if step == '10' and item and item.startswith(clip + '/')}
    if take is None:
        if not rows:
            return None
        take = max(rows)
    require(take in rows, f'{clip}/{take} is not an approved take')
    outputs = {entry['path']: entry for entry in rows[take]['outputs']}
    prefix = f"10_takes/{clip}/{take}/rev/{rows[take]['revision']}"
    request = outputs.get(prefix + '/request.json')
    video = outputs.get(prefix + '/take.mp4')
    require(request and video, f'{clip}/{take} requires request.json and take.mp4')
    data = parse_json(frozen(root, request).read_text(encoding='utf-8'))
    check_request(data, clip, take, route.read(root))
    return frozen(root, video)


def check_request(data, clip, take, routes):
    require((data['clip'], data['take']) == (clip, take), f'{clip}/{take}: request.json names another take')
    now = route.for_clip(routes, clip)
    require(data['route'] == now, f"{clip}/{take} was made for the {data['route']} route; {clip} is now {now}: "
            'approve a take for the new route, or switch the route back')


def selected_takes(root, active):
    """Use the same explicit selection or highest approved take for state, inputs and assembly."""
    selected = {}
    rows = records(root, 'approvals')
    for row in rows:
        item = row.get('item')
        if row['step'] == '10' and item and '/' in item and active.get(('10', item)) == row:
            clip, take = item.split('/')
            selected[clip] = take
    named = edit_settings(root).get('takes', {})
    require(isinstance(named, dict), 'edit.json: takes must be an object')
    decisions = latest(rows)
    for clip, value in named.items():
        match = re.search(TAKE, str(value))
        require(match, f'edit.json: {clip} must name a take such as T002')
        decision = decisions.get(('10', f'{clip}/{match[0]}'), {})
        if decision.get('kind') not in ('reject', 'discard'):
            selected[clip] = match[0]
    return selected


def check_cut_takes(root, sheet):
    """A cue sheet cannot carry a previous route's takes into a new cut or final mix."""
    _, chosen, _ = choose_takes(root, {})
    expected = [(entry['clip'], path.relative_to(root).as_posix()) for entry, path in chosen]
    require(not sheet.get('preview') and sheet['locked_cut'] == LOCKED_CUT and
            [(entry['clip'], entry['take']) for entry in sheet['clips']] == expected,
            'cue_sheet.json does not match the selected approved takes: reassemble and export the cue sheet')


def has_audio(path):
    result = subprocess.run([audio_tool('ffprobe'), '-v', 'error', '-select_streams', 'a', '-show_entries',
                             'stream=index', '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    return bool(result.stdout.strip())


def video_size(path):
    result = subprocess.run([audio_tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                             'stream=width,height', '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    width, height = (int(value) for value in result.stdout.strip().split(','))
    return width, height


def edit_settings(root):
    path = safe(root, EDIT)
    settings = parse_json(path.read_text(encoding='utf-8')) if path.is_file() else {}
    require(isinstance(settings, dict), 'edit.json must be an object')
    require('music' not in settings, 'music belongs to step 12: move it to 12_audio/audio_post.json')
    return settings


def _approved_edit_video(root, active, ed, preview=False):
    eid = ed['id']
    row = active.get(('11', eid))
    if row is not None:
        prefix = f"11_edit/edits/{eid}/rev/{row['revision']}"
        outputs = {entry['path']: entry for entry in row['outputs']}
        video = outputs.get(prefix + '/edit.mp4')
        require(video is not None, f'edit {eid} approval is missing edit.mp4')
        return frozen(root, video)
    require(preview, f'edit {eid} is not approved')
    return existing(root, ed['file'])


def choose_takes(root, overrides, partial=False, preview=False, use_edits=True):
    """The take (or covering approved edit) per clip, in clip order, and the clips with no take."""
    require(preview or not (overrides or partial), '--take and --partial make a preview: pass --preview')
    active = approvals(records(root, 'approvals'))
    require(preview or ('07', None) in active, 'the locked cut needs the approved step 07 clip timing')
    plan = clips.plan(root)
    if not preview and plan.get('timing_source') == 'slots':
        entry = next((out for out in active['07', None]['outputs']
                      if out['path'].endswith('/slots.json')), None)
        require(entry and frozen(root, entry).read_bytes() == existing(root, slots_import.SLOTS_FILE).read_bytes(),
                'slot list changed since step 07 approval')
    order = [entry['clip'] for entry in plan['clips']]
    selected = selected_takes(root, active)

    # §5: Approved edits replace the contiguous clips they cover; stale edits fall back to their selected clips.
    edits_by_start = {}
    covered_by_edit = {}
    alone_covered = set()
    if use_edits:
        for ed, st in slots_import.timeline_edits(root, active, order):
            eid = ed['id']
            if st == 'stale':
                continue
            if st != 'approved':
                continue
            epath = _approved_edit_video(root, active, ed, preview=preview)
            covers = list(ed['covers'])
            for cid in covers:
                require(cid not in covered_by_edit, f'overlapping approved edits cover {cid}')
                covered_by_edit[cid] = eid
                if ed.get('alone'):
                    alone_covered.add(cid)
            edits_by_start[covers[0]] = (ed, epath)

    chosen, missing = [], []
    for entry in plan['clips']:
        clip = entry['clip']
        if clip in covered_by_edit:
            if clip not in alone_covered and not overrides.get(clip):
                tpath = approved_take(root, active, clip, selected.get(clip))
                if tpath is None or not tpath.is_file():
                    missing.append(clip)
                    continue
            if clip in edits_by_start:
                ed, epath = edits_by_start[clip]
                eframes = ed.get('decoded_frames') or clips.frame_count(epath)
                edit_entry = {
                    'clip': ed['id'],
                    'covers': list(ed['covers']),
                    'shots': [],
                    'master_start': entry['master_start'],
                    'editorial_frames': max(1, int(eframes)),
                }
                chosen.append((edit_entry, epath))
            continue
        path = overrides.get(clip)
        if path:
            path = Path(path).expanduser().resolve()
        else:
            path = approved_take(root, active, clip, selected.get(clip))
        if path is None or not path.is_file():
            missing.append(clip)
            continue
        chosen.append((entry, path))
    require(chosen, 'no takes to assemble')
    require(partial or not missing, f'no take for {", ".join(missing)}; pass --partial to assemble the rest')
    # Clips must form one run on the master timeline, so later audio post maps without gaps.
    included_slots = [cid for entry, _ in chosen for cid in (entry.get('covers') or [entry['clip']])]
    first = order.index(included_slots[0])
    require(included_slots == order[first:first + len(included_slots)], 'assembled clips must be consecutive')
    cursor = chosen[0][0]['master_start']
    for entry, path in chosen:
        if plan['timing_source'] == 'slots' and (entry.get('covers') or entry.get('route') == 'imported'):
            duration, _ = slots_import.probe_video(path)
            if duration:
                entry['editorial_frames'] = max(1, round(duration * plan['fps']))
        entry['master_start'] = cursor
        cursor += entry['editorial_frames']
    return plan, chosen, missing


def assemble(root, overrides=None, partial=False, out=None, preview=False):
    overrides = overrides or {}
    out = out or (PREVIEW if preview else LOCKED_CUT)
    output_path(root, out, official=None if preview else LOCKED_CUT, suffix='.mp4')
    plan, chosen, missing = choose_takes(root, overrides, partial, preview)
    fps = plan['fps']
    included = [entry['clip'] for entry, _ in chosen]
    settings = edit_settings(root)
    timeline_start = chosen[0][0]['master_start']
    total = sum(entry['editorial_frames'] for entry, _ in chosen)
    sequence = slots_import.read_slots(root)
    if sequence is None:
        width, height = DEFAULT_PICTURE
    elif 'width' in sequence and 'height' in sequence:
        width, height = sequence['width'], sequence['height']
    else:
        # Older import productions had no picture format until the owner sets one.
        width, height = video_size(chosen[0][1])
    width += width % 2
    height += height % 2

    command = [audio_tool('path'), '-nostdin', '-v', 'error', '-y']
    graph, joins = [], []
    take_gain = float(settings.get('take_gain_db', 0))
    for index, (entry, path) in enumerate(chosen):
        decoded = clips.frame_count(path)
        imported = plan['timing_source'] == 'slots' and (entry.get('covers') or entry.get('route') == 'imported')
        require(decoded > 0 if imported else decoded >= entry['editorial_frames'],
                f"{entry['clip']}: take has {decoded} frames, the edit needs {entry['editorial_frames']}")
        command.extend(('-i', str(path)))
        frames = entry['editorial_frames']
        seconds = frames / fps
        timing = (f'setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop_duration=1,trim=end_frame={frames}'
                  if imported else f'trim=end_frame={frames},setpts=PTS-STARTPTS,fps={fps}')
        graph.append(f'[{index}:v]{timing},'
                     f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
                     f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1[v{index}]')
        if has_audio(path):
            graph.append(f'[{index}:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,'
                         f'atrim=end={seconds},apad=whole_dur={seconds},asetpts=PTS-STARTPTS,'
                         f'volume={take_gain}dB[a{index}]')
        else:
            graph.append(f'anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=end={seconds}[a{index}]')
        joins.append(f'[v{index}][a{index}]')
    graph.append(''.join(joins) + f'concat=n={len(chosen)}:v=1:a=1[vcat][acat]')

    audio = '[acat]'
    target = output_path(root, out, official=None if preview else LOCKED_CUT, suffix='.mp4')
    target.parent.mkdir(parents=True, exist_ok=True)
    command.extend(('-filter_complex', ';'.join(graph), '-map', '[vcat]', '-map', audio,
                    '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', str(fps),
                    '-c:a', 'aac', '-b:a', '192k', '-ar', str(SAMPLE_RATE), str(target)))
    result = subprocess.run(command, capture_output=True, text=True)
    require(result.returncode == 0, 'ffmpeg failed: ' + ' '.join(result.stderr.split())[-600:])
    decoded = clips.frame_count(target)
    return {'out': target.relative_to(root).as_posix(), 'clips': included, 'missing': missing,
            'frames': decoded, 'expected_frames': total, 'seconds': round(total / fps, 3),
            'master_start': timeline_start, 'preview': preview,
            'takes': {entry['clip']: (path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path))
                      for entry, path in chosen}}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    build = sub.add_parser('assemble')
    build.add_argument('production', type=Path)
    build.add_argument('--take', action='append', default=[], metavar='CLIP=VIDEO')
    build.add_argument('--partial', action='store_true')
    build.add_argument('--preview', action='store_true')
    build.add_argument('--out')
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        overrides = {}
        for item in args.take:
            clip, _, video = item.partition('=')
            require(re.fullmatch(CLIP, clip) and video, f'--take must be CLIP=VIDEO, got {item}')
            overrides[clip] = video
        result = assemble(root, overrides, args.partial, args.out, args.preview)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result['frames'] == result['expected_frames'] else 3
    except Refusal as error:
        print(json.dumps({'error': str(error), 'exit_code': 2}))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps({'error': str(error), 'exit_code': 1}))
        return 1


if __name__ == '__main__':
    sys.exit(main())

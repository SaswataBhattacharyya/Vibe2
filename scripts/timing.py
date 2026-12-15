"""Draft, check or mix Step 07 timing and check the Step 08 Blender cut list."""
import argparse
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __name__ == '__main__':
    sys.dont_write_bytecode = True

from _config import load_config
from _production import approvals, approved_file, atomic, existing, json_bytes, records, safe
from _profiles import resolve_layers
from _schema import Refusal, legacy_example_board, parse_json, require, validate, validate_shape

DIRECTION = '01_direction/direction.json'
SCREENPLAY = '02_screenplay/screenplay.md'
BOARD = '03_shotboard/shotboard.json'
TIMING = '07_clips/timing.json'
CUT_LIST = '08_blender/cut_list.json'
RADIO_PLAY = '07_clips/scratch/radio_play.wav'
EXAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'lion-and-mouse'
SAMPLE_RATE = 48000
STEM_DIRS = ('dialogue', 'sfx', 'ambience', 'music')

LINE_HEADER = re.compile(
    r'^\s*>\s*(?:\*\*)?(.+?)\s+\((S[0-9])\)(?:\*\*)?\s*·\s*`(L[0-9]{3})`\s*(.*)$')


def read_json(path):
    return parse_json(path.read_text(encoding='utf-8'))


def approved_source(root, active, step, name, *, example=False):
    path = approved_file(root, active, step, name)
    if path is None and example:
        return existing(root, name), f'{Path(name).parent}/rev/001'
    require(path is not None, f'no approved {name}')
    return path, path.parent.relative_to(root).as_posix()


def approved_profile(root, active, *, example=False):
    path, _ = approved_source(root, active, '01', DIRECTION, example=example)
    profile, _ = resolve_layers(read_json(path))
    return profile


def ordered_shots(board):
    shots = {shot['id']: shot for shot in board['shots']}
    return [shots[shot_id] for shot_id in board['order']]


def dialogue_shots(board):
    by_line = {}
    for shot in ordered_shots(board):
        for line_id in shot.get('dialogue', []):
            by_line.setdefault(line_id, shot['id'])
    return by_line


def read_dialogue(path):
    result = {}
    rows = path.read_text(encoding='utf-8').splitlines()
    for index, row in enumerate(rows):
        match = LINE_HEADER.match(row)
        if not match:
            continue
        speaker, tag, line_id, note = match.groups()
        require(line_id not in result, f'{line_id}: duplicate screenplay line')
        name = speaker if speaker.startswith('CHR_') else 'CHR_' + re.sub(
            r'[^a-z0-9]+', '_', speaker.lower()).strip('_')
        text = []
        for next_index in range(index + 1, len(rows)):
            quote = rows[next_index].lstrip()
            if not quote.startswith('>') or LINE_HEADER.match(quote):
                break
            text.append(quote[1:].strip())
        result[line_id] = {'speaker': name, 'speaker_tag': tag, 'text': '\n'.join(text).strip(),
                           'delivery': note.strip().strip('*').strip().removeprefix('(').removesuffix(')')}
    return result


def audio_tool(name):
    path = load_config('ffmpeg').get(name)
    require(isinstance(path, str) and path.strip(), f'tools.ffmpeg.{name} is missing in config/local.json')
    return path


def run_audio(command, filename):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        detail = ' '.join(result.stderr.split())
        raise Refusal(f'{filename}: {Path(command[0]).name} failed ({result.returncode}): {detail}')
    return result.stdout


def measured_frames(probe, path, fps):
    output = run_audio([probe, '-v', 'error', '-f', 'wav', '-select_streams', 'a:0',
                        '-show_entries', 'stream=duration_ts,time_base,duration', '-of', 'json',
                        str(path)], path.name)
    try:
        stream, = parse_json(output)['streams']
        if 'duration_ts' in stream:
            seconds = stream['duration_ts'] * Fraction(stream['time_base'])
        else:
            seconds = Fraction(stream['duration'])
        frames = math.ceil(seconds * fps)
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        raise Refusal(f'{path.name}: could not measure WAV duration') from error
    require(frames > 0, f'{path.name}: WAV has no audio frames')
    return frames


def chosen_stems(root, lines, cues, issues):
    stems = {}
    for kind in STEM_DIRS:
        folder = safe(root, f'07_clips/scratch/{kind}')
        valid_ids = lines if kind == 'dialogue' else cues
        for path in sorted(folder.glob('*.wav')):
            stem_id = path.stem
            relative = path.relative_to(root).as_posix()
            if stem_id not in valid_ids:
                issues.append(f'{relative}: stem ID is absent from the shot board')
                continue
            require(stem_id not in stems, f'{stem_id}: multiple chosen stems')
            stems[stem_id] = (kind, relative)
    return stems


def local_master(shots, shot_id, frame):
    require(isinstance(shot_id, str) and shot_id in shots, f'unknown shot: {shot_id}')
    require(type(frame) is int and frame >= 0, f'{shot_id}: local frame must be a nonnegative integer')
    require(frame < shots[shot_id]['frames'], f'{shot_id}: local frame {frame} is outside the timed shot')
    return shots[shot_id]['master_start'] + frame


def soft_endpoint(shots, point, label):
    require(isinstance(point, list) and len(point) == 2, f'soft cue needs {label} [shot, frame]')
    return local_master(shots, *point)


def timed_shots(board, placement, issues):
    shots = {}
    start = 0
    for shot in ordered_shots(board):
        shot_id = shot['id']
        override = placement.get(shot_id, {})
        board_frames = shot['intended_frames']
        frames = override.get('frames', board_frames)
        require(type(frames) is int and frames > 0, f'{shot_id}: frames must be a positive integer')
        timed = {'id': shot_id, 'master_start': start, 'master_end': start + frames - 1,
                 'frames': frames, 'board_frames': board_frames}
        if frames != board_frames:
            reason = override.get('reason') or 'no reason given'
            require(isinstance(reason, str), f'{shot_id}: reason must be text')
            timed['reason'] = reason
            issues.append(f'{shot_id}: moved cut ({board_frames} to {frames} frames): {reason}')
        shots[shot_id] = timed
        start += frames
    require(shots, 'shot board has no shots')
    return shots, start


def draft_line(line_id, metadata, relative, duration, home, board_shots, shots, placement, next_shot, issues):
    shot_id = placement.get('shot', home)
    require(isinstance(shot_id, str) and shot_id in shots, f'unknown line shot: {shot_id}')
    blocking = (row['frame'] for row in board_shots[shot_id].get('blocking', [])
                if re.search(rf'\b{line_id}\b', row['action']))
    start = local_master(shots, shot_id, placement.get('local_frame', min(blocking, default=0)))
    end = start + duration - 1
    row = {'id': line_id, **metadata, 'shot': shot_id, 'master_start': start, 'master_end': end}
    if relative is None:
        row.update(source='h3', estimated=True)
    else:
        row.update(file=relative, source='stem')
    continuation = placement.get('continues_into')
    if continuation is not None:
        require(isinstance(continuation, str) and re.fullmatch(r'S[0-9]{2}', continuation),
                'continues_into must be a shot ID')
        row['continues_into'] = continuation
        if next_shot.get(shot_id) != continuation:
            issues.append(f'{line_id}: continues_into must be the next shot after {shot_id}')
        elif not shots[continuation]['master_start'] <= end <= shots[continuation]['master_end']:
            issues.append(f'{line_id}: line does not end within {continuation}')
    elif end > shots[shot_id]['master_end']:
        issues.append(f'{line_id}: line overruns {shot_id} by {end - shots[shot_id]["master_end"]} frames')
    return row


def draft_cue(cue_id, cue, kind, relative, duration, shots, placement, issues):
    row = {'id': cue_id, 'kind': kind, 'description': cue.get('description', ''), 'sync': cue['kind']}
    if relative is None:
        row['source'] = 'edit' if kind == 'music' else 'h3'
    else:
        row.update(file=relative, source='stem')
    if cue['kind'] == 'hard':
        shot = placement.get('shot', cue['shot'])
        frame = placement.get('local_frame', cue['frame'])
        start = local_master(shots, shot, frame)
        if (shot, frame) != (cue['shot'], cue['frame']):
            issues.append(f'{cue_id}: hard cue is off its legend frame ({cue["shot"]} frame {cue["frame"]})')
        if start + duration - 1 > shots[shot]['master_end']:
            issues.append(f'{cue_id}: hard cue runs past the end of {shot}')
        row.update(shot=shot, master_frame=start, duration_frames=duration)
    else:
        position = {**cue, **placement}
        start = soft_endpoint(shots, position.get('start'), 'start')
        end = soft_endpoint(shots, position.get('end'), 'end')
        require(end >= start, 'soft cue end precedes its start')
        duck = position.get('duck_under_dialogue', kind == 'music')
        require(type(duck) is bool, 'duck_under_dialogue must be a boolean')
        row.update(master_start=start, master_end=min(end, start + duration - 1),
                   duck_under_dialogue=duck)
    return row


def estimated_line_frames(text, fps):
    """Room for a line H3 will speak: about 2.6 words a second plus a breath."""
    words = len(re.findall(r"[\w']+", text))
    return math.ceil((0.4 + words / 2.6) * fps)


def draft(root, active):
    board_path, revision = approved_source(root, active, '03', BOARD)
    screenplay_path, _ = approved_source(root, active, '02', SCREENPLAY)
    board = read_json(board_path)
    dialogue = read_dialogue(screenplay_path)
    placement_path = safe(root, '07_clips/placement.json')
    placement = read_json(placement_path) if placement_path.is_file() else {}
    require(isinstance(placement, dict) and all(isinstance(row, dict) for row in placement.values()),
            'placement.json must map line, cue and shot IDs to objects')
    issues = []
    shots, total = timed_shots(board, placement, issues)
    starts = dialogue_shots(board)
    legend = board.get('sound_cues', {})
    board_cues = {cue for shot in board['shots'] for cue in shot.get('cues', [])} | legend.keys()
    stems = chosen_stems(root, starts, board_cues, issues)
    probe = audio_tool('ffprobe') if stems else None
    board_shots = {shot['id']: shot for shot in board['shots']}
    next_shot = dict(zip(shots, list(shots)[1:]))
    result = {'fps': board['fps'], 'shotboard_revision': revision, 'total_frames': total,
              'shots': list(shots.values()), 'lines': [], 'cues': []}
    if board.get('example'):
        result['example'] = True

    for line_id, home in starts.items():
        if line_id not in dialogue:
            issues.append(f'{line_id}: board line is missing from the approved screenplay')
            continue
        if line_id in stems:
            _, relative = stems[line_id]
            duration = measured_frames(probe, existing(root, relative), board['fps'])
        else:
            # No recorded take: H3 speaks the line. Reserve an estimated slot for it.
            relative, duration = None, estimated_line_frames(dialogue[line_id]['text'], board['fps'])
        try:
            row = draft_line(line_id, dialogue[line_id], relative, duration, home, board_shots,
                             shots, placement.get(line_id, {}), next_shot, issues)
            result['lines'].append(row)
        except Refusal as error:
            issues.append(f'{line_id}: {error}')

    for cue_id in sorted(board_cues):
        cue = legend.get(cue_id)
        if cue is None:
            issues.append(f'{cue_id}: approved shot board has no cue legend entry')
            continue
        if cue_id in stems:
            kind, relative = stems[cue_id]
            duration = measured_frames(probe, existing(root, relative), board['fps'])
        elif cue['kind'] == 'soft' and cue_id not in placement:
            continue  # ambience comes from H3's prompt, music from the edit; nothing to time
        else:
            # No stem: H3 makes effects and ambience; music is laid in at the edit.
            music = 'music' in cue.get('description', '').lower()
            kind = 'sfx' if cue['kind'] == 'hard' else 'music' if music else 'ambience'
            relative, duration = None, (1 if cue['kind'] == 'hard' else 10 ** 6)
        try:
            row = draft_cue(cue_id, cue, kind, relative, duration, shots,
                            placement.get(cue_id, {}), issues)
            result['cues'].append(row)
        except Refusal as error:
            issues.append(f'{cue_id}: {error}')

    # A draft with an overrun still needs to be reviewable. The approval check
    # applies the full timing constraints before this file can be frozen.
    validate_shape(result, 'timing')
    atomic(safe(root, TIMING), json_bytes(result))
    return issues


def unique_rows(rows):
    by_id = {row['id']: row for row in rows}
    require(len(by_id) == len(rows), 'timing: duplicate line or cue IDs')
    return by_id


def check_timing(root, active, timing, *, example=False):
    validate(timing, 'timing')
    board_path, revision = approved_source(root, active, '03', BOARD, example=example)
    require(timing['shotboard_revision'] == revision, f'timing: expected shotboard_revision {revision}')
    board = read_json(board_path)
    shots = {shot['id']: shot for shot in timing['shots']}
    require(list(shots) == board['order'] and shots, 'timing: shots must match the approved board in order')
    profile = approved_profile(root, active, example=example)
    maximum = profile['shot_length_frames']['absolute_max']
    for shot in ordered_shots(board):
        shot_id = shot['id']
        timed = shots[shot_id]
        require(timed['frames'] <= maximum, f'{shot_id}: length exceeds profile absolute_max ({maximum})')
        require(timed.get('board_frames', shot['intended_frames']) == shot['intended_frames'],
                f'{shot_id}: board_frames differs from the approved board')

    lines = unique_rows(timing['lines'])
    board_lines = dialogue_shots(board)
    for line_id in board_lines:
        require(line_id in lines, f'{line_id}: board line is missing from timing')
    legacy = legacy_example_board(board)
    if not legacy:
        for line_id in lines:
            require(line_id in board_lines, f'{line_id}: timing line is absent from the board')

    legend = board.get('sound_cues', {})
    cues = unique_rows(timing['cues'])
    for cue_id, entry in legend.items():
        if entry['kind'] == 'hard':
            require(cue_id in cues, f'{cue_id}: hard cue is missing from timing')
    for cue_id, cue in cues.items():
        if 'file' in cue:
            safe(root, cue['file'])
        if not legacy:
            require(cue_id in legend and legend[cue_id]['kind'] == cue['sync'],
                    f'{cue_id}: timing cue does not match the board legend')
        if cue['sync'] == 'soft':
            require('master_start' in cue and cue['master_end'] < timing['total_frames'],
                    f'{cue_id}: soft cue needs a range inside the timing')
            continue
        shot = shots.get(cue['shot'])
        frame = cue['master_frame']
        duration = cue.get('duration_frames', 1)
        require(shot and shot['master_start'] <= frame <= frame + duration - 1 <= shot['master_end'],
                f'{cue_id}: hard cue is outside its shot')
        if not legacy:
            target = legend[cue_id]
            require(cue['shot'] == target['shot'] and abs(frame - shot['master_start'] - target['frame']) <= 1,
                    f'{cue_id}: hard cue must be within one frame of '
                    f'{target["shot"]} frame {target["frame"]}')
    for line in lines.values():
        if 'file' in line:
            safe(root, line['file'])
    return profile


def cut_range(shot):
    return shot['master_start'], shot['master_end']


def check_cut_list(root, active, cuts):
    validate(cuts, 'cut_list')
    path, revision = approved_source(root, active, '07', TIMING)
    require(cuts['timing_revision'] == revision, f'cut list: expected timing_revision {revision}')
    timing = read_json(path)
    validate(timing, 'timing')
    require([shot['id'] for shot in cuts['shots']] == [shot['id'] for shot in timing['shots']],
            'cut list: shots must match the approved timing in order')
    maximum = approved_profile(root, active)['shot_length_frames']['absolute_max']
    moves = {move['shot']: move for move in cuts['moved_cuts']}
    require(len(moves) == len(cuts['moved_cuts']), 'cut list: duplicate moved_cuts entries')
    previous_end = -1
    for original, shot in zip(timing['shots'], cuts['shots']):
        shot_id = shot['id']
        start, end = cut_range(shot)
        require(start == previous_end + 1 and end >= start, f'{shot_id}: cut list range is not contiguous')
        require(end - start + 1 <= maximum, f'{shot_id}: cut list length exceeds profile absolute_max ({maximum})')
        previous_end = end
        old = cut_range(original)
        if (start, end) != old:
            move = moves.pop(shot_id, None)
            require(move is not None, f'{shot_id}: changed range is missing from moved_cuts')
            require((move['from_start'], move['from_end']) == old and
                    (move['to_start'], move['to_end']) == (start, end),
                    f'{shot_id}: moved_cuts does not record the exact old and new ranges')
    require(not moves, 'cut list: moved_cuts lists unchanged or unknown shots: ' + ', '.join(sorted(moves)))


def dialogue_windows(lines):
    combined = []
    for start, end in sorted(cut_range(line) for line in lines):
        if combined and start <= combined[-1][1] + 1:
            combined[-1] = (combined[-1][0], max(end, combined[-1][1]))
        else:
            combined.append((start, end))
    return combined


def mix(root, active, timing):
    profile = check_timing(root, active, timing)
    frame_samples = SAMPLE_RATE // timing['fps']
    total_samples = timing['total_frames'] * frame_samples
    lines = timing['lines']
    windows = dialogue_windows(lines)
    duck_db = sum(profile['sound']['music_ducking_db_under_dialogue']) / 2
    gain = 10 ** (duck_db / 20)

    command = [audio_tool('path'), '-nostdin', '-v', 'error', '-y', '-filter_complex_threads', '1']
    graph = [f'anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=end_sample={total_samples}[base]']
    tracks = [track for track in (*lines, *timing['cues']) if 'file' in track]
    for index, track in enumerate(tracks):
        path = existing(root, track['file'])
        command.extend(('-f', 'wav', '-i', str(path)))
        start = track.get('master_frame', track.get('master_start'))
        end = track.get('master_end', timing['total_frames'] - 1)
        length = (end - start + 1) * frame_samples
        filters = [f'aresample={SAMPLE_RATE}', 'aformat=sample_fmts=flt:channel_layouts=stereo',
                   f'atrim=end_sample={length}', 'asetpts=N/SR/TB']
        if track.get('duck_under_dialogue', track.get('kind') == 'music') and windows:
            intervals = [f'between(n,{max(start, left) - start},{min(end, right) - start})'
                         for left, right in windows if left <= end and right >= start]
            if intervals:
                filters.extend((f'asetnsamples=n={frame_samples}:p=0',
                                f"volume='if({'+'.join(intervals)},{gain:.12g},1)':eval=frame"))
        if track.get('sync') == 'soft':
            fade = min(12 * frame_samples, length)
            filters.append(f'afade=t=out:ss={length - fade}:ns={fade}')
        filters.append(f'adelay={start * frame_samples}S:all=1')
        graph.append(f'[{index}:a:0]' + ','.join(filters) + f'[stem{index}]')
    labels = '[base]' + ''.join(f'[stem{i}]' for i in range(len(tracks)))
    graph.append(labels + f'amix=inputs={len(tracks) + 1}:duration=first:normalize=0[out]')

    target = safe(root, RADIO_PLAY)
    with tempfile.TemporaryDirectory(prefix='.vibe2-mix-', dir=target.parent) as temp:
        temp = Path(temp)
        filters = temp / 'mix.txt'
        filters.write_text(';\n'.join(graph), encoding='utf-8')
        wav = temp / target.name
        run_audio(command + ['-filter_complex_script', str(filters), '-map', '[out]', '-map_metadata', '-1',
                             '-fflags', '+bitexact', '-flags:a', '+bitexact', '-c:a', 'pcm_s16le', str(wav)],
                  target.name)
        os.replace(wav, target)


def report(path, issues, json_mode):
    if json_mode:
        print(json.dumps({'path': path, 'issues': issues}))
    elif issues:
        for issue in issues:
            print(issue, file=sys.stderr)
    else:
        print(path)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    for name in ('draft', 'check', 'mix'):
        sub = commands.add_parser(name)
        sub.add_argument('production', type=Path)
        if name != 'mix':
            sub.add_argument('--json', action='store_true')
        if name == 'check':
            sub.add_argument('--against', choices=['08'])
    args = cli.parse_args(argv)
    root = args.production.resolve()
    path = RADIO_PLAY if args.command == 'mix' else CUT_LIST if getattr(args, 'against', None) else TIMING
    try:
        require(root.is_dir(), 'production directory does not exist')
        active = approvals(records(root, 'approvals'))
        issues = []
        if args.command == 'draft':
            issues = draft(root, active)
        elif args.command == 'mix':
            mix(root, active, read_json(existing(root, TIMING)))
        elif args.against:
            check_cut_list(root, active, read_json(existing(root, CUT_LIST)))
        else:
            example = not active and root == EXAMPLE
            check_timing(root, active, read_json(existing(root, TIMING)), example=example)
        report(path, issues, getattr(args, 'json', False))
        return 3 if issues else 0
    except (OSError, UnicodeError, ValueError) as error:
        report(path, [' '.join(str(error).splitlines())], getattr(args, 'json', False))
        return 3 if args.command == 'check' else 1


if __name__ == '__main__':
    sys.exit(main())

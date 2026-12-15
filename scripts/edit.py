"""Stitch the approved H3 takes into the locked cut (step 11).

    edit.py assemble <production> [--take C01=<video>] [--partial] [--out 11_edit/locked_cut.mp4]

Each clip's take is trimmed to the clip's editorial length (the H3 padding is at the tail) and the
takes are joined in clip order with their own H3 sound. Without --take, a clip uses the take named
in 11_edit/edit.json, else its latest take in 10_takes/<CLIP>/approved/. --partial assembles only
the clips that have a take (for a test of a few clips). Music and other audio post happen on the
locked cut at step 12 (audio_post.py). Nothing here generates media.

11_edit/edit.json (optional): {"takes": {"C01": "10_takes/C01/approved/T002/take.mp4"},
                               "take_gain_db": 0, "notes": ["..."]}
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from _production import CLIP, existing, safe
from _schema import Refusal, parse_json, require
import clips
from timing import SAMPLE_RATE, audio_tool

VIDEO = ('.mp4', '.mov', '.webm')
EDIT = '11_edit/edit.json'
LOCKED_CUT = '11_edit/locked_cut.mp4'


def latest_approved(root, clip):
    base = safe(root, f'10_takes/{clip}/approved')
    if not base.is_dir():
        return None
    for folder in sorted(base.iterdir(), reverse=True):
        videos = sorted(path for path in folder.iterdir() if path.suffix.lower() in VIDEO) if folder.is_dir() else []
        if videos:
            return videos[0]
    return None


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


def choose_takes(root, overrides, partial=False):
    """The take per clip, in clip order, and the clips with no take."""
    plan = clips.plan(root)
    named = edit_settings(root).get('takes', {})
    chosen, missing = [], []
    for entry in plan['clips']:
        clip = entry['clip']
        path = overrides.get(clip)
        if path:
            path = Path(path).expanduser().resolve()
        elif clip in named:
            path = existing(root, named[clip])
        else:
            path = latest_approved(root, clip)
        if path is None or not path.is_file():
            missing.append(clip)
            continue
        chosen.append((entry, path))
    require(chosen, 'no takes to assemble')
    require(partial or not missing, f'no take for {", ".join(missing)}; pass --partial to assemble the rest')
    # Clips must form one run on the master timeline, so later audio post maps without gaps.
    included = [entry['clip'] for entry, _ in chosen]
    order = [entry['clip'] for entry in plan['clips']]
    first = order.index(included[0])
    require(included == order[first:first + len(included)], 'assembled clips must be consecutive')
    return plan, chosen, missing


def assemble(root, overrides, partial=False, out=LOCKED_CUT):
    plan, chosen, missing = choose_takes(root, overrides, partial)
    fps = plan['fps']
    included = [entry['clip'] for entry, _ in chosen]
    settings = edit_settings(root)
    timeline_start = chosen[0][0]['master_start']
    total = sum(entry['editorial_frames'] for entry, _ in chosen)
    width, height = video_size(chosen[0][1])

    command = [audio_tool('path'), '-nostdin', '-v', 'error', '-y']
    graph, joins = [], []
    take_gain = float(settings.get('take_gain_db', 0))
    for index, (entry, path) in enumerate(chosen):
        decoded = clips.frame_count(path)
        require(decoded >= entry['editorial_frames'],
                f"{entry['clip']}: take has {decoded} frames, the edit needs {entry['editorial_frames']}")
        command.extend(('-i', str(path)))
        frames = entry['editorial_frames']
        seconds = frames / fps
        graph.append(f'[{index}:v]trim=end_frame={frames},setpts=PTS-STARTPTS,fps={fps},'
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
    target = safe(root, out)
    require(target.suffix.lower() == '.mp4' and target.parts[-2:-1] != ('rev',), 'output must be an .mp4')
    target.parent.mkdir(parents=True, exist_ok=True)
    command.extend(('-filter_complex', ';'.join(graph), '-map', '[vcat]', '-map', audio,
                    '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', str(fps),
                    '-c:a', 'aac', '-b:a', '192k', '-ar', str(SAMPLE_RATE), str(target)))
    result = subprocess.run(command, capture_output=True, text=True)
    require(result.returncode == 0, 'ffmpeg failed: ' + ' '.join(result.stderr.split())[-600:])
    decoded = clips.frame_count(target)
    return {'out': target.relative_to(root).as_posix(), 'clips': included, 'missing': missing,
            'frames': decoded, 'expected_frames': total, 'seconds': round(total / fps, 3),
            'master_start': timeline_start,
            'takes': {entry['clip']: (path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path))
                      for entry, path in chosen}}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    build = sub.add_parser('assemble')
    build.add_argument('production', type=Path)
    build.add_argument('--take', action='append', default=[], metavar='CLIP=VIDEO')
    build.add_argument('--partial', action='store_true')
    build.add_argument('--out', default=LOCKED_CUT)
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        overrides = {}
        for item in args.take:
            clip, _, video = item.partition('=')
            require(re.fullmatch(CLIP, clip) and video, f'--take must be CLIP=VIDEO, got {item}')
            overrides[clip] = video
        result = assemble(root, overrides, args.partial, args.out)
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

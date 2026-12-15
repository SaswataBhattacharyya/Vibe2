"""Assemble the film from H3 takes and lay the music under it (step 12).

    edit.py assemble <production> [--take C01=<video>] [--partial] [--out 11_edit/final.mp4]

Each clip's take is trimmed to the clip's editorial length (the H3 padding is at the tail), the
takes are joined in clip order with their own H3 sound, and the music in 11_edit/edit.json is laid
under them. Without --take, a clip uses its latest take in 10_takes/<CLIP>/approved/.
--partial assembles only the clips that have a take (for a test of a few clips).

11_edit/edit.json (optional):
    {"take_gain_db": 0,
     "music": [{"file": "07_audio/music.wav", "master_start": 96, "master_end": 377,
                "gain_db": -12, "fade_in_frames": 12, "fade_out_frames": 36}]}
master_start / master_end are master frames (the shot board's timeline). Nothing here generates media.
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


def assemble(root, overrides, partial=False, out='11_edit/final.mp4'):
    plan = clips.plan(root)
    fps = plan['fps']
    chosen = []
    missing = []
    for entry in plan['clips']:
        clip = entry['clip']
        path = overrides.get(clip)
        path = Path(path).expanduser().resolve() if path else latest_approved(root, clip)
        if path is None or not path.is_file():
            missing.append(clip)
            continue
        chosen.append((entry, path))
    require(chosen, 'no takes to assemble')
    require(partial or not missing, f'no take for {", ".join(missing)}; pass --partial to assemble the rest')
    # Clips must form one run on the master timeline, so music frames map without gaps.
    included = [entry['clip'] for entry, _ in chosen]
    order = [entry['clip'] for entry in plan['clips']]
    first = order.index(included[0])
    require(included == order[first:first + len(included)], 'assembled clips must be consecutive')

    settings_path = safe(root, '11_edit/edit.json')
    settings = parse_json(settings_path.read_text(encoding='utf-8')) if settings_path.is_file() else {}
    require(isinstance(settings, dict), 'edit.json must be an object')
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

    mixes = ['[acat]']
    music = settings.get('music', [])
    require(isinstance(music, list), 'edit.json music must be a list')
    inputs = len(chosen)
    for number, cue in enumerate(music):
        require(isinstance(cue, dict) and 'file' in cue and 'master_start' in cue, 'music entry needs file and master_start')
        start = cue['master_start'] - timeline_start
        end = cue.get('master_end', timeline_start + total - 1) - timeline_start
        if end < 0 or start >= total:
            continue  # outside the clips being assembled
        offset = max(0, -start)
        start, end = max(0, start), min(end, total - 1)
        length = (end - start + 1) / fps
        fade_in = cue.get('fade_in_frames', 0) / fps
        fade_out = cue.get('fade_out_frames', 0) / fps
        command.extend(('-i', str(existing(root, cue['file']))))
        chain = [f'aresample={SAMPLE_RATE}', 'aformat=sample_fmts=fltp:channel_layouts=stereo',
                 f'atrim=start={offset / fps}:duration={length}', 'asetpts=PTS-STARTPTS',
                 f'volume={float(cue.get("gain_db", -12))}dB']
        if fade_in:
            chain.append(f'afade=t=in:d={fade_in}')
        if fade_out:
            chain.append(f'afade=t=out:st={max(0, length - fade_out)}:d={fade_out}')
        delay = round(start / fps * 1000)
        chain.append(f'adelay={delay}|{delay}')
        graph.append(f'[{inputs + number}:a]' + ','.join(chain) + f'[m{number}]')
        mixes.append(f'[m{number}]')
    if len(mixes) > 1:
        graph.append(''.join(mixes) + f'amix=inputs={len(mixes)}:duration=first:normalize=0[aout]')
        audio = '[aout]'
    else:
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
            'music_cues': len(mixes) - 1}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    build = sub.add_parser('assemble')
    build.add_argument('production', type=Path)
    build.add_argument('--take', action='append', default=[], metavar='CLIP=VIDEO')
    build.add_argument('--partial', action='store_true')
    build.add_argument('--out', default='11_edit/final.mp4')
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

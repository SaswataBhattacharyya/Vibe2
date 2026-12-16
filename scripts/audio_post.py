"""Audio post on the locked cut (step 12): keep, mute or level H3's sound, lay music, effects,
ambience and dubbed lines, then render the final film.

    audio_post.py mix <production>              on the approved locked cut and cue sheet (step 11)
    audio_post.py mix <production> --preview    on the working cut (preview.mp4 or locked_cut.mp4)

Reads 12_audio/audio_post.json:
    {"locked_cut": "11_edit/locked_cut.mp4",
     "h3_audio": [{"master_start": 240, "master_end": 300, "action": "mute|gain|keep", "gain_db": -6,
                   "reason": "replace the paw thump"}],
     "tracks": [{"kind": "music", "file": "12_audio/music/M01.wav", "master_start": 0, "master_end": 252,
                 "gain_db": -12, "fade_in_frames": 12, "fade_out_frames": 36, "duck_under_dialogue": true}],
     "duck_db": -10}
Frames are master frames (the shot board's timeline); the cue sheet (11_edit/cue_sheet.json) gives
where the locked cut starts and where the lines are, for ducking. Writes 12_audio/mix.wav and the
final film with the locked cut's picture unchanged. The final film is made only from the approved
step 11 files, read from their frozen revision and checked against the approval record; a preview
writes 12_audio/preview_mix.wav and preview_final.mp4 instead. Nothing here generates media.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from _production import approvals, atomic, existing, json_bytes, output_path, records, safe, working
from _schema import Refusal, parse_json, require, validate
import clips
from cue_sheet import CUE_SHEET, PREVIEW_SHEET
from edit import LOCKED_CUT, PREVIEW, check_cut_takes, frozen
from timing import SAMPLE_RATE, audio_tool

SETTINGS = '12_audio/audio_post.json'
MIX = '12_audio/mix.wav'
FINAL = '12_audio/final.mp4'
PREVIEW_MIX = '12_audio/preview_mix.wav'
PREVIEW_FINAL = '12_audio/preview_final.mp4'


def approved_input(root, active, name):
    """The step 11 approved file, from its frozen revision, with its hash checked."""
    for (step, _), row in active.items():
        if step == '11':
            for entry in row['outputs']:
                if working(entry['path']) == name:
                    return frozen(root, entry)
    raise Refusal(f'no approved {name}: approve step 11 first, or pass --preview')


def window(start, end, fps):
    return f"between(t,{start / fps:.4f},{(end + 1) / fps:.4f})"


def check_timeline(root, settings):
    import _sound
    from _undo import checked
    require(settings.get('timeline_sha256') == _sound.hash_now(root),
            'timeline audio changed: mix it again')
    for placement in _sound.read(root)['tracks']:
        checked(root, {'path': placement['file'], 'sha256': placement['sha256']})


def mix(root, out=None, preview=False):
    import _sound
    timeline_hash = _sound.hash_now(root)
    timeline = _sound.read(root)
    path = safe(root, SETTINGS)
    settings = (parse_json(path.read_text(encoding='utf-8')) if path.is_file()
                else {'locked_cut': LOCKED_CUT, 'h3_audio': [], 'tracks': []})
    validate(settings, 'audio_post')
    if preview:
        out, mix_name = out or PREVIEW_FINAL, PREVIEW_MIX
        cut = existing(root, settings['locked_cut'])
        sheet_path = safe(root, PREVIEW_SHEET if settings['locked_cut'] == PREVIEW else CUE_SHEET)
        sheet = parse_json(sheet_path.read_text(encoding='utf-8')) if sheet_path.is_file() else None
    else:
        out, mix_name = out or FINAL, MIX
        require(settings['locked_cut'] == LOCKED_CUT, f'the final film is made from {LOCKED_CUT}')
        active = approvals(records(root, 'approvals'))
        cut = approved_input(root, active, LOCKED_CUT)
        sheet = parse_json(approved_input(root, active, CUE_SHEET).read_text(encoding='utf-8'))
        check_cut_takes(root, sheet)
    output_path(root, mix_name, official=None if preview else MIX, suffix='.wav')
    output_path(root, out, official=None if preview else FINAL, suffix='.mp4')
    fps = sheet['fps'] if sheet else 24
    origin = sheet['clips'][0]['master_start'] if sheet else 0
    total = clips.frame_count(cut)
    lines = [(event['master_start'] - origin, event.get('master_end', event['master_start']) - origin)
             for event in (sheet or {}).get('events', []) if event['kind'] == 'line']

    import _slots_import
    from edit import has_audio
    imported = _slots_import.is_import_mode(root)
    muted = set(timeline['muted'])
    mute_windows = []
    if imported and sheet:
        import route
        current_routes = route.read(root)
        for entry in sheet['clips']:
            start, end = entry['master_start'] - origin, entry['master_end'] - origin
            if entry['clip'] in muted:
                mute_windows.append((start, end))
            elif (entry['clip'].startswith('E') or route.for_clip(current_routes, entry['clip']) == 'imported'):
                if has_audio(existing(root, entry['take'])):
                    lines.append((start, end))
    tracks = list(settings['tracks'])
    from _undo import checked
    for placement in timeline['tracks']:
        checked(root, {'path': placement['file'], 'sha256': placement['sha256']})
        start = round(placement['start'] * fps) + origin
        end = start + max(1, round((placement['trim_out'] - placement['trim_in']) * fps)) - 1
        tracks.append({'kind': placement['kind'], 'file': placement['file'], 'master_start': start,
                       'master_end': end, 'gain_db': placement['gain_db'], 'trim_in': placement['trim_in']})
        if placement['kind'] == 'dialogue':
            lines.append((start - origin, end - origin))

    command = [audio_tool('path'), '-nostdin', '-v', 'error', '-y', '-i', str(cut)]
    base = [f'aresample={SAMPLE_RATE}', 'aformat=sample_fmts=fltp:channel_layouts=stereo']
    for rule in settings['h3_audio']:
        start, end = rule['master_start'] - origin, rule['master_end'] - origin
        require(end >= start, 'h3_audio range ends before it starts')
        if rule['action'] == 'mute':
            base.append(f"volume=enable='{window(start, end, fps)}':volume=0")
        elif rule['action'] == 'gain':
            require('gain_db' in rule, 'h3_audio gain needs gain_db')
            base.append(f"volume=enable='{window(start, end, fps)}':volume={float(rule['gain_db'])}dB")
    for start, end in mute_windows:
        base.append(f"volume=enable='{window(start, end, fps)}':volume=0")
    seconds = total / fps
    base += [f'apad=whole_dur={seconds}', f'atrim=end={seconds}']
    graph = ['[0:a]' + ','.join(base) + '[h3]']
    mixes = ['[h3]']
    duck = float(settings.get('duck_db', -10))
    for track in tracks:
        start = track['master_start'] - origin
        end = track.get('master_end', origin + total - 1) - origin
        if end < 0 or start >= total:
            continue
        offset, start, end = max(0, -start), max(0, start), min(end, total - 1)
        length = (end - start + 1) / fps
        number = len(mixes)
        command.extend(('-i', str(existing(root, track['file']))))
        chain = [f'aresample={SAMPLE_RATE}', 'aformat=sample_fmts=fltp:channel_layouts=stereo',
                 f"atrim=start={offset / fps + track.get('trim_in', 0)}:duration={length}", 'asetpts=PTS-STARTPTS',
                 f"volume={float(track.get('gain_db', -12 if track['kind'] == 'music' else 0))}dB"]
        if track.get('fade_in_frames'):
            chain.append(f"afade=t=in:d={track['fade_in_frames'] / fps}")
        if track.get('fade_out_frames'):
            fade = track['fade_out_frames'] / fps
            chain.append(f'afade=t=out:st={max(0, length - fade)}:d={fade}')
        delay = round(start / fps * 1000)
        chain.append(f'adelay={delay}|{delay}')
        if track.get('duck_under_dialogue', track['kind'] == 'music'):
            chain += [f"volume=enable='{window(a, b, fps)}':volume={duck}dB" for a, b in lines]
        graph.append(f'[{number}:a]' + ','.join(chain) + f'[t{number}]')
        mixes.append(f'[t{number}]')
    graph.append(''.join(mixes) + f'amix=inputs={len(mixes)}:duration=first:normalize=0,atrim=end={seconds}[aout]')
    mix_path = output_path(root, mix_name, official=None if preview else MIX, suffix='.wav')
    final = output_path(root, out, official=None if preview else FINAL, suffix='.mp4')
    mix_path.parent.mkdir(parents=True, exist_ok=True)
    command.extend(('-filter_complex', ';'.join(graph), '-map', '[aout]', '-c:a', 'pcm_s16le',
                    '-ar', str(SAMPLE_RATE), str(mix_path)))
    result = subprocess.run(command, capture_output=True, text=True)
    require(result.returncode == 0, 'ffmpeg failed: ' + ' '.join(result.stderr.split())[-600:])
    result = subprocess.run([audio_tool('path'), '-nostdin', '-v', 'error', '-y', '-i', str(cut), '-i', str(mix_path),
                             '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                             '-shortest', str(final)], capture_output=True, text=True)
    require(result.returncode == 0, 'ffmpeg failed: ' + ' '.join(result.stderr.split())[-600:])
    frames = clips.frame_count(final)
    report = {'mix': mix_name, 'final': final.relative_to(root).as_posix(), 'frames': frames, 'preview': preview,
              'locked_cut_frames': total, 'tracks': len(mixes) - 1, 'h3_rules': len(settings['h3_audio']),
              'ducked_lines': len(lines)}
    if frames != total:
        report['problem'] = f'final has {frames} frames, the locked cut has {total}'
    elif not preview:
        if timeline_hash is not None:
            settings['timeline_sha256'] = timeline_hash
        else:
            settings.pop('timeline_sha256', None)
        check_timeline(root, settings)
        if timeline_hash is not None or not path.is_file():
            atomic(path, json_bytes(settings))
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = cli.add_subparsers(dest='command', required=True)
    command = sub.add_parser('mix')
    command.add_argument('production', type=Path)
    command.add_argument('--out')
    command.add_argument('--preview', action='store_true')
    args = cli.parse_args(argv)
    root = args.production.resolve()
    try:
        require(safe(root, 'state.json').is_file(), 'not a Vibe2 production')
        result = mix(root, args.out, args.preview)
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

"""Create a browser playback copy for media Chromium commonly cannot decode."""
from pathlib import Path
import subprocess
import tempfile

from _schema import parse_json, require
from timing import audio_tool


def browser_copy(path):
    result = subprocess.run(
        [audio_tool('ffprobe'), '-v', 'error', '-show_entries',
         'stream=codec_name,codec_type,pix_fmt:format=format_name', '-of', 'json', str(path)],
        capture_output=True, text=True, timeout=15)
    require(result.returncode == 0, 'cannot inspect clip for browser playback')
    info = parse_json(result.stdout)
    video = next((stream for stream in info['streams'] if stream['codec_type'] == 'video'), {})
    audio = {stream['codec_name'] for stream in info['streams'] if stream['codec_type'] == 'audio'}
    formats = info['format']['format_name']
    if ((video.get('codec_name') == 'h264' and video.get('pix_fmt') in ('yuv420p', 'yuvj420p')
         and 'mov' in formats and audio <= {'aac', 'mp3'})
            or (video.get('codec_name') in ('vp8', 'vp9', 'av1') and 'webm' in formats
                and audio <= {'opus', 'vorbis'})):
        return None
    target = path.with_name('browser.mp4')
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / target.name
        result = subprocess.run(
            [audio_tool('path'), '-nostdin', '-v', 'error', '-i', str(path), '-map', '0:v:0',
             '-map', '0:a:0?', '-vf', "scale=w='min(960,iw)':h='min(540,ih)':"
             'force_original_aspect_ratio=decrease:force_divisible_by=2',
             '-c:v', 'libx264', '-preset', 'fast', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', '-movflags', '+faststart', str(staged)], capture_output=True, text=True)
        require(result.returncode == 0, 'browser copy failed: ' + ' '.join(result.stderr.split())[-400:])
        staged.rename(target)
    return target

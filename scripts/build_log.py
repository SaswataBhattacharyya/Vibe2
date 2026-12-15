"""Render the read-only Vibe2 movie log as one offline HTML page."""
import argparse
from html import escape
import json
from pathlib import Path, PurePosixPath
import sys
from urllib.parse import quote

from _production import POSITIVE, STEPS, atomic, existing, latest, records, safe, working
from _schema import Refusal, parse_json

CSS = '''
body{margin:0 auto;padding:2rem;max-width:75rem;background:#171a20;color:#eeeff2;
font:1rem/1.5 system-ui,sans-serif}a{color:#98ccff}h1,h2,h3{line-height:1.2}
header,article,section{margin-bottom:1.5rem}article{background:#242933;padding:1rem 1.4rem}
nav,.shots{display:flex;flex-wrap:wrap;gap:.5rem 1rem}table{border-collapse:collapse;
width:100%;margin:.5rem 0}td,th{text-align:left;vertical-align:top;padding:.4rem;
border-bottom:1px solid #505666}dt{font-weight:bold}dd{margin:0 0 .4rem}
img,video{max-width:min(100%,36rem);display:block}pre{white-space:pre-wrap;
overflow-wrap:anywhere}summary{cursor:pointer}.example{color:#ffd779;font-weight:bold}
.slot{color:#c3c8cf}time{white-space:nowrap}
'''


def text(value):
    return escape(str(value)) if value is not None else '—'


def table(headers, rows, attrs=''):
    body = ''.join('<tr>' + ''.join(f'<td>{cell}</td>' for cell in row) + '</tr>' for row in rows)
    headings = ''.join(f'<th scope="col">{text(header)}</th>' for header in headers)
    return f'<table{attrs}><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table>'


def label(key):
    return key.replace('_', ' ').capitalize()


def fields(mapping):
    return '<dl>' + ''.join(f'<dt>{text(label(key))}</dt><dd>{value_html(value)}</dd>'
                            for key, value in mapping.items()) + '</dl>'


def value_html(value):
    if isinstance(value, dict):
        return fields(value)
    if isinstance(value, list):
        return ', '.join(value_html(item) for item in value) or '—'
    return text(value)


def slot(name):
    return f'<span class="slot">Empty slot · {text(name)}</span>'


def status(entry):
    value = entry['status']
    return f"approved rev {entry['revision']}" if value == 'approved' else value.replace('_', ' ')


def history(rows):
    return table(('Kind', 'Step', 'Item', 'Revision', 'Time', 'Host', 'Model', 'Owner note'),
                 ([text(row.get(key)) for key in ('kind', 'step', 'item', 'revision', 'time',
                                                 'host', 'model')]
                  + [text(row.get('question', row.get('owner_note')))]
                  for row in reversed(rows)))


class Log:
    def __init__(self, root, state, rows, jobs):
        self.root = root
        self.state = state
        self.rows = rows
        self.jobs = jobs
        self.files = {}
        self.takes = {}
        for key, row in latest(rows).items():
            if row['kind'] in POSITIVE or row['kind'] == 'reject':
                for entry in row['outputs']:
                    name = working(entry['path'], row['kind'])
                    if row['kind'] in POSITIVE:
                        self.files[name] = entry['path']
                    if key[0] == '10' and name.startswith('10_takes/'):
                        parts = PurePosixPath(name).parts
                        if len(parts) >= 5 and parts[2] in ('approved', 'discarded'):
                            self.takes.setdefault(parts[1], {}).setdefault(
                                (parts[2], parts[3]), {})[parts[-1]] = entry['path']

    def read(self, frozen):
        # A missing frozen file is reported stale in state.json; the log still renders without it.
        path = safe(self.root, frozen)
        return path.read_text(encoding='utf-8') if path.is_file() else ''

    def data(self, name):
        frozen = self.files.get(name)
        text = self.read(frozen) if frozen else ''
        return parse_json(text) if text else {}

    def media(self, name, *, image=False, video=False, frozen=False, title=None):
        title = title or name
        path = name if frozen else self.files.get(name)
        if not path or not safe(self.root, path).is_file():
            return slot(title)
        url = escape(quote(path, safe='/'))
        if image:
            return f'<img src="{url}" alt="{text(title)}">'
        if video:
            return f'<video src="{url}" controls preload="none"></video>'
        return f'<a href="{url}">{text(title)}</a>'

    def panels(self, shot):
        for ident in shot.get('panels', []):
            prompt = self.files.get(f'05_storyboard/{ident}.prompt.md')
            expandable = (f'<details><summary>Panel prompt</summary><pre>{text(self.read(prompt))}'
                          '</pre></details>') if prompt else ''
            yield (f'<div><h4>{text(ident)}</h4>'
                   f'{self.media(f"05_storyboard/{ident}.png", image=True)}{expandable}</div>')

    def sheets(self, shot):
        selected = {PurePosixPath(path).parent.name: path for path in self.files
                    if path.startswith('04_bible/') and path.endswith('/selected.json')}
        for ident in shot.get('sheets', []):
            data = self.data(selected[ident]) if ident in selected else {}
            yield f'<div><h4>{text(ident)}</h4>{self.media(data.get("file", ident), image=True)}</div>'

    def clip_info(self, clip, refs):
        if not refs:
            return ''
        durations = {key: refs[key] for key in ('editorial_frames', 'request_frames',
                     'reference_frames', 'decoded_frames', 'pad_tail_frames', 'cut_offsets')}
        references = []
        for entry in refs['references']:
            asset = entry.get('file') or entry.get('inspection_copy')
            preview = self.media(asset, image=asset.endswith('.png'),
                                 video=asset.endswith('.mp4')) if asset else '—'
            references.append([text(entry['label']), text(entry['role']), text(entry['retention']),
                               text(entry.get('source')), preview])
        return (f'<h3>Clip {text(clip)}</h3>' + fields(durations) +
                table(('Reference', 'Role', 'Retention', 'Source', 'Media'), references))

    def take_info(self, clip):
        rows = []
        for (classification, ident), files in sorted(self.takes.get(clip, {}).items()):
            video = next((path for key, path in sorted(files.items())
                          if Path(key).suffix.lower() in ('.mp4', '.webm', '.mov')), None)
            reason = text(self.read(files['reason.md'])) if 'reason.md' in files else '—'
            seed = text(self.read(files['seed.txt']).strip()) if 'seed.txt' in files else '—'
            rows.append([text(ident), text(classification), reason, seed,
                         self.media(video, video=True, frozen=True) if video else slot('take video')])
        return table(('Take', 'Decision', 'Reason', 'Seed', 'Video'), rows) if rows else ''

    def shot(self, shot, board, timing, clip, refs):
        ident = shot['id']
        scene = next((scene['intention'] for scene in board.get('scenes', [])
                      if scene['id'] == shot['scene']), {})
        timed = next((item for item in timing.get('shots', []) if item['id'] == ident), {})
        offset = timed.get('master_start')
        sound = []
        for entry in timing.get('lines', []) + timing.get('cues', []):
            lo = entry.get('master_frame', entry.get('master_start'))
            hi = entry.get('master_frame', entry.get('master_end'))
            assigned = entry.get('shot')
            belongs = ident in (assigned, entry.get('continues_into'))
            overlaps = offset is not None and lo <= timed['master_end'] and hi >= offset
            if assigned is not None and not belongs:
                continue
            if not (belongs if offset is None else overlaps):
                continue
            master = str(lo) if lo == hi else f'{lo}–{hi}'
            local = '—'
            if offset is not None:
                first = max(0, lo - offset)
                end = min(timed['frames'] - 1, hi - offset)
                local = str(first) if first == end else f'{first}–{end}'
                if lo < offset or hi > timed['master_end']:
                    local += ' (continues)'
            sound.append([text(entry['id']), text(entry.get('text', entry.get('description'))),
                          text(master), text(local)])
        parts = [f'<article id="{text(ident)}"><h2>{text(ident)} · {text(shot.get("title") or shot["scene"])}</h2>',
                 '<h3>Scene intention</h3>', fields(scene)]
        visible = ('purpose', 'reveal', 'why_it_ends', 'framing', 'camera', 'light', 'transition_in',
                   'speed_effect', 'continuity', 'review_question')
        parts.append(fields({key: shot[key] for key in visible if key in shot}))
        if 'blocking' in shot:
            parts.extend(('<h3>Blocking</h3>', table(('Shot frame', 'Actor', 'Action'),
                          ([text(row[key]) for key in ('frame', 'actor', 'action')]
                           for row in shot['blocking']), ' class="blocking"')))
        if sound:
            parts.extend(('<h3>Dialogue and cues</h3>',
                          table(('ID', 'Line or cue', 'Master frames', 'Shot-local frames'), sound)))
        if shot.get('panels'):
            parts.extend(('<h3>Storyboard panels</h3>', *self.panels(shot)))
        if shot.get('sheets'):
            parts.extend(('<h3>Linked sheets</h3>', *self.sheets(shot)))
        related = [row for (step, item), row in latest(self.rows).items()
                   if (step in ('03', '04', '05', '07', '08') or
                       (item and item.partition('/')[0] == clip)) and
                   row['kind'] in POSITIVE | {'reject'}]
        parts.extend((self.clip_info(clip, refs), self.take_info(clip), '<h3>Decisions</h3>',
                      history(related), '</article>'))
        return ''.join(parts)

    def render(self):
        state = self.state
        direction = self.data('01_direction/direction.json')
        board = self.data('03_shotboard/shotboard.json')
        timing = self.data('07_clips/timing.json')
        shots = {shot['id']: shot for shot in board.get('shots', [])}
        plan = {shot: clip['clip'] for clip in board.get('clip_plan', []) for shot in clip['shots']}
        clips = {clip: self.data(f'10_takes/{clip}/refs.json') for clip in sorted(set(plan.values()))}
        lengths = {shot['id']: shot['frames'] for shot in timing.get('shots', [])}
        data = {'state': state, 'approvals': self.rows, 'jobs': self.jobs, 'direction': direction,
                'shotboard': board, 'timing': timing, 'clips': clips, 'approved_files': self.files}
        embedded = json.dumps(data, ensure_ascii=False, sort_keys=True).replace('</', '<\\/')
        steps = state['steps']
        name = text(state['production'])
        profiles = ' · '.join(f"{text(direction[key]['id'])} {text(direction[key]['version'])}"
                              for key in ('type', 'style', 'look') if key in direction)
        parts = [f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}'
                 f' · Movie log</title><meta name="viewport" content="width=device-width">'
                 f'<style>{CSS}</style></head><body><header><h1>{name}</h1>']
        if state.get('example'):
            parts.append('<p class="example">Example data</p>')
        parts.extend((f'<p>{profiles}</p>' if profiles else '',
                      f'<p>Next step {text(state["next_step"])}</p>',
                      f'<p>Open question · {text(state["open_question"])}</p>' if state['open_question'] else ''))
        for job in state['pending_jobs']:
            parts.append(f'<p>Pending · {text(job["provider"])} {text(job["job_id"])} · '
                         f'{text(job["item"])} · {text(job["status"])}</p>')
        parts.append('</header><nav aria-label="Production steps">')
        for step in STEPS:
            parts.append(f'<a href="#step-{step}">{step} · {text(status(steps[step]))}</a>')
        parts.append('</nav><main><section><h2>Shots</h2>')
        parts.append(table(('Shot', 'Length', 'Clip', 'Status'),
                           ([f'<a href="#{ident}">{ident}</a>',
                             f'{lengths.get(ident, shots[ident]["intended_frames"])} frames',
                             text(plan[ident]), text('outline' if shots[ident].get('outline_only')
                                                    else status(steps['03']))]
                            for ident in board.get('order', []))))
        parts.append('</section>')
        for ident in board.get('order', []):
            clip = plan[ident]
            parts.append(self.shot(shots[ident], board, timing, clip, clips[clip]))
        for step in STEPS:
            parts.append(f'<section id="step-{step}"><h2>Step {step} · {text(status(steps[step]))}</h2>')
            for entry in state['empty_slots']:
                if entry['step'] == step:
                    parts.append(f'<div>{slot(entry["path"])}</div>')
            parts.append('</section>')
        parts.extend(('<section><h2>Approval history</h2>', history(self.rows), '</section></main>',
                      f'<script type="application/json" id="vibe2-data">{embedded}</script></body></html>\n'))
        return ''.join(parts)


def build(root):
    state = parse_json(existing(root, 'state.json').read_text(encoding='utf-8'))
    content = Log(root, state, records(root, 'approvals'), records(root, 'jobs')).render()
    atomic(safe(root, 'movie_log.html'), content.encode())
    import build_studio  # imported here: build_studio reuses this module's Log
    build_studio.build(root)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('production', type=Path)
    args = cli.parse_args()
    try:
        build(args.production.resolve())
        print(json.dumps({'movie_log': 'movie_log.html'}))
        return 0
    except Refusal as error:
        return report_error(error, 2)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
        return report_error(error, 1)


def report_error(error, code):
    message = ' '.join(str(error).splitlines())
    print(message, file=sys.stderr)
    print(json.dumps({'error': message, 'exit_code': code}))
    return code


if __name__ == '__main__':
    sys.exit(main())

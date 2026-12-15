"""Validate the JSON Schema subset used by Vibe2."""
import argparse
import json
import re
from pathlib import Path

SCHEMAS = Path(__file__).resolve().parents[1] / 'core' / 'schemas'
FILE_SCHEMAS = {name + '.json': name for name in
                ('direction', 'shotboard', 'timing', 'cut_list', 'refs', 'refs_direct',
                 'selected', 'clip_plan', 'cue_sheet', 'audio_post', 'edit', 'project', 'slots')}
FILE_SCHEMAS['request.json'] = 'take_request'


def approval_schema(name):
    """The schema an approved JSON file is checked against, or None."""
    if name.endswith('.trace.json'):
        return 'trace'
    return FILE_SCHEMAS.get(name)
TYPES = {'object': dict, 'array': list, 'string': str, 'integer': int,
         'number': (int, float), 'boolean': bool, 'null': type(None)}


class Refusal(ValueError):
    """Invalid input or a decision that cannot be applied safely."""


def parse_json(text):
    def reject_constant(token):
        raise Refusal(f'invalid JSON constant {token}')
    return json.loads(text, parse_constant=reject_constant)


def validate(data, name):
    validate_shape(data, name)
    if name in SEMANTIC:
        SEMANTIC[name](data)


def validate_shape(data, name):
    root = parse_json((SCHEMAS / (name + '.schema.json')).read_text())
    _check(data, root, root, name)


def _check(value, rule, root, where):
    if 'oneOf' in rule:
        errors = []
        for choice in rule['oneOf']:
            try:
                _check(value, choice, root, where)
            except Refusal as error:
                errors.append(str(error))
        if len(rule['oneOf']) - len(errors) != 1:
            raise Refusal(f'{where}: expected exactly one matching schema: {" / ".join(errors)}')
    if '$ref' in rule:
        target = root
        for part in rule['$ref'].removeprefix('#/').split('/'):
            target = target[part.replace('~1', '/').replace('~0', '~')]
        _check(value, target, root, where)
    types = rule.get('type', [])
    if isinstance(types, str):
        types = [types]
    if types and not any(isinstance(value, TYPES[kind]) and
                         (kind not in ('integer', 'number') or type(value) is not bool)
                         for kind in types):
        raise Refusal(f'{where}: expected {"/".join(types)}')
    if 'enum' in rule:
        if not any(value == option and type(value) is type(option) for option in rule['enum']):
            raise Refusal(f'{where}: value outside allowed choices')
    if isinstance(value, str) and 'pattern' in rule:
        if not re.search(rule['pattern'], value):
            raise Refusal(f'{where}: invalid format')
    if type(value) in (int, float) and value < rule.get('minimum', value):
        raise Refusal(f'{where}: below minimum')
    if isinstance(value, list) and 'items' in rule:
        if not rule.get('minItems', 0) <= len(value) <= rule.get('maxItems', len(value)):
            raise Refusal(f'{where}: invalid number of items')
        for index, item in enumerate(value):
            _check(item, rule['items'], root, f'{where}[{index}]')
    if isinstance(value, dict):
        properties = rule.get('properties', {})
        for key in rule.get('required', []):
            if key not in value:
                raise Refusal(f'{where}: missing {key}')
        for key, item in value.items():
            if 'propertyNames' in rule:
                _check(key, rule['propertyNames'], root, f'{where} key')
            if key in properties:
                _check(item, properties[key], root, f'{where}.{key}')
            elif rule.get('additionalProperties') is False:
                raise Refusal(f'{where}: unexpected field {key}')
            elif isinstance(rule.get('additionalProperties'), dict):
                _check(item, rule['additionalProperties'], root, f'{where}.{key}')


def require(condition, message):
    if not condition:
        raise Refusal(message)


def direction(data):
    scope = data.get('scope_beats', [])
    require(len(scope) == len(set(scope)), 'direction: duplicate scope_beats')


def legacy_example_board(board):
    # The original Step 1 replay predates setups, the move vocabulary and the cue legend.
    return (board.get('example') is True and 'sound_cues' not in board and 'beat_map' not in board
            and all(board['profile_versions'][layer].endswith('@0.1.0')
                    for layer in ('type', 'style', 'look')))


def shotboard(board):
    ids = sorted(shot['id'] for shot in board['shots'])
    require(ids == sorted(board['order']) and len(set(ids)) == len(ids),
            'shotboard: order must contain each shot once')
    require(ids == sorted(shot for clip in board['clip_plan'] for shot in clip['shots']),
            'shotboard: each shot must appear once in the clip plan')
    legacy = legacy_example_board(board)
    if not legacy:
        require('sound_cues' in board, 'shotboard: missing sound_cues legend')
    for shot in board['shots']:
        name = shot['id']
        if shot.get('outline_only') is not True:
            for key in ('why_it_ends', 'framing', 'camera', 'blocking', 'light', 'dialogue',
                        'cues', 'panels', 'sheets', 'review_question'):
                require(key in shot, f'{name}: missing {key}')
        beats = shot.get('beats', [])
        require(len(beats) == len(set(beats)), f'{name}: duplicate beats')
        if len(beats) >= 2:
            require(shot.get('beat_exception', '').strip(), f'{name}: missing beat_exception')
        camera = shot.get('camera', {})
        if legacy and camera.get('move') in ('push-in', 'pull-out'):
            require('growth_pct' in camera, f'{name}: missing camera growth_pct')
        if not legacy:
            require('setup' in shot.get('framing', {}), f'{name}: missing framing.setup')
        require(all(row['frame'] < shot['intended_frames'] for row in shot.get('blocking', [])),
                f'{name}: blocking frame is outside shot')

    if not legacy:
        shotboard_cues(board)


def shotboard_cues(board):
    legend = board['sound_cues']
    shots = {shot['id']: shot for shot in board['shots']}
    for cue_id, cue in legend.items():
        if cue['kind'] == 'hard':
            require('shot' in cue and 'frame' in cue, f'{cue_id}: hard cue needs a shot and frame')
            shot = shots.get(cue['shot'])
            require(shot is not None and cue['frame'] < shot['intended_frames'],
                    f'{cue_id}: hard cue frame is outside its shot')
            require(cue_id in shot.get('cues', []), f"{shot['id']}: hard cue {cue_id} is missing from cues")
    for shot in board['shots']:
        for cue_id in shot.get('cues', []):
            require(cue_id in legend, f"{shot['id']}: {cue_id} is missing from sound_cues")
            cue = legend[cue_id]
            if cue['kind'] == 'hard':
                require(cue['shot'] == shot['id'], f"{shot['id']}: {cue_id} belongs to {cue['shot']}")


def shotboard_profile(board, profile):
    moves = profile['camera']['movement_scale']
    limit = profile['coverage']['setups_per_scene'][1]
    by_scene = {}
    for shot in board['shots']:
        camera = shot.get('camera', {})
        move = camera.get('move')
        if move is not None:
            require(move in moves, f"{shot['id']}: camera.move {move!r} is outside the resolved vocabulary "
                    f"({', '.join(moves)})")
            require('growth_pct' in camera, f"{shot['id']}: camera.move {move!r} needs growth_pct")
            growth = camera['growth_pct']
            scale = moves[move]['growth_pct']
            low, high = scale if isinstance(scale, list) else (scale, scale)
            require((growth < 0 and low < 0) or (growth > 0 and high > 0)
                    or (growth == 0 and low <= 0 <= high),
                    f"{shot['id']}: growth_pct sign conflicts with camera.move {move!r} "
                    f"(profile growth_pct: {scale})")
        by_scene.setdefault(shot['scene'], set()).add(shot['framing']['setup'])
    for scene, setups in by_scene.items():
        require(len(setups) <= limit, f'{scene}: {len(setups)} setups exceeds the limit of {limit}')


def shotboard_beats(board, brief, scope=None):
    beat_map = board.get('beat_map', {})
    beats = set(re.findall(r'^\s*\|[ \t]*(B[0-9]{2})[ \t]*\|', brief, re.MULTILINE))
    if scope is not None:
        unknown = set(scope) - beats
        require(not unknown, 'direction: scope_beats contains unknown brief beats ' + ', '.join(sorted(unknown)))
        beats = set(scope)
        require('beat_map' in board, 'shotboard: scope_beats requires a beat_map')
    require(set(board.get('beat_genres', {})) <= set(beat_map),
            'shotboard: beat_genres names beats that are not in beat_map')
    missing = beats - beat_map.keys()
    extra = beat_map.keys() - beats
    coverage = 'scoped' if scope is not None else 'brief'
    require(not missing, f'shotboard: beat_map is missing {coverage} beats ' + ', '.join(sorted(missing)))
    unexpected = 'out-of-scope' if scope is not None else 'unknown'
    require(not extra, f'shotboard: beat_map contains {unexpected} beats ' + ', '.join(sorted(extra)))
    mapped = set()
    for beat, shots in beat_map.items():
        require(len(shots) == len(set(shots)), f'{beat}: duplicate shots in beat_map')
        mapped.update((beat, shot) for shot in shots)
    assigned = {(beat, shot['id']) for shot in board['shots'] for beat in shot.get('beats', [])}
    mismatch = mapped ^ assigned
    require(not mismatch, 'shotboard: beats disagree with beat_map for ' +
            ', '.join(f'{beat}/{shot}' for beat, shot in sorted(mismatch)))


def profile_ranges(data):
    sound = data.get('sound', {})
    movement = data.get('camera', {}).get('movement_scale', {})
    growth = {f'{move}.growth_pct': values['growth_pct'] for move, values in movement.items()
              if isinstance(values['growth_pct'], list)}
    ranges = {'typical': data.get('shot_length_frames', {}).get('typical'),
              'setups_per_scene': data.get('coverage', {}).get('setups_per_scene'),
              'sound_leads_picture_frames': sound.get('sound_leads_picture_frames'),
              'music_ducking_db_under_dialogue': sound.get('music_ducking_db_under_dialogue'),
              **data.get('holds', {}), **growth}
    for name, pair in ranges.items():
        require(pair is None or pair[0] <= pair[1], f'profile: {name} minimum exceeds maximum')


def timing(data):
    end = 0
    shots = {}
    for shot in data['shots']:
        start = shot['master_start']
        stop = shot['master_end'] + 1
        require(start == end and stop > start and shot['frames'] == stop - start,
                f"{shot['id']}: invalid or noncontiguous timing")
        require(shot['id'] not in shots, f"{shot['id']}: duplicate timing")
        shots[shot['id']] = (start, stop)
        end = stop
    require(end == data['total_frames'], 'timing: total_frames does not match shots')
    shot_ids = list(shots)
    next_shot = dict(zip(shot_ids, shot_ids[1:]))
    for row in data['lines'] + data['cues']:
        source = row.get('source', 'stem')
        require(('file' in row) == (source == 'stem'),
                f"{row['id']}: a stem needs its file; sound made by H3 or at the edit has none")
    for line in data['lines']:
        shot = line['shot']
        start, stop = shots.get(shot, (0, 0))
        require(start <= line['master_start'] < stop, f"{line['id']}: line starts outside its shot")
        continuation = line.get('continues_into')
        if continuation is not None:
            require(continuation == next_shot.get(shot), f"{line['id']}: continuation must be the next shot")
        end_start, end_stop = shots[continuation or shot]
        require(max(end_start, line['master_start']) <= line['master_end'] < end_stop,
                f"{line['id']}: line ends outside its ending shot")
    for cue in data['cues']:
        point = 'master_frame' in cue
        span = 'master_start' in cue and 'master_end' in cue
        require(point != span and ('master_start' in cue) == ('master_end' in cue),
                f"{cue['id']}: expected a frame or a complete range")
        if span:
            require(cue['master_start'] <= cue['master_end'], f"{cue['id']}: reversed range")
        if cue['sync'] == 'hard':
            require(point and 'shot' in cue, f"{cue['id']}: hard cue needs a frame and shot")


def refs(data):
    editorial = data['editorial_frames']
    request = data['request_frames']
    minimum = max(120, editorial)
    require(editorial == sum(shot['frames'] for shot in data['shots']),
            'refs: editorial length does not match shots')
    require(request == minimum + (5 - minimum) % 17,
            'refs: request length does not match local compiler rounding')
    require(data['reference_frames'] == request <= 345, 'refs: invalid reference length')
    require(data['pad_tail_frames'] == request - editorial, 'refs: invalid tail padding')
    require(data['cut_offsets'] == [shot['clip_local_start'] for shot in data['shots'][1:]],
            'refs: offsets do not match clip-local shot starts')
    entries = {entry['label']: entry for entry in data['references']}
    require(len(entries) == len(data['references']), 'refs: duplicate reference labels')
    for kind in ('Video', 'Audio', 'Picture'):
        numbers = [int(label[-2]) for label in entries if label.startswith('<' + kind)]
        require(sorted(numbers) == list(range(1, len(numbers) + 1)),
                f'refs: nonconsecutive {kind} labels')
    require('<Audio 2>' not in entries, 'refs: at most one audio reference')
    if entries.get('<Audio 1>', {}).get('source') == 'paired track of <Video 1>':
        require(entries.get('<Video 1>', {}).get('include_paired_soundtrack') is True,
                'refs: paired audio needs Video 1 with its soundtrack enabled')


def request_length(editorial):
    """Local H3 compile length: at least 120 frames, rounded up to 17n+5."""
    minimum = max(120, editorial)
    return minimum + (5 - minimum) % 17


def refs_direct(data):
    """A direct-H3 clip: no Blender guide, only pictures the owner confirms."""
    require(data['editorial_frames'] == sum(shot['frames'] for shot in data['shots']),
            'refs_direct: editorial length does not match shots')
    start = 0
    for shot in data['shots']:
        require(shot['clip_local_start'] == start, 'refs_direct: shots must be contiguous from 0')
        start += shot['frames']
    require(data['request_frames'] == request_length(data['editorial_frames']) <= 345,
            'refs_direct: request length must be 17n+5, at least 120 and at most 345')
    labels = [entry['label'] for entry in data['references']]
    require(labels == [f'<Picture {n}>' for n in range(1, len(labels) + 1)],
            'refs_direct: labels must be <Picture 1> onwards, in order')
    first = [entry for entry in data['references'] if entry['kind'] == 'first_frame']
    require(len(first) <= 1, 'refs_direct: at most one first frame')
    require(not first or data['references'][0]['kind'] == 'first_frame',
            'refs_direct: the first frame must be <Picture 1>')
    for entry in data['references']:
        if entry['kind'] == 'first_frame':
            require(entry['file'].startswith(('05_storyboard/', f"09_first_frames/{data['clip']}/")),
                    'refs_direct: a first frame comes from a storyboard panel or this clip\'s step-09 first frame')
        else:
            require(entry['file'].startswith('04_bible/') and not entry['source'].startswith('P'),
                    'refs_direct: character, location and prop pictures come from selected sheets')
    sources = [entry['source'] for entry in data['references']]
    require(len(sources) == len(set(sources)), 'refs_direct: the same source is attached twice')


SEMANTIC = {'direction': direction, 'shotboard': shotboard, 'timing': timing, 'refs': refs,
            'refs_direct': refs_direct,
            'profile_type': profile_ranges, 'profile_style': profile_ranges}


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()

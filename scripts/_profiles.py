"""Load and combine the pinned directing profile layers."""
from pathlib import Path
import re

from _production import safe
from _schema import parse_json, require, validate

ROOT = Path(__file__).resolve().parents[1] / 'profiles'
LAYERS = {
    'type': ('types', 'profile.json', '*/profile.json'),
    'style': ('styles', 'style.json', '*/*/style.json'),
    'look': ('looks', 'look.json', '*/look.json'),
}
METADATA = ('id', 'version', 'layer', 'summary')
ACCUMULATE = {'cut_motivation_rules', 'anti_patterns', 'review_questions', 'examples'}


def read_profile(path, layer, profile_id):
    require(path.is_file(), f'unknown {layer} profile: {profile_id}')
    data = parse_json(path.read_text(encoding='utf-8'))
    validate(data, 'profile_' + layer)
    require(data['id'] == profile_id, f'{layer} profile ID does not match its path: {profile_id}')
    return data


def catalog():
    for layer, (folder, filename, pattern) in LAYERS.items():
        for path in sorted(safe(ROOT, folder).glob(pattern)):
            name = path.relative_to(ROOT / folder).parent.as_posix()
            data = read_profile(safe(ROOT, Path(folder) / name / filename), layer, name)
            yield {key: data[key] for key in ('layer', 'id', 'version', 'summary')}


def merge_objects(earlier, later):
    result = dict(earlier)
    for key, value in later.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            value = merge_objects(result[key], value)
        elif key in ACCUMULATE and key in result:
            value = result[key] + value
        result[key] = value
    return result


def resolve_layers(direction, root=None):
    root = ROOT if root is None else root
    validate(direction, 'direction')
    result = {}
    sources = {}
    layers = {}
    for layer, (folder, filename, _) in LAYERS.items():
        choice = direction[layer]
        name = choice['id']
        pattern = r'[a-z0-9]+(?:-[a-z0-9]+)*'
        if layer == 'style':
            pattern = pattern + '/' + pattern
        require(re.fullmatch(pattern, name), f'invalid {layer} profile ID: {name}')
        directory = Path(folder) / name
        archived = safe(root, directory / 'versions' / choice['version'] / filename)
        path = archived if archived.is_file() else safe(root, directory / filename)
        data = read_profile(path, layer, name)
        require(data['version'] == choice['version'],
                f"version mismatch for {name}: requested {choice['version']}, found {data['version']}")
        if layer == 'style':
            require(data['parent_type'] == direction['type']['id'],
                    f"{name} belongs to {data['parent_type']}, not {direction['type']['id']}")
        layers[layer] = {key: data.pop(key) for key in METADATA}
        source = f"{name}@{choice['version']}"
        result = merge_objects(result, data)
        for key in data:
            if key in ACCUMULATE:
                sources.setdefault(key, []).append(source)
            else:
                sources[key] = source
    result['layers'] = layers
    sources['layers'] = [f"{item['id']}@{item['version']}" for item in layers.values()]
    return result, sources

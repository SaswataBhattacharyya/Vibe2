"""Load immutable presets and resolve a production from its pinned snapshots."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import re
import tempfile

from _production import POSITIVE, approved_file, latest, records, safe
from _profiles import ACCUMULATE as LEGACY_ACCUMULATE, resolve_layers

ACCUMULATE = LEGACY_ACCUMULATE | {'evidence_notes'}
from _schema import parse_json, require, validate

REPO = Path(__file__).resolve().parents[1]
LIBRARY = REPO / 'library'
OWNERSHIP = REPO / 'core/ownership.json'
KINDS = ('type', 'genre', 'style', 'look')
MODELS = ('h3', 'image', 'first-frame', 'blender', 'bgm')
FOLDERS = {kind: kind + 's' for kind in (*KINDS, 'model')}
ID = r'[a-z0-9]+(?:-[a-z0-9]+)*'
VERSION = r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)'
SCENE = r'SC[0-9]{2}'


def read(path):
    return parse_json(path.read_text(encoding='utf-8'))


def ownership():
    return read(OWNERSHIP)


def leaves(fields, prefix=''):
    for key, value in fields.items():
        path = f'{prefix}.{key}' if prefix else key
        if isinstance(value, dict) and value:
            yield from leaves(value, path)
        else:
            yield path, value


def matches(path, prefix):
    return path == prefix or path.startswith(prefix + '.')


def decisions(path, table=None):
    table = ownership() if table is None else table
    path = path.removesuffix('__remove')
    return [row for row in table['decisions'] if any(matches(path, key) for key in row['fields'])]


def permission(kind, path, table):
    """Return the allowed operation and the decision that grants it."""
    if '.' not in path and path in table.get('any_kind_may_add', []):
        return 'append', None
    for row in decisions(path, table):
        if any(matches(path, limit) for limit in row.get('type_limits', [])):
            if kind == 'type':
                return 'set', row
        elif matches(path, 'limits') and row.get('limits_owner'):
            if kind == row['limits_owner']:
                return 'set', row
        elif kind == row['primary']:
            return 'set', row
        elif kind in row.get('modulate', []):
            exceptions = row.get(f'{kind}_may_set', [])
            if any(matches(path, field) for field in exceptions):
                return 'set', row
            if path in row.get('numeric', []):
                return 'numeric', row
            if row['id'] != 'camera':
                return 'modulate', row
    return None, None


def primary_limits(owner, *, library=None):
    library = library or LIBRARY
    version = newest(owner, 'normal', library)
    path = directory(owner, 'normal', version, library=library)
    return read(safe(path, 'preset.json'))['fields'].get('limits', {})


def check_modulation(kind, path, value, table, *, library=None, check_limits=True):
    field = path.removesuffix('__remove')
    mode, row = permission(kind, field, table)
    require(mode, f'{kind} is not allowed to set {path}')
    if mode == 'set':
        return
    if mode == 'append' or mode == 'modulate' and isinstance(value, list) and not numeric(value):
        require(isinstance(value, list) and path == field, f'{kind} may only append to {field}')
        return
    require(numeric(value) and path == field, f'{kind} may only modulate a number or append to {field}')
    values = value if isinstance(value, list) else [value]
    require(values == sorted(values), f'invalid numeric range for {field}')
    limit = primary_limits(row['primary'], library=library).get(field) if check_limits else None
    if limit is not None:
        require(all(limit[0] <= number <= limit[1] for number in values),
                f'{field} is outside the primary owner’s limits {limit}')


def validate_preset(preset, table=None, *, library=None, check_limits=True):
    validate(preset, 'preset')
    table = ownership() if table is None else table
    kind = preset['kind']
    if kind == 'model':
        require(preset['id'] in MODELS and set(preset['fields']) <= {'rules'}, 'invalid model preset fields')
        rules = preset['fields'].get('rules', [])
        require(isinstance(rules, list) and all(isinstance(rule, dict) and
                isinstance(rule.get('id'), str) and isinstance(rule.get('text'), str)
                and type(rule.get('shown')) is bool for rule in rules), 'invalid model rules')
        require(len({rule['id'] for rule in rules}) == len(rules), 'duplicate model rule')
        return preset
    for path, value in leaves(preset['fields']):
        key = path.rsplit('.', 1)[-1]
        if key.endswith('__remove'):
            require(key.removesuffix('__remove') in ACCUMULATE and isinstance(value, list),
                    f'invalid list removal {path}')
        check_modulation(kind, path, value, table, library=library,
                         check_limits=check_limits)
    return preset


def validate_ref(kind, id_, version):
    require(kind in FOLDERS and re.fullmatch(ID, id_) and re.fullmatch(VERSION, version),
            f'invalid preset reference: {kind}.{id_}@{version}')
    require(kind != 'model' or id_ in MODELS, f'unknown model: {id_}')


def bump(old, kind):
    require(re.fullmatch(VERSION, old) and kind in {'major', 'minor', 'patch'}, 'invalid version or bump')
    numbers = list(map(int, old.split('.')))
    i = ('major', 'minor', 'patch').index(kind)
    return '.'.join(map(str, numbers[:i] + [numbers[i] + 1] + [0] * (2 - i)))


def catalog(library=None):
    library = (library or LIBRARY).resolve()
    for kind, folder in FOLDERS.items():
        for file in sorted(safe(library, folder).glob('*/*/preset.json')):
            id_, version = file.parts[-3:-1]
            yield load(kind, id_, version, library=library, check=False)


def newest(kind, id_, library=None):
    library = (library or LIBRARY).resolve()
    require(kind in FOLDERS and re.fullmatch(ID, id_), 'invalid preset kind or ID')
    base = safe(library, Path(FOLDERS[kind]) / id_)
    versions = [path.parent.name for path in base.glob('*/preset.json')
                if re.fullmatch(VERSION, path.parent.name)]
    require(versions, f'unknown preset: {kind}.{id_}')
    return max(versions, key=lambda version: tuple(map(int, version.split('.'))))


def choice(kind, spec, library=None):
    id_, sep, version = spec.partition('@')
    version = version if sep else newest(kind, id_, library)
    validate_ref(kind, id_, version)
    return {'id': id_, 'version': version}


def directory(kind, id_, version, *, root=None, library=None):
    validate_ref(kind, id_, version)
    if root is None:
        return safe((library or LIBRARY).resolve(), f'{FOLDERS[kind]}/{id_}/{version}')
    folder = 'models' if kind == 'model' else kind
    return safe(Path(root).resolve(), f'settings/pinned/{folder}/{id_}@{version}')


def load(kind, id_, version, *, root=None, library=None, check=True):
    path = directory(kind, id_, version, root=root, library=library)
    require(path.is_dir(), f'missing preset snapshot or library version: {kind}.{id_}@{version}')
    preset = read(safe(path, 'preset.json'))
    require((preset.get('kind'), preset.get('id'), preset.get('version')) == (kind, id_, version),
            f'preset identity does not match {path.name}')
    return validate_preset(preset, library=library, check_limits=root is None) if check else preset


def chain(kind, id_, version, *, root=None, library=None):
    seen = set()
    result = []
    while (id_, version) not in seen:
        seen.add((id_, version))
        preset = load(kind, id_, version, root=root, library=library)
        result.append(preset)
        if preset['parent'] is None:
            return list(reversed(result))
        id_, version = preset['parent']['id'], preset['parent']['version']
    require(False, f'parent cycle: {kind}.{id_}@{version}')


def tree_contents(source):
    return {path.relative_to(source): safe(source, path.relative_to(source)).read_bytes()
            for path in source.rglob('*') if path.is_file() or path.is_symlink()}


def pin(root, kind, id_, version, *, library=None):
    snapshots = chain(kind, id_, version, library=library)
    added = []
    for preset in snapshots:
        id_, version = preset['id'], preset['version']
        source = directory(kind, id_, version, library=library)
        dest = directory(kind, id_, version, root=root)
        content = tree_contents(source)
        if dest.exists():
            require(tree_contents(dest) == content, f'pinned snapshot differs: {dest.name}')
            continue
        added.append((dest, content))
    for dest, content in added:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.pin-') as temp:
            stage = Path(temp) / 'snapshot'
            stage.mkdir()
            for rel, body in content.items():
                path = stage / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            try:
                stage.rename(dest)
            except OSError:
                require(dest.is_dir() and tree_contents(dest) == content,
                        f'concurrent pin differs: {dest.name}')
    return snapshots[-1]


def label(preset):
    return f'{preset["kind"]}.{preset["id"]}@{preset["version"]}'


def set_field(result, path, value):
    keys = path.split('.')
    node = result
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = deepcopy(value)


def get_field(result, path, default=None):
    for key in path.split('.'):
        if not isinstance(result, dict) or key not in result:
            return default
        result = result[key]
    return result


def merge(result, sources, fields, source, prefix=''):
    for key, value in fields.items():
        path = f'{prefix}.{key}' if prefix else key
        if key.endswith('__remove'):
            name = key.removesuffix('__remove')
            result[name] = [item for item in result.get(name, []) if item not in value]
            sources.setdefault(path.removesuffix('__remove'), []).append(source)
        elif isinstance(value, dict):
            child = result.get(key)
            if not isinstance(child, dict):
                child = result[key] = {}
            # Limits use dotted keys literally.
            if path == 'limits':
                child.update(deepcopy(value))
                sources.update({f'limits.{field}': source for field in value})
            else:
                merge(child, sources, value, source, path)
        elif (key in ACCUMULATE or isinstance(value, list) and not numeric(value)
              and source.partition('.')[0] in KINDS
              and permission(source.partition('.')[0], path, ownership())[0] == 'modulate'):
            prior = sources.get(path, [])
            sources[path] = (prior if isinstance(prior, list) else [prior]) + [source]
            result.setdefault(key, []).extend(deepcopy(value))
        elif isinstance(value, list) and isinstance(sources.get(path), list):
            result[key] = deepcopy(value) + result[key]
            sources[path].insert(0, source)
        else:
            result[key] = deepcopy(value)
            sources[path] = source


def flatten(kind, id_, version, *, root=None, library=None):
    presets = chain(kind, id_, version, root=root, library=library)
    fields, sources = {}, {}
    for preset in presets:
        merge(fields, sources, preset['fields'], label(preset))
    return fields, sources, presets


def validate_mix(mix):
    require(isinstance(mix, dict) and mix and all(re.fullmatch(ID, key) and
            type(value) is int and 0 <= value <= 100 for key, value in mix.items())
            and sum(mix.values()) == 100, 'genre mix requires integer percentages totaling 100')


def beat_targets(mix, n_beats):
    validate_mix(mix)
    require(type(n_beats) is int and n_beats >= 0, 'invalid beat count')
    eligible = {key: value for key, value in mix.items() if value >= 15}
    targets = dict.fromkeys(mix, 0)
    require(eligible or n_beats == 0, 'no genre meets the 15% beat threshold')
    if eligible:
        total = sum(eligible.values())
        quotients = {key: divmod(value * n_beats, total) for key, value in eligible.items()}
        targets.update({key: pair[0] for key, pair in quotients.items()})
        order = sorted(eligible, key=lambda key: (-quotients[key][1], -eligible[key], key))
        for key in order[:n_beats - sum(targets.values())]:
            targets[key] += 1
    return targets


def approved(root):
    return latest(row for row in records(root, 'approvals') if row['kind'] in POSITIVE)


def board(root):
    path = approved_file(root, approved(root), '03', '03_shotboard/shotboard.json')
    return read(path) if path else {}


def count_beats(root, scene):
    data = board(root)
    return len({beat for shot in data.get('shots', []) if scene is None or shot['scene'] == scene
                for beat in shot.get('beats', [])})


def project(root):
    path = safe(root, 'project.json')
    require(path.is_file(), 'production has no project.json')
    data = read(path)
    validate(data, 'project')
    return data


def numeric(value):
    return type(value) in (int, float) or (isinstance(value, list) and len(value) == 2
                                          and all(type(v) in (int, float) for v in value))


def blend(values):
    ranged = any(isinstance(value, list) for _, value in values)
    if ranged:
        values = [(weight, value if isinstance(value, list) else [value, value])
                  for weight, value in values]
        return [round(sum(Fraction(str(value[i])) * weight for weight, value in values) / 100)
                for i in range(2)]
    return round(sum(Fraction(str(value)) * weight for weight, value in values) / 100)


def override_applies(rule, doc, scene, mix):
    target = rule.get('target')
    scope = rule.get('scope', 'preset' if target else None)
    require(scope in {'global', 'preset', 'scenes'}, 'override must declare its scope')
    if scope == 'scenes':
        scenes = rule.get('scenes')
        require(isinstance(scenes, list) and scenes and
                all(isinstance(id_, str) and re.fullmatch(SCENE, id_) for id_ in scenes),
                'scene override requires a list of scene IDs')
        if scene not in scenes:
            return False
    if target is None:
        require(scope != 'preset', 'preset override requires a target')
        return True
    kind, id_ = target['kind'], target['id']
    require(kind in FOLDERS, 'unknown override target kind')
    if kind == 'model':
        return id_ in doc['models']
    if kind == 'genre':
        return bool(mix.get(id_))
    if scope == 'preset':
        return doc['pinned'][kind]['id'] == id_
    return True


def check_override_fields(kind, previous, changed, table):
    before, after = dict(leaves(previous)), dict(leaves(changed))
    for field in before.keys() | after.keys():
        if before.get(field) == after.get(field):
            continue
        mode, _ = permission(kind, field, table)
        require(mode, f'{kind} override is not allowed to set {field}')
        if mode in {'append', 'modulate'} and isinstance(after.get(field), list) and not numeric(after[field]):
            old = before.get(field, [])
            require(after[field][:len(old)] == old, f'{kind} may only append to {field}')
        if mode != 'set':
            check_modulation(kind, field, after.get(field), table, check_limits=False)


def changed_fields(before, after):
    before, after = dict(leaves(before)), dict(leaves(after))
    return {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}


def apply_override(fields, rule, source, limits):
    if 'changes' in rule:
        from learn import apply_changes
        changed = apply_changes({'fields': fields}, rule['changes'])['fields']
    else:
        changed = deepcopy(fields)
        merge(changed, {}, rule['fields'], source)
    if 'target' in rule:
        check_override_fields(rule['target']['kind'], fields, changed, ownership())
    paths = changed_fields(fields, changed)
    values = dict(leaves(changed))
    for path in sorted(paths & limits.keys()):
        value = values.get(path)
        if value is None and path not in values:
            continue
        lo, hi = limits[path]
        bounds = value if isinstance(value, list) else [value]
        require(numeric(value) and bounds == sorted(bounds) and all(lo <= num <= hi for num in bounds),
                f'{path} is outside the pinned style limits {limits[path]}')
    return changed, paths


def remove_field(fields, path):
    parent, _, key = path.rpartition('.')
    (get_field(fields, parent, {}) if parent else fields).pop(key, None)


def model_fields(root, id_, version, *, scene=None, document=None, library=None):
    """Resolve rules for a pinned model with its applicable project-only lessons."""
    from learn import apply_changes
    root = Path(root).resolve()
    doc = project(root) if document is None else document
    require(doc['models'].get(id_) == version, f'unpinned model: {id_}@{version}')
    fields, _, presets = flatten('model', id_, version, root=None if library is not None else root,
                                 library=library)
    path = safe(root, 'settings/overrides.json')
    for rule in read(path)['rules'] if path.is_file() else []:
        if rule.get('target') == {'kind': 'model', 'id': id_} and override_applies(rule, doc, scene, {}):
            fields = apply_changes({'fields': fields}, rule['changes'])['fields']
            validate_preset({**presets[-1], 'fields': fields})
    return fields


def resolve(root, scene=None, *, document=None, n_beats=None, preview=(), library=None):
    root = Path(root).resolve()
    doc = project(root) if document is None else document
    if doc['preset_format'] == 'profiles-0':
        direction = approved_file(root, approved(root), '01', '01_direction/direction.json')
        require(direction is not None, 'production has no approved direction')
        result, sources = resolve_layers(read(direction), root / 'settings/pinned/legacy')
        return result, sources, {}
    if scene is not None:
        require(re.fullmatch(SCENE, scene), f'invalid scene: {scene}')
    config = doc.get('scenes', {}).get(scene, {})
    mix = config.get('genre_mix', doc['default_genre_mix'])
    validate_mix(mix)
    available = {item['id']: item['version'] for item in doc['genres_available']}
    require(set(mix) <= available.keys(), 'genre mix contains an unpinned genre')
    high = max(mix.values())
    leaders = [name for name, weight in mix.items() if weight == high]
    lead = leaders[0] if len(leaders) == 1 else config.get('lead_tie_break', doc.get('lead_tie_break'))
    require(lead in leaders, f'genre tie in {scene or "default mix"}: ask the owner')
    result, sources = {}, {}

    def snapshot_root(kind, id_, version):
        return None if (kind, id_, version) in preview else root

    def apply(preset_kind, pin_):
        id_, version = pin_['id'], pin_['version']
        for preset in chain(preset_kind, id_, version, root=snapshot_root(preset_kind, id_, version),
                            library=library):
            merge(result, sources, preset['fields'], label(preset))

    apply('type', doc['pinned']['type'])
    apply('style', doc['pinned']['style'])
    style = deepcopy(result)
    style_sources = deepcopy(sources)
    genres = {name: flatten('genre', name, available[name],
                             root=snapshot_root('genre', name, available[name]), library=library)
              for name, weight in mix.items() if weight}
    apply('genre', {'id': lead, 'version': available[lead]})
    override_path = safe(root, 'settings/overrides.json')
    limits = style.get('limits', {})
    remaining_overrides = []
    for i, rule in enumerate(read(override_path)['rules'] if override_path.is_file() else []):
        target = rule.get('target') or {}
        if target.get('kind') == 'model' or not override_applies(rule, doc, scene, mix):
            continue
        source = f'override#{i}'
        if target.get('kind') != 'genre':
            remaining_overrides.append((rule, source))
            continue
        name = target['id']
        data, labels, presets = genres[name]
        patched, paths = apply_override(data, rule, source, limits)
        genres[name] = patched, labels, presets
        missing = object()
        for path in sorted(paths):
            value = get_field(patched, path, missing)
            if value is missing:
                labels.pop(path, None)
            else:
                labels[path] = source
            if name != lead:
                continue
            if value is missing:
                fallback = get_field(style, path, missing)
                if fallback is missing:
                    remove_field(result, path)
                    sources.pop(path, None)
                else:
                    set_field(result, path, fallback)
                    if path in style_sources:
                        sources[path] = style_sources[path]
            else:
                # Preserve contributions from earlier layers on accumulated lists.
                previous = get_field(data, path, [])
                combined = get_field(result, path)
                prior_sources = sources.get(path, [])
                sources[path] = source
                if (isinstance(value, list) and not numeric(value) and isinstance(previous, list)
                        and isinstance(combined, list) and
                        (path.rsplit('.', 1)[-1] in ACCUMULATE or
                         permission('genre', path, ownership())[0] in {'append', 'modulate'})):
                    prefix = len(combined) - len(previous)
                    if prefix > 0 and combined[prefix:] == previous:
                        value = combined[:prefix] + value
                        prior_sources = prior_sources if isinstance(prior_sources, list) else [prior_sources]
                        sources[path] = list(dict.fromkeys([*prior_sources, source]))
                set_field(result, path, value)
    conflicts = []
    if len(genres) > 1:
        fields = {path for data, _, _ in genres.values() for path, value in leaves(data) if numeric(value)}
        for path in sorted(fields):
            fallback = get_field(style, path)
            values = [(name, get_field(data, path, fallback))
                      for name, (data, _, _) in genres.items()]
            if not all(numeric(value) for _, value in values):
                conflicts.append({'field': path, 'reason': 'missing numeric style fallback'})
                continue
            value = blend([(mix[name], value) for name, value in values])
            set_field(result, path, value)
            sources[path] = list(dict.fromkeys(source for name, _ in values
                for source in [genres[name][1].get(path, sources.get(path) or
                    f'style.{doc["pinned"]["style"]["id"]}@{doc["pinned"]["style"]["version"]}')]))
    for field, limit in style.get('limits', {}).items():
        value = get_field(result, field)
        if numeric(value) and any(not limit[0] <= x <= limit[1]
                                  for x in (value if isinstance(value, list) else [value])):
            conflicts.append({'field': field, 'value': value, 'limits': limit})
    apply('look', doc['pinned']['look'])
    for rule, source in remaining_overrides:
        result, paths = apply_override(result, rule, source, limits)
        remaining_fields = dict(leaves(result))
        for path in paths:
            if path in remaining_fields:
                sources[path] = source
            else:
                sources.pop(path, None)
    return result, sources, {'lead': lead, 'mix': mix,
                             'beat_targets': beat_targets(mix, count_beats(root, scene) if n_beats is None else n_beats),
                             'conflicts': conflicts}


def production_profile(root, direction, scene=None):
    """The resolved settings a step checks against.

    A production with a library-1 project.json resolves from its pinned snapshots (the scene's genre
    mix, or the default mix). A legacy production resolves its approved direction from the old
    profiles, from settings/pinned/legacy when it was migrated.
    """
    root = Path(root).resolve()
    path = root / 'project.json'
    if path.is_file():
        doc = project(root)
        if doc['preset_format'] == 'library-1':
            return resolve(root, scene, document=doc, n_beats=0)[0]
        legacy = root / 'settings/pinned/legacy'
        if legacy.is_dir():
            return resolve_layers(direction, legacy)[0]
    return resolve_layers(direction)[0]

"""Studio home discovery and reversible production archival."""
from pathlib import Path
import re
import unicodedata

import approve
import _changes as changes
from _config import load_config
from _schema import Refusal, require
from _undo import checked, entries, event, evidence


BESIDE_VIBE2 = Path(__file__).resolve().parents[1].parent / 'Vibe2-productions'


def default_folder():
    """config/local.json's productions_root; before setup, Vibe2-productions next to the vibe2 folder."""
    try:
        return Path(load_config()['productions_root'])
    except Refusal:
        return BESIDE_VIBE2


def slugify(title):
    require(isinstance(title, str), 'production name is required')
    plain = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode()
    slug = re.sub(r'[^a-z0-9]+', '-', plain.lower()).strip('-')
    require(slug, 'use a name containing letters or numbers')
    return slug


def move(path, restore, is_production):
    source = Path(path).expanduser().absolute()
    require(not source.is_symlink() and is_production(source), 'production folder is missing or linked')
    source = source.resolve()
    if restore:
        require(source.parent.name == 'archive', 'this production is not archived')
        target = source.parent.parent / source.name
    else:
        require(source.parent.name != 'archive', 'production is already archived')
        target = source.parent / 'archive' / source.name
        require(not target.parent.is_symlink(), 'archive folder is linked')
    with approve.lock(source), changes.locked(source):
        require(not target.exists() and not target.is_symlink(), f'{target.name} already exists at the destination')
        if restore:
            row = dict(entries(source)).get('archive')
            require(row and row['kind'] == 'archive', 'archive decision is missing')
            for output in row['outputs']:
                checked(source, output)
        else:
            outputs = [evidence(source, path.relative_to(source).as_posix())
                       for path in sorted(source.rglob('*')) if path.is_file()
                       and path.relative_to(source).parts[0] != 'log'
                       and not path.name.startswith('.upload-')]
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        try:
            event(target, 'restore' if restore else 'archive', '01', 'archive',
                  'Restored production' if restore else 'Archived production', () if restore else outputs)
        except (OSError, ValueError):
            target.rename(source)
            raise
    return target

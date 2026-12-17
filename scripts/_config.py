"""Load machine-local configuration and check an optional tool at point of use."""
import argparse
import os
from pathlib import Path

from _schema import Refusal, parse_json

CONFIG = Path(__file__).resolve().parents[1] / 'config' / 'local.json'
PLACEHOLDER = '/' + '/'.join(('absolute', 'path')) + '/'
REQUIRED = ('schema_version', 'productions_root', 'tools', 'mcp_servers', 'models', 'gpu_guard')


def has_placeholder(value):
    if isinstance(value, dict):
        return any(has_placeholder(entry) for entry in value.values())
    if isinstance(value, list):
        return any(has_placeholder(entry) for entry in value)
    return isinstance(value, str) and value.startswith(PLACEHOLDER)


def load_config(tool=None, *, path=CONFIG):
    data = parse_json(path.read_text(encoding='utf-8')) if path.is_file() else {}
    if not isinstance(data, dict):
        raise Refusal('local configuration must be an object')
    missing = [key for key in REQUIRED if key not in data]
    if isinstance(data.get('gpu_guard'), dict) and 'max_temp_c' not in data['gpu_guard']:
        missing.append('gpu_guard.max_temp_c')
    if missing:
        raise Refusal('missing configuration keys: ' + ', '.join(missing))
    if not isinstance(data['tools'], dict):
        raise Refusal('configuration tools must be an object')
    # VIBE2_PRODUCTIONS_ROOT points one run (a test, a demo) at another productions folder.
    if os.environ.get('VIBE2_PRODUCTIONS_ROOT'):
        data['productions_root'] = os.environ['VIBE2_PRODUCTIONS_ROOT']
    root = data['productions_root']
    if not isinstance(root, str) or not Path(root).is_absolute() or has_placeholder(root):
        raise Refusal('productions_root must be an absolute path; edit config/local.json')
    try:
        Path(root).mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise Refusal(f'cannot create productions_root: {error.strerror}') from error
    if tool is None:
        return data
    kind, _, name = tool.partition('/')
    entry = data['tools'].get(kind)
    if name and isinstance(entry, list):
        entry = next((item for item in entry if isinstance(item, dict) and item.get('name') == name), None)
    if not isinstance(entry, dict) or has_placeholder(entry):
        raise Refusal(f'tool {tool} is not configured: edit config/local.json')
    variable = entry.get('api_key_env')
    if variable and not os.environ.get(variable):
        raise Refusal(f'tool unavailable: {tool} requires {variable}')
    return entry


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()

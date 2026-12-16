"""Serve Vibe2 Studio for one production on this computer only.

    python3 scripts/studio.py <production> [--port 8765]

Opens nothing on the network: it binds to 127.0.0.1. It serves the production's files,
rebuilds studio.html on page load, exposes the §8.1 JSON API (all writes hash-checked
through _changes), and streams server-sent events for live reload. It never starts
any generation and never turns Teach on by itself.
"""
import argparse
import difflib
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import mimetypes
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit

import _changes as changes
import _library as lib
from _production import atomic, digest, json_bytes, records, safe
from _schema import Refusal, SCHEMAS, parse_json, require
import _slots_import as slots_import
import _folders
import _home
import _prompt_pack as packs
import _undo
import _sound
import approve as approvals
import build_studio
import feedback as feedbacks
import learn as learning
import new_production
import route as routes
import settings as preset_settings
import trace as tracing

MAX_BODY = 2 * 1024 * 1024
STUDIO_WHO = {'host': 'studio'}
STUDIO_MODEL = 'owner, in Vibe2 Studio'
RECENT_DEFAULT = Path.home() / '.config' / 'vibe2' / 'recent.json'
LOCK_NAMES = {'.lock', 'changes.lock', 'signals.lock', 'log.lock'}


def _approval_host():
    hosts = parse_json((SCHEMAS / 'approval_line.schema.json').read_text(encoding='utf-8'))['$defs']['host']['enum']
    return 'studio' if 'studio' in hosts else 'other'


def _recent_file(recent_path=None):
    return Path(recent_path) if recent_path is not None else RECENT_DEFAULT


def _safe_regular_file(root, rel):
    try:
        target = safe(root, rel)
    except Refusal:
        return None
    if target.is_symlink() or not target.is_file():
        return None
    return target


def _is_production(path):
    path = Path(path)
    if not path.is_dir():
        return False
    resolved = path.resolve()
    return (_safe_regular_file(resolved, 'project.json') is not None or
            _safe_regular_file(resolved, 'state.json') is not None)


def _project_summary(path):
    resolved = Path(path).resolve()
    name, slug, fmt = resolved.name, resolved.name, None
    pfile = _safe_regular_file(resolved, 'project.json')
    if pfile is not None:
        try:
            doc = parse_json(pfile.read_text(encoding='utf-8'))
            name = doc.get('name') or name
            slug = doc.get('slug') or slug
            fmt = doc.get('preset_format')
        except (OSError, ValueError):
            pass
    return {'path': str(resolved), 'name': name, 'slug': slug, 'preset_format': fmt}


def archived_productions(parents):
    archived = []
    for parent in sorted(parents):
        directory = parent / 'archive'
        if directory.is_symlink():
            continue
        for path in sorted(directory.glob('*')):
            if path.is_symlink() or not _is_production(path):
                continue
            try:
                row = dict(_undo.entries(path.resolve())).get('archive')
            except (OSError, ValueError):
                continue
            if row and row['kind'] == 'archive':
                archived.append(dict(_project_summary(path), time=row['time'],
                                     host=row['host'], reason=row['owner_note']))
    return sorted(archived, key=lambda item: item['time'], reverse=True)


def load_recent(current, recent_path=None):
    store = _recent_file(recent_path)
    paths = []
    if store.is_file():
        try:
            raw = parse_json(store.read_text(encoding='utf-8'))
            if isinstance(raw, list):
                paths = [str(p) for p in raw if isinstance(p, str)]
            elif isinstance(raw, dict) and isinstance(raw.get('paths'), list):
                paths = [str(p) for p in raw['paths'] if isinstance(p, str)]
        except (OSError, ValueError):
            paths = []
    current_str = str(Path(current).resolve()) if current else ''
    ordered = ([current_str] if current else []) + [p for p in paths if p != current_str]
    base = _home.default_folder()
    if base.is_dir():
        ordered.extend(str(path) for path in sorted(base.iterdir()) if path.name != 'archive')
    valid = []
    seen = set()
    temp = Path(tempfile.gettempdir()).resolve()
    for item in ordered:
        resolved = str(Path(item).resolve())
        if resolved in seen or (resolved != current_str and Path(resolved).is_relative_to(temp)):
            continue
        if _is_production(Path(resolved)):
            seen.add(resolved)
            valid.append(resolved)
    return valid[:20]


def archive_parents(recent_path=None):
    store = _recent_file(recent_path)
    try:
        raw = parse_json(store.read_text(encoding='utf-8'))
        return {Path(p) for p in raw.get('archive_parents', []) if isinstance(p, str)} if isinstance(raw, dict) else set()
    except (OSError, ValueError, TypeError):
        return set()


def save_recent(current, recent_path=None, *, archive_parent=None):
    valid = load_recent(current, recent_path=recent_path)
    store = _recent_file(recent_path)
    try:
        parents = archive_parents(recent_path)
        if archive_parent is not None:
            parents.add(archive_parent)
        atomic(store, json_bytes({'paths': valid, 'archive_parents': sorted(str(p) for p in parents)}))
    except OSError:
        pass
    return valid


def _last_change_for(root, rel):
    try:
        for row in reversed(changes.rows(root)):
            if row.get('file') == rel:
                return row.get('who'), row.get('time')
    except (OSError, Refusal, ValueError):
        pass
    return None, None


def _changed_line_path(before_text, after_text):
    """Compute #L<start>-L<end> range of lines changed in before_text -> after_text."""
    old_lines = before_text.splitlines()
    new_lines = after_text.splitlines()
    sm = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    changed = []
    for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
        if tag != 'equal':
            start = i1 + 1
            end = max(start, i2)
            changed.append((start, end))
    if not changed:
        return ''
    lo = min(s for s, _ in changed)
    hi = max(e for _, e in changed)
    return f'#L{lo}' if lo == hi else f'#L{lo}-L{hi}'


def _snapshot_mtimes(root):
    snap = {}
    root = Path(root).resolve()
    if not root.is_dir():
        return snap
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        # Never descend into symlinks
        dirnames[:] = [d for d in dirnames if not (dp / d).is_symlink()]
        for fname in filenames:
            if fname in LOCK_NAMES or fname in ('studio.html', 'movie_log.html'):
                continue
            path = dp / fname
            if path.is_symlink() or not path.is_file():
                continue
            try:
                rel = path.relative_to(root).as_posix()
                if rel.startswith('log/cursors/'):
                    continue
                checked = safe(root, rel)
                st = checked.stat()
                snap[rel] = (st.st_mtime_ns, st.st_size)
            except (OSError, Refusal, ValueError):
                continue
    return snap


def _library_payload(root, library=None):
    rows = preset_settings.list_presets(root, library=library)
    items = []
    for row in rows:
        kind, id_, versions = row['kind'], row['id'], row['versions']
        latest_ver = versions[0]
        detail = preset_settings.show(kind, f'{id_}@{latest_ver}', resolved=True, library=library)
        changelog = ''
        try:
            cpath = lib.directory(kind, id_, latest_ver, library=library) / 'changelog.md'
            if cpath.is_file():
                changelog = cpath.read_text(encoding='utf-8')
        except (OSError, Refusal):
            pass
        items.append({
            **row,
            'name': detail['preset'].get('name', id_),
            'intent': detail['preset'].get('intent', ''),
            'parents': detail['parents'],
            'preset': detail['preset'],
            'resolved': detail.get('resolved', {}),
            'fields': detail.get('fields', {}),
            'changelog': changelog,
        })
    return {'presets': items}


def _duplicate_production(root, to_slug, name=None):
    require(isinstance(to_slug, str) and re.fullmatch(new_production.SLUG, to_slug),
            'to_slug must be lowercase words joined by hyphens')
    root = Path(root).resolve()
    dest = (root.parent / to_slug).resolve()
    require(not dest.exists(), f'destination already exists: {dest}')

    # Finding 10: refuse symlinks and any escaping path before copying.
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for entry_name in dirnames + filenames:
            if entry_name in LOCK_NAMES:
                continue
            full = dp / entry_name
            require(not full.is_symlink(), f'refusing symlink in production: {entry_name}')
            rel = full.relative_to(root).as_posix()
            safe(root, rel)

    def ignore(_dir, names):
        return [n for n in names if n in LOCK_NAMES]

    shutil.copytree(root, dest, symlinks=True, ignore=ignore)
    pfile = safe(dest, 'project.json')
    if pfile.is_file():
        doc = parse_json(pfile.read_text(encoding='utf-8'))
        doc['slug'] = to_slug
        doc['name'] = (name or f"{doc.get('name') or root.name} (copy)").strip()
        atomic(pfile, json_bytes(doc))
    return dest


def _parse_teach_target(raw):
    if raw is None or raw == '' or raw == 'off':
        return None
    if isinstance(raw, str):
        return feedbacks.target(raw)
    if isinstance(raw, dict) and 'kind' in raw and 'id' in raw:
        return feedbacks.target(f"{raw['kind']}:{raw['id']}")
    raise Refusal('invalid Teach target')


PRODUCTION_HEADER = 'X-Vibe2-Production'


def _production_matches(requested, current):
    if isinstance(requested, str):
        return requested == current['token']
    if isinstance(requested, dict):
        req_token = requested.get('token')
        if req_token is not None and req_token != current['token']:
            return False
        req_path = requested.get('path')
        req_id = requested.get('id') or requested.get('slug')
        if req_path is None or req_id is None:
            return False
        return str(req_path) == current['path'] and str(req_id) == current['id']
    return False


def handler_for(root, port, *, recent_path=None, library=None, poll_interval=1.0, stop_event=None):
    allowed_hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
    initial = Path(root).resolve() if root else None
    ctx = {
        'root': initial,
        'initial_root': initial,
        'switched': False,
        'recent': recent_path,
        'library': library,
        'poll_interval': poll_interval,
        'stop': stop_event or threading.Event(),
        'lock': threading.Lock(),
    }

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            with ctx['lock']:
                current = ctx['root']
            super().__init__(*args, directory=str(current), **kwargs)

        def log_message(self, fmt, *args):
            sys.stderr.write('studio: ' + fmt % args + '\n')

        def current_root(self):
            with ctx['lock']:
                return ctx['root']

        def switch_root(self, new_root):
            resolved = Path(new_root).resolve()
            with ctx['lock']:
                ctx['root'] = resolved
                ctx['switched'] = True
            save_recent(resolved, recent_path=ctx['recent'])
            if _safe_regular_file(resolved, 'state.json') is not None:
                build_studio.build(resolved, library=ctx['library'])
            return resolved

        def _requested_production(self, query=None, body=None):
            hdr = (self.headers.get(PRODUCTION_HEADER) or '').strip() or None
            qval = ((query or {}).get('production') or [''])[0].strip() or None
            bval = body.get('production') if isinstance(body, dict) else None
            if isinstance(bval, str):
                bval = bval.strip() or None
            supplied = [v for v in (hdr, qval, bval) if v is not None]
            if not supplied:
                return None
            # If multiple channels supplied production identity, they must agree.
            first = supplied[0]
            first_token = first.get('token') if isinstance(first, dict) else first
            for other in supplied[1:]:
                other_token = other.get('token') if isinstance(other, dict) else other
                if first_token and other_token and first_token != other_token:
                    raise Refusal('conflicting production identities in request')
            return first

        def resolve_production(self, query=None, body=None, *, allow_legacy_unswitched=False):
            """Bind a request to its named production; never silently write to 'current'."""
            try:
                requested = self._requested_production(query=query, body=body)
            except Refusal as error:
                self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error), 'code': 'production_invalid'})
                return None, None
            with ctx['lock']:
                active_root = ctx['root']
                switched = ctx['switched']
                initial_root = ctx['initial_root']
            if active_root is None or not _is_production(active_root):
                self.send_json(HTTPStatus.CONFLICT, {'error': 'Open a production in Home first'})
                return None, None
            current = build_studio.production_identity(active_root)
            if requested is None:
                if allow_legacy_unswitched and not switched and active_root == initial_root:
                    return active_root, current
                self.send_json(HTTPStatus.BAD_REQUEST, {
                    'error': 'missing production identity',
                    'code': 'production_required',
                    'current': current,
                })
                return None, None
            if not _production_matches(requested, current):
                self.send_json(HTTPStatus.CONFLICT, {
                    'error': f"production mismatch: request is for {requested}, server is on {current['token']}",
                    'code': 'production_mismatch',
                    'expected': requested,
                    'current': current,
                })
                return None, None
            return active_root, current

        def end_headers(self):
            buf = getattr(self, '_headers_buffer', ())
            if not any(line.lower().startswith(b'cache-control:') for line in buf):
                self.send_header('Cache-Control', 'no-store')
            super().end_headers()

        def send_error(self, code, message=None, explain=None):
            # API callers always get JSON, so the page can show a readable reason.
            if urlsplit(self.path).path.startswith('/api/') and code != HTTPStatus.NOT_MODIFIED:
                reason = message or {HTTPStatus.FORBIDDEN: 'refused by the Studio (unknown action or not this browser tab)',
                                     HTTPStatus.NOT_FOUND: 'not found'}.get(code, HTTPStatus(code).phrase)
                return self.send_json(code, {'error': reason})
            return super().send_error(code, message, explain)

        def send_json(self, status, body):
            data = json.dumps(body, sort_keys=True, ensure_ascii=False).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def trusted(self):
            # Refuse requests from other sites (DNS rebinding, cross-site forms).
            if self.headers.get('Host') not in allowed_hosts:
                return False
            origin = self.headers.get('Origin')
            return origin is None or origin.split('://', 1)[-1] in allowed_hosts

        def route_state(self, root=None):
            target = root if root is not None else self.current_root()
            return build_studio.collect(target, library=ctx['library'])['route']

        def read_json_body(self):
            if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
                self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {'error': 'JSON only'})
                return None
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                self.send_json(HTTPStatus.BAD_REQUEST, {'error': 'bad Content-Length'})
                return None
            if not 0 < length <= MAX_BODY:
                self.send_json(HTTPStatus.BAD_REQUEST, {'error': 'bad body'})
                return None
            try:
                body = parse_json(self.rfile.read(length).decode('utf-8'))
                if not isinstance(body, dict):
                    raise Refusal('expected an object')
                return body
            except (Refusal, ValueError, UnicodeError) as error:
                self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
                return None

        def handle_sse(self, query):
            bound_root, bound_prod = self.resolve_production(query=query)
            if bound_root is None:
                return
            once = query.get('once', ['0'])[0] == '1'
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Cache-Control', 'no-cache')
                self.send_header('Connection', 'keep-alive')
                self.end_headers()
                self.wfile.write(b': connected\n\n')
                self.wfile.flush()
                if once:
                    return
                last_snap = _snapshot_mtimes(bound_root)
                was_active = True
                last_other_root = None
                while not ctx['stop'].is_set():
                    ctx['stop'].wait(ctx['poll_interval'])
                    if ctx['stop'].is_set():
                        break
                    cur_root = self.current_root()
                    if cur_root != bound_root:
                        if was_active or cur_root != last_other_root:
                            payload = json.dumps({
                                'type': 'production_changed',
                                'expected': bound_prod,
                                'current': build_studio.production_identity(cur_root) if cur_root is not None else None,
                            })
                            self.wfile.write(f'data: {payload}\n\n'.encode('utf-8'))
                            self.wfile.flush()
                            was_active = False
                            last_other_root = cur_root
                        continue
                    if not was_active:
                        payload = json.dumps({
                            'type': 'production_restored',
                            'production': bound_prod,
                        })
                        self.wfile.write(f'data: {payload}\n\n'.encode('utf-8'))
                        self.wfile.flush()
                        was_active = True
                        last_other_root = None
                    cur_snap = _snapshot_mtimes(bound_root)
                    changed = sorted(
                        {k for k in last_snap.keys() | cur_snap.keys() if last_snap.get(k) != cur_snap.get(k)}
                    )
                    if changed:
                        payload = json.dumps({
                            'type': 'changed',
                            'files': changed,
                            'production': bound_prod,
                        })
                        self.wfile.write(f'data: {payload}\n\n'.encode('utf-8'))
                        self.wfile.flush()
                        last_snap = cur_snap
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def prompt_card(self, root, query):
            name = query.get('prompt', [''])[0]
            card = next((row for row in build_studio.collect(root, library=ctx['library'])['prompts']['items']
                         if row['prompt'] == name), None)
            require(card is not None, 'unknown prompt card')
            return card

        def send_prompt_file(self, source, length, mime, disposition):
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(length))
                self.send_header('Content-Disposition', disposition)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                shutil.copyfileobj(source, self.wfile)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def prompt_download(self, root, query):
            card = self.prompt_card(root, query)
            index = query.get('file', [''])[0]
            if index == 'zip':
                with tempfile.TemporaryFile() as source:
                    packs.zip_references(root, card['bring'], source)
                    length = source.tell()
                    source.seek(0)
                    return self.send_prompt_file(source, length, 'application/zip',
                                                 'attachment; filename="vibe2-references.zip"')
            require(index.isascii() and index.isdecimal() and int(index) < len(card['bring']), 'unknown reference')
            ref = card['bring'][int(index)]
            require(ref['status'] == 'ready', f"{ref['name']}: reference {ref['status']}")
            mime = mimetypes.guess_type(ref['name'])[0]
            inline = query.get('preview') == ['1'] and (
                ref['image'] or (ref['label'].startswith('<Video') and mime in ('video/mp4', 'video/webm')))
            mime = mime if inline and mime else 'application/octet-stream'
            disposition = ('inline' if inline else 'attachment') + "; filename*=UTF-8''" + quote(ref['name'], safe='')
            with packs.open_reference(root, ref) as source:
                return self.send_prompt_file(source, os.fstat(source.fileno()).st_size, mime, disposition)

        def do_GET(self):
            if not self.trusted():
                return self.send_error(HTTPStatus.FORBIDDEN)
            split = urlsplit(self.path)
            path = unquote(split.path)
            query = parse_qs(split.query)
            try:
                if path == '/api/home':
                    current = self.current_root()
                    base = _home.default_folder()
                    recent = load_recent(current, recent_path=ctx['recent'])
                    parents = {base, *(Path(item).parent for item in recent)}
                    parents.update(archive_parents(ctx['recent']))
                    return self.send_json(HTTPStatus.OK, {
                        'folder': str(base), 'recent': [_project_summary(Path(item)) for item in recent],
                        'archived': archived_productions(parents)})
                if path == '/api/folders':
                    return self.send_json(HTTPStatus.OK, _folders.listing(
                        (query.get('path') or [''])[0], _home.default_folder()))
                if path == '/api/bin':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, {'items': [
                        dict(row, key=key) for key, row in _undo.entries(root) if row['kind'] != 'archive'],
                        'archived': archived_productions({root.parent})})
                if path == '/api/sound':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, dict(_sound.read(root), hash=_sound.hash_now(root)))
                if path == '/api/projects':
                    root = self.current_root()
                    rec = load_recent(root, recent_path=ctx['recent'])
                    return self.send_json(HTTPStatus.OK, {
                        'current': str(root),
                        'production': build_studio.production_identity(root) if root else None,
                        'recent': rec,
                        'items': [_project_summary(Path(p)) for p in rec],
                    })
                if path == '/api/route':
                    root, _ = self.resolve_production(query=query, allow_legacy_unswitched=True)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, self.route_state(root))
                if path == '/api/state':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, build_studio.collect(root, library=ctx['library']))
                if path == '/api/events':
                    return self.handle_sse(query)
                if path == '/api/file':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    rel = (query.get('path') or [''])[0]
                    require(rel, 'missing path query parameter')
                    target = changes.working_file(root, rel)
                    if not target.is_file():
                        return self.send_json(HTTPStatus.NOT_FOUND, {'error': f'file not found: {rel}'})
                    # Finding 3: read bytes once, derive content and hash from those exact bytes.
                    text, h = build_studio.read_text_and_hash(target)
                    return self.send_json(HTTPStatus.OK, {
                        'path': rel,
                        'content': text,
                        'hash': h,
                    })
                if path == '/api/library':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, _library_payload(root, library=ctx['library']))
                if path == '/api/prompts/download':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.prompt_download(root, query)
                if path == '/api/prompts':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, build_studio.collect(root, library=ctx['library'])['prompts'])
                if path == '/api/learning':
                    root, _ = self.resolve_production(query=query)
                    if root is None:
                        return
                    return self.send_json(HTTPStatus.OK, build_studio.collect_learning(root))
            except (Refusal, ValueError, UnicodeError) as error:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
            except OSError as error:
                return self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': str(error)})

            root = self.current_root()
            if path == '/home' or (root is None and path == '/'):
                data = Path(__file__).with_name('studio_home.html').read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if root is None:
                return self.send_error(HTTPStatus.NOT_FOUND)
            if path in ('/', '/studio.html'):
                build_studio.build(root, library=ctx['library'])
                self.path = '/studio.html'
            else:
                try:
                    target = safe(root, path.lstrip('/'))
                except Refusal:
                    return self.send_error(HTTPStatus.NOT_FOUND)
                if not target.is_file() or target.name.startswith('.'):
                    return self.send_error(HTTPStatus.NOT_FOUND)
            return super().do_GET()

        def do_HEAD(self):
            return self.send_error(HTTPStatus.METHOD_NOT_ALLOWED)

        def handle_slot_upload(self, query, sound=False, prompt=False):
            root, _ = self.resolve_production(query=query)
            if root is None:
                return
            slot_id = (query.get('slot') or [''])[0].strip()
            image_id = (query.get('image') or [''])[0].strip() or None
            card = None
            tool = ''
            if prompt:
                try:
                    card = self.prompt_card(root, query)
                    require(card['drop'], 'this prompt has no result slot')
                    tool = query.get('tool', [''])[0].strip()
                    require(len(tool) <= 120, 'tool name must be at most 120 characters')
                except (Refusal, OSError, ValueError, KeyError) as error:
                    return self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
            raw_name = unquote((self.headers.get('X-Filename') or '').strip())
            fname = Path(raw_name).name if raw_name else ''
            ext = Path(fname).suffix.lower() if fname else ''
            allowed_exts = slots_import.IMAGE_EXTS if (card and card['drop']['media'] == 'image') or image_id else slots_import.VIDEO_EXTS
            if ext not in (_sound.EXTENSIONS if sound else allowed_exts):
                return self.send_json(
                    HTTPStatus.BAD_REQUEST,
                    {'error': f'unsupported file extension {ext or "(none)"}: expected {", ".join(sorted(_sound.EXTENSIONS if sound else allowed_exts))}'},
                )
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': 'bad Content-Length'})
            if not 0 < length <= slots_import.MAX_UPLOAD_BYTES:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': 'upload size out of range'})
            tmp_dir = root
            import tempfile
            try:
                fd, tmp_name = tempfile.mkstemp(dir=tmp_dir, prefix='.upload-', suffix=ext)
            except OSError as error:
                return self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': str(error)})
            expected = query.get('base_hash', [None])[0]
            tmp_path = Path(tmp_name)
            try:
                remaining = length
                with os.fdopen(fd, 'wb') as out:
                    while remaining > 0:
                        chunk = self.rfile.read(min(65536, remaining))
                        if not chunk:
                            break
                        out.write(chunk)
                        remaining -= len(chunk)
                if remaining != 0:
                    return self.send_json(HTTPStatus.BAD_REQUEST, {'error': 'incomplete upload'})
                if sound:
                    result = _sound.add(root, tmp_path, query.get('track', [''])[0],
                                        float(query.get('at', ['0'])[0]), fname)
                    return self.send_json(HTTPStatus.OK, result)
                if card:
                    result = packs.import_result(root, card['drop'], tmp_path,
                                                 tool=tool, filename=fname, who=STUDIO_WHO, base_hash=expected)
                    return self.send_json(HTTPStatus.OK, result)
                result = slots_import.fill_slot(
                    root, slot_id, tmp_path,
                    image_id=image_id, origin=fname, base_hash=expected, who=STUDIO_WHO,
                )
                return self.send_json(HTTPStatus.OK, result)
            except changes.Conflict as error:
                return self.send_json(HTTPStatus.CONFLICT, {'error': str(error)})
            except (Refusal, ValueError, KeyError, UnicodeError) as error:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
            except OSError as error:
                return self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': str(error)})
            finally:
                tmp_path.unlink(missing_ok=True)

        def do_POST(self):
            if not self.trusted():
                return self.send_error(HTTPStatus.FORBIDDEN)
            split = urlsplit(self.path)
            path = unquote(split.path)
            query = parse_qs(split.query)
            if path == '/api/sound/upload':
                return self.handle_slot_upload(query, sound=True)
            if path == '/api/prompts/upload':
                return self.handle_slot_upload(query, prompt=True)
            if path == '/api/slots/upload':
                return self.handle_slot_upload(query)
            allowed_post = {
                '/api/route', '/api/projects/open', '/api/projects/new', '/api/projects/duplicate',
                '/api/file', '/api/json', '/api/library/fork', '/api/settings/impact',
                '/api/settings/apply', '/api/stale/dismiss', '/api/feedback', '/api/feedback/teach',
                '/api/learning/decide', '/api/approve',
                '/api/slots/insert', '/api/slots/remove', '/api/slots/image',
                '/api/projects/archive', '/api/projects/restore', '/api/undo', '/api/folders/pick',
                '/api/sound/update', '/api/sequence/format', '/api/slots/fill', '/api/slots/prompt', '/api/slots/approve', '/api/edits/add',
            }
            if path not in allowed_post:
                return self.send_error(HTTPStatus.FORBIDDEN)
            body = self.read_json_body()
            if body is None:
                return
            root = None
            try:
                if path in ('/api/projects/archive', '/api/projects/restore'):
                    name = body.get('path')
                    require(isinstance(name, str) and name.strip(), 'production folder required')
                    with ctx['lock']:
                        destination = _home.move(name, path.endswith('/restore'), _is_production)
                        if ctx['root'] and ctx['root'] == Path(name).expanduser().resolve():
                            ctx['root'] = None
                            ctx['switched'] = True
                        if path.endswith('/restore'):
                            save_recent(destination, recent_path=ctx['recent'])
                        else:
                            save_recent(ctx['root'], recent_path=ctx['recent'], archive_parent=destination.parent.parent)
                    return self.send_json(HTTPStatus.OK, {'path': str(destination)})
                if path == '/api/projects/open':
                    raw_path = body.get('path')
                    require(isinstance(raw_path, str) and raw_path.strip(), 'path is required')
                    target = Path(raw_path).expanduser().resolve()
                    require(_is_production(target), 'not a Vibe2 production (missing project.json or state.json)')
                    require(target.parent.name != 'archive', 'restore the production in Home first')
                    opened = self.switch_root(target)
                    return self.send_json(HTTPStatus.OK, {
                        'current': str(opened),
                        'production': build_studio.production_identity(opened),
                        'state': build_studio.collect(opened, library=ctx['library']),
                    })

                if path == '/api/folders/pick':
                    title = body.get('title') if isinstance(body.get('title'), str) else 'Choose a folder'
                    try:
                        chosen = _folders.pick(title[:120], body.get('start') or str(_home.default_folder()))
                    except _folders.Unavailable:
                        return self.send_json(HTTPStatus.OK, {'available': False})
                    return self.send_json(HTTPStatus.OK, {'available': True, 'path': chosen,
                                                          'production': bool(chosen) and _folders.is_production(Path(chosen))})

                if path == '/api/projects/new':
                    parent_dir = body.get('parent_dir') or str(_home.default_folder())
                    slug = _home.slugify(body.get('slug') or body.get('name'))
                    require(isinstance(parent_dir, str) and parent_dir.strip(), 'parent_dir is required')
                    require(isinstance(slug, str) and slug.strip(), 'slug is required')
                    parent = Path(parent_dir).expanduser().resolve()
                    dest = parent / slug
                    require(not dest.exists() and not dest.is_symlink()
                            and not (parent / 'archive' / slug).exists(), f'{slug} is taken; choose another name')
                    created = new_production.create(
                        slug, path=dest, name=body.get('name') or None,
                        presets=body.get('presets') or None,
                        start=body.get('start') or 'brief',
                    )
                    opened = self.switch_root(Path(created['production']))
                    return self.send_json(HTTPStatus.OK, {
                        'current': str(opened),
                        'production': build_studio.production_identity(opened),
                        'created': created,
                        'state': build_studio.collect(opened, library=ctx['library']),
                    })

                if path == '/api/library/fork':
                    kind = body.get('kind')
                    source = body.get('from')
                    name = body.get('name')
                    require(isinstance(kind, str) and isinstance(source, str) and isinstance(name, str) and name.strip(),
                            'kind, from, and name are required')
                    preset = preset_settings.fork(
                        kind, source, name.strip(), body.get('intent') or '',
                        who={'host': 'studio', 'model': STUDIO_MODEL},
                        library=ctx['library'],
                    )
                    return self.send_json(HTTPStatus.OK, {'preset': preset})

                # Every production-scoped write must name the production it belongs to (Item A).
                root, _ = self.resolve_production(
                    body=body,
                    allow_legacy_unswitched=(path == '/api/route'),
                )
                if root is None:
                    return

                if path == '/api/route':
                    routes.set_route(root, body.get('mode'), clip=body.get('clip') or None,
                                     owner_note=body.get('note') or 'Switched in Vibe2 Studio',
                                     host='studio', model=STUDIO_MODEL)
                    return self.send_json(HTTPStatus.OK, self.route_state(root))

                if path == '/api/projects/duplicate':
                    dest = _duplicate_production(root, body.get('to_slug'), name=body.get('name'))
                    opened = self.switch_root(dest)
                    return self.send_json(HTTPStatus.OK, {
                        'current': str(opened),
                        'production': build_studio.production_identity(opened),
                        'slug': body['to_slug'],
                        'state': build_studio.collect(opened, library=ctx['library']),
                    })

                if path in ('/api/file', '/api/json'):
                    name = body.get('path')
                    require(isinstance(name, str) and name.strip(), 'path is required')
                    managed = safe(root, name).relative_to(root).as_posix()
                    require(managed not in (slots_import.SLOTS_FILE, slots_import.REQUESTS_FILE, _sound.FILE)
                            and not (managed.startswith('10_takes/') and managed.endswith('/request.json')),
                            'use the slot controls for managed files')

                if path == '/api/file':
                    rel = body.get('path')
                    content = body.get('content')
                    require(isinstance(rel, str) and rel.strip(), 'path is required')
                    require(isinstance(content, str), 'content must be a string')
                    reason = body.get('reason') or 'owner edit in Studio'
                    base_hash = body.get('base_hash')
                    # Finding 5: if editing a traced prompt, route through Sol's trace edit helper
                    # (when available) or compute changed line range so feedback.capture_edit records it.
                    trace_file = safe(root, rel + '.trace.json')
                    edit_fn = getattr(tracing, 'edit', None) or getattr(tracing, 'edit_prompt', None)
                    if trace_file.is_file() and callable(edit_fn):
                        row = edit_fn(root, rel, content, base_hash=base_hash, who=STUDIO_WHO, reason=reason)
                    else:
                        loc = ''
                        if trace_file.is_file():
                            target = changes.working_file(root, rel)
                            if target.is_file():
                                old_text, _ = build_studio.read_text_and_hash(target)
                                loc = _changed_line_path(old_text, content)
                        row = changes.write_file(
                            root, rel, content,
                            base_hash=base_hash,
                            who=STUDIO_WHO,
                            reason=reason,
                            path=loc,
                        )
                    return self.send_json(HTTPStatus.OK, {'change': row, 'hash': row['after']})

                if path == '/api/json':
                    rel = body.get('path')
                    pointer = body.get('pointer')
                    require(isinstance(rel, str) and rel.strip(), 'path is required')
                    require(isinstance(pointer, str) and pointer.startswith('/'), 'JSON pointer is required')
                    require('value' in body, 'value is required')
                    row = changes.set_json(
                        root, rel, pointer, body['value'],
                        base_hash=body.get('base_hash'),
                        who=STUDIO_WHO,
                        reason=body.get('reason') or 'owner edit in Studio',
                    )
                    return self.send_json(HTTPStatus.OK, {'change': row, 'hash': row['after']})

                if path == '/api/settings/impact':
                    kwargs = _settings_kwargs(body)
                    result = preset_settings.impact(root, library=ctx['library'], **kwargs)
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/settings/apply':
                    kwargs = _settings_kwargs(body)
                    result = preset_settings.apply(
                        root,
                        choice=body.get('choice'),
                        owner_note=body.get('owner_note') or 'Studio popup',
                        host=_approval_host(),
                        model=STUDIO_MODEL,
                        library=ctx['library'],
                        **kwargs,
                    )
                    if not result.get('cancelled') and _safe_regular_file(root, 'state.json') is not None:
                        build_studio.build(root, library=ctx['library'])
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/stale/dismiss':
                    step = body.get('step')
                    require(isinstance(step, str) and step.strip(), 'step is required')
                    result = preset_settings.stale_dismiss(
                        root, step, body.get('item'),
                        host='studio', model=STUDIO_MODEL,
                        owner_note=body.get('owner_note') or 'Dismissed in Studio',
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/feedback':
                    # Item C: payload can never set trusted_studio, id, time, or leak production metadata.
                    payload = {
                        k: v for k, v in body.items()
                        if k not in ('id', 'time', 'trusted_studio', 'production')
                    }
                    payload['who'] = STUDIO_WHO
                    # Studio never sets Teach on its own; only explicit owner toggle in payload is kept.
                    if 'teach' not in payload:
                        payload['teach'] = {'on': False}
                    elif isinstance(payload['teach'], dict) and payload['teach'].get('on'):
                        payload['teach'] = {
                            'on': True,
                            'target': _parse_teach_target(payload['teach'].get('target')),
                        }
                    else:
                        payload['teach'] = {'on': False}
                    row = feedbacks.add(root, payload, trusted_studio=True)
                    return self.send_json(HTTPStatus.OK, row)

                if path == '/api/feedback/teach':
                    signal_id = body.get('signal')
                    require(isinstance(signal_id, str) and signal_id.strip(), 'signal is required')
                    target_obj = _parse_teach_target(body.get('target'))
                    row = feedbacks.teach(root, signal_id, target_obj, who=STUDIO_WHO, trusted_studio=True)
                    return self.send_json(HTTPStatus.OK, row)

                if path == '/api/learning/decide':
                    prop = body.get('proposal')
                    dec = body.get('decision')
                    require(isinstance(prop, str) and prop.strip(), 'proposal is required')
                    require(isinstance(dec, str) and dec.strip(), 'decision is required')
                    prop_path = (safe(root, f'feedback/proposals/{prop}/proposal.json')
                                 if re.fullmatch(r'PRP-[0-9]{3}', prop)
                                 else safe(root, prop))
                    row = learning.decide(
                        prop_path, dec,
                        owner_note=body.get('owner_note') or 'Studio',
                        host='studio', model=STUDIO_MODEL,
                        library=ctx['library'],
                    )
                    return self.send_json(HTTPStatus.OK, row)

                if path == '/api/approve':
                    step = body.get('step')
                    files = body.get('files')
                    owner_note = body.get('owner_note')
                    require(isinstance(step, str) and step in approvals.STEPS, 'valid step is required')
                    require(isinstance(files, list) and files and all(isinstance(f, str) for f in files),
                            'files list is required')
                    require(isinstance(owner_note, str) and owner_note.strip(), 'owner_note is required')
                    item = body.get('item') or None
                    approvals.scope(step, item)
                    expect_prior = body.get('expect_prior')
                    if expect_prior is not None:
                        require(isinstance(expect_prior, str) and re.fullmatch(r'[0-9]{3}', expect_prior),
                                'invalid expect_prior')
                    else:
                        expect_prior = approvals.prior_from_state(root, step, item)
                    ns = argparse.Namespace(
                        command='approve', step=step, item=item, files=files,
                        owner_note=owner_note.strip(), host=_approval_host(), model=STUDIO_MODEL,
                    )
                    with approvals.lock(root):
                        rows = records(root, 'approvals')
                        jobs = records(root, 'jobs')
                        approvals.refresh_selections(root, rows)
                        result = approvals.decision(root, ns, rows, jobs, expect_prior)
                    fb_row = None
                    feedback_line = (body.get('feedback_line') or '').strip()
                    if feedback_line:
                        fb_row = feedbacks.add(root, {
                            'kind': 'approve_note',
                            'who': STUDIO_WHO,
                            'item': {'type': 'step', 'id': item or step, 'step': step},
                            'note': feedback_line,
                            'what': [],
                            'teach': {'on': False},
                        })
                    return self.send_json(HTTPStatus.OK, {'approval': result, 'feedback': fb_row})

                if path == '/api/slots/insert':
                    after = body.get('after')
                    count = body.get('count', 1)
                    result = slots_import.insert_slots(
                        root, after=after, count=count,
                        who=STUDIO_WHO, host=_approval_host(), model=STUDIO_MODEL,
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/slots/remove':
                    result = slots_import.remove_slot(
                        root, body.get('slot'),
                        who=STUDIO_WHO, host=_approval_host(), model=STUDIO_MODEL,
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/undo':
                    action, item = body.get('action'), body.get('item')
                    if action == 'restore':
                        _undo.restore(root, item)
                    elif action == 'reject':
                        _undo.discard(root, item, body.get('reason'))
                    elif action == 'retire':
                        _undo.retire(root, item, body.get('reason'))
                    else:
                        raise Refusal('unknown Bin action')
                    return self.send_json(HTTPStatus.OK, {'item': item})

                if path == '/api/sound/update':
                    _sound.update(root, body)
                    return self.send_json(HTTPStatus.OK, {'hash': _sound.hash_now(root)})

                if path == '/api/sequence/format':
                    with approvals.lock(root), changes.locked(root):
                        doc = slots_import.read_slots(root)
                        require(doc is not None, 'this sequence follows its shot board')
                        for name, maximum in [('width', 8192), ('height', 8192), ('fps', 120)]:
                            value = body.get(name)
                            require(type(value) is int and 1 <= value <= maximum, f'invalid {name}')
                            require(name == 'fps' or value >= 2 and value % 2 == 0, 'use even dimensions')
                            doc[name] = value
                        _undo.write_order(root, doc, 'format before edit')
                        slots_import._reopen_step07_if_approved(root, reason='Changed sequence format', locked=True)
                    return self.send_json(HTTPStatus.OK, {'format': {k: doc[k] for k in ('width', 'height', 'fps')}})

                if path == '/api/slots/image':
                    result = slots_import.add_image_slot(
                        root, body.get('slot'), role=body.get('role') or 'first_frame',
                        who=STUDIO_WHO,
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/slots/fill':
                    result = slots_import.fill_slot(
                        root, body.get('slot'), body.get('path'), base_hash=body.get('base_hash'),
                        image_id=body.get('image') or None,
                        who=STUDIO_WHO,
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/slots/prompt':
                    result = slots_import.request_prompt(
                        root, body.get('slot'), body.get('kind'),
                        image_id=body.get('image') or None,
                        who=STUDIO_WHO, host=_approval_host(), model=STUDIO_MODEL,
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/slots/approve':
                    result = slots_import.approve_slot_or_edit(
                        root,
                        slot_id=body.get('slot') or None, base_hash=body.get('base_hash'),
                        edit_id=body.get('edit') or None,
                        take=body.get('take'),
                        owner_note=body.get('owner_note'),
                        host=_approval_host(), model=STUDIO_MODEL,
                    )
                    return self.send_json(HTTPStatus.OK, result)

                if path == '/api/edits/add':
                    result = slots_import.add_edit(
                        root, body.get('path'), body.get('covers'), body.get('label') or '',
                        who=STUDIO_WHO,
                    )
                    return self.send_json(HTTPStatus.OK, result)

            except changes.Conflict as error:
                rel = body.get('path', '')
                who, when = _last_change_for(root, rel)
                return self.send_json(HTTPStatus.CONFLICT, {
                    'error': str(error),
                    'current_hash': error.current_hash,
                    'base_hash': error.base_hash,
                    'who': who,
                    'when': when,
                })
            except (Refusal, ValueError, KeyError, UnicodeError) as error:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
            except OSError as error:
                return self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': str(error)})

    return Handler


def _settings_kwargs(body):
    if body.get('upgrade'):
        return {'upgrade': True}
    if 'scene' in body and body['scene'] is not None:
        mix = body.get('mix')
        if isinstance(mix, str):
            mix = preset_settings.parse_mix(mix)
        require(isinstance(mix, dict) and mix, 'mix object is required')
        return {
            'scene': body['scene'],
            'mix': {str(k): int(v) for k, v in mix.items()},
            'lead_tie_break': body.get('lead_tie_break'),
        }
    kind = body.get('kind')
    to = body.get('to')
    require(isinstance(kind, str) and isinstance(to, str) and to.strip(), 'kind and to are required')
    return {'kind': kind, 'to': to.strip()}


def serve(root, port, *, recent_path=None, library=None, poll_interval=1.0):
    stop_event = threading.Event()
    # Bind first, so --port 0 gets a free port and the handler accepts that real port.
    server = ThreadingHTTPServer(('127.0.0.1', port), SimpleHTTPRequestHandler, bind_and_activate=True)
    port = server.server_address[1]
    server.RequestHandlerClass = handler_for(root, port, recent_path=recent_path, library=library,
                                             poll_interval=poll_interval, stop_event=stop_event)
    server._vibe2_stop = stop_event
    original_shutdown = server.shutdown

    def shutdown_with_sse():
        stop_event.set()
        original_shutdown()

    server.shutdown = shutdown_with_sse
    return server


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument('production', type=Path, nargs='?')
    cli.add_argument('--port', type=int, default=8765, help='0 picks a free port')
    cli.add_argument('--open', action='store_true', help='open the Studio in the browser')
    args = cli.parse_args()
    root = args.production.resolve() if args.production else None
    if root and not _is_production(root):
        print(json.dumps({'error': 'not a Vibe2 production', 'exit_code': 2}))
        return 2
    if root:
        save_recent(root)
    if root and _safe_regular_file(root, 'state.json') is not None:
        try:
            # state.json is derived from the logs: rebuild it first, so a damaged one heals.
            with approvals.lock(root):
                rows = records(root, 'approvals')
                approvals.refresh_selections(root, rows)
                approvals.rebuild(root, rows, records(root, 'jobs'))
            build_studio.build(root)
        except (Refusal, OSError, ValueError) as error:
            print(f'Vibe2 Studio cannot open {root.name}: {error}', file=sys.stderr)
            print(json.dumps({'error': str(error), 'exit_code': 2}))
            return 2
    try:
        server = serve(root, args.port)
    except OSError as error:
        print(json.dumps({'error': f'port {args.port} is not free ({error.strerror}); try --port 0',
                          'exit_code': 2}))
        return 2
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    print(f'Vibe2 Studio: {url}   (Ctrl+C to stop)', flush=True)
    if args.open:
        import webbrowser
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server._vibe2_stop.set()
        server.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())

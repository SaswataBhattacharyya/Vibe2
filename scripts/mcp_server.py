"""Optional stdio MCP server for Vibe2 (Python standard library only).

Implements Model Context Protocol (MCP) over newline-delimited stdio JSON-RPC 2.0.
Negotiates protocol versions: 2025-11-25 (default), 2025-06-18, 2025-03-26, 2024-11-05.
Supported methods: initialize, notifications/initialized, ping, tools/list, tools/call,
and server-initiated elicitation/create (Form Mode) for owner-gated actions.

    python3 scripts/mcp_server.py [--productions <folder>]

Thin wrapper over the existing Vibe2 scripts: every tool calls the same functions the
CLIs call so rules, locks, refusals, and logs stay in one place. No tool starts image,
audio, video, or GPU generation, runs Blender, or deletes files.
"""
import argparse
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

sys.dont_write_bytecode = True

import _changes as changes
import _config as config
from _production import DELIVERABLES, STEPS, approvals as active_approvals, digest, existing, records, safe
from _schema import Refusal, SCHEMAS, _check, parse_json, require
import approve as approvals
import audio_post
import clips
import cue_sheet
import edit
import feedback as feedbacks
import learn as learning
import new_production
import route as routes
import settings as preset_settings
import takes
import timing
import trace as tracing

SERVER_NAME = 'vibe2'
SERVER_VERSION = '1.0.0'
SUPPORTED_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
RECENT_DEFAULT = Path.home() / '.config' / 'vibe2' / 'recent.json'

AGENT_HOSTS = tuple(
    h for h in parse_json((SCHEMAS / 'approval_line.schema.json').read_text(encoding='utf-8'))['$defs']['host']['enum']
    if h != 'studio'
)

OWNER_NOTE_DESC = (
    "The owner's own words from the chat, quoted verbatim (required when the client does not "
    "support MCP elicitation). An agent must NEVER invent or write these words itself."
)


def _safe_regular(root, rel):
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
    for name, marker in (('project.json', 'preset_format'), ('state.json', 'steps')):
        file = _safe_regular(resolved, name)
        if file:
            try:
                data = parse_json(file.read_text(encoding='utf-8'))
                if isinstance(data, dict) and marker in data:
                    return True
            except (OSError, ValueError):
                continue
    return False


def _production_summary(path):
    resolved = Path(path).resolve()
    name, slug, next_step = resolved.name, resolved.name, None
    pfile = _safe_regular(resolved, 'project.json')
    if pfile is not None:
        try:
            doc = parse_json(pfile.read_text(encoding='utf-8'))
            name = doc.get('name') or name
            slug = doc.get('slug') or slug
        except (OSError, ValueError):
            pass
    sfile = _safe_regular(resolved, 'state.json')
    if sfile is not None:
        try:
            sdoc = parse_json(sfile.read_text(encoding='utf-8'))
            next_step = sdoc.get('next_step')
        except (OSError, ValueError):
            pass
    return {'path': str(resolved), 'name': name, 'slug': slug, 'next_step': next_step}


def _default_productions_root():
    try:
        return Path(config.load_config()['productions_root']).resolve()
    except (Refusal, OSError, ValueError, KeyError):
        return None


def _require_identity(args):
    host = args.get('host')
    model = args.get('model')
    require(isinstance(host, str) and host.strip(), 'host is required')
    host = host.strip()
    changes.require_agent_host(host)
    require(host in AGENT_HOSTS, f'unknown agent host: {host} (expected one of {", ".join(AGENT_HOSTS)})')
    require(isinstance(model, str) and model.strip(), 'model must not be empty')
    return host, model.strip()


def _tag_note(words, source):
    return f'{words.strip()} [via: mcp, source: {source}]'


def _identity_props():
    return {
        'host': {'type': 'string', 'enum': list(AGENT_HOSTS), 'description': 'Agent host name (never studio).'},
        'model': {'type': 'string', 'description': 'Non-empty model name.'},
    }


TOOLS = [
    {
        'name': 'vibe2_productions',
        'description': 'List recent Vibe2 productions and productions found in the configured productions folder.',
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    },
    {
        'name': 'vibe2_new_production',
        'description': 'Create a new Vibe2 production folder using new_production.create.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'slug': {'type': 'string', 'description': 'Lowercase words joined by hyphens.'},
                'path': {'type': 'string', 'description': 'Optional target folder path.'},
                'name': {'type': 'string', 'description': 'Optional human-readable title.'},
                'presets': {'type': 'object', 'description': 'Optional preset pins (type, genre, style, look).'},
                'example': {'type': 'string', 'description': 'Optional example slug to seed from.'},
                'steps': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Steps to seed when example is set.'},
            },
            'required': ['slug'],
        },
    },
    {
        'name': 'vibe2_status',
        'description': 'Rebuild state.json via approve.rebuild and return production status, next step, open question, empty slots, stale items, and pending jobs.',
        'inputSchema': {
            'type': 'object',
            'properties': {'production': {'type': 'string', 'description': 'Production path or slug.'}},
            'required': ['production'],
        },
    },
    {
        'name': 'vibe2_read',
        'description': 'Read a production-relative file once, returning its UTF-8 text, sha256 hash (for vibe2_write), and optionally pending changes via changes peek.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'path': {'type': 'string', 'description': 'Production-relative file path.'},
                'reader': {'type': 'string', 'description': 'Optional reader host to peek unread changes.'},
            },
            'required': ['production', 'path'],
        },
    },
    {
        'name': 'vibe2_write',
        'description': 'Write a step draft or JSON pointer with optimistic hash locking. Use the dedicated tools for settings, route, feedback and approvals.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'path': {'type': 'string', 'description': 'Production-relative working file path.'},
                'content': {'type': 'string', 'description': 'Full text content (when pointer is not set).'},
                'pointer': {'type': 'string', 'description': 'Optional JSON Pointer (e.g. /shots/0/intended_frames).'},
                'value': {'description': 'JSON value to set when pointer is provided.'},
                'base_hash': {'type': ['string', 'null'], 'description': 'sha256:... hash from vibe2_read, or null for a new file.'},
                'reason': {'type': 'string', 'description': 'Plain-language reason for the edit.'},
                **_identity_props(),
            },
            'required': ['production', 'path', 'base_hash', 'reason', 'host', 'model'],
        },
    },
    {
        'name': 'vibe2_changes',
        'description': 'Read change log entries since the reader cursor (advances cursor unless peek=true).',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'reader': {'type': 'string', 'description': 'Reader identifier (e.g. host name).'},
                'peek': {'type': 'boolean', 'default': False},
            },
            'required': ['production', 'reader'],
        },
    },
    {
        'name': 'vibe2_route_show',
        'description': 'Show how clips are routed (blender vs direct_h3).',
        'inputSchema': {
            'type': 'object',
            'properties': {'production': {'type': 'string'}},
            'required': ['production'],
        },
    },
    {
        'name': 'vibe2_route_set',
        'description': 'Owner-gated: change the clip route (blender or direct_h3). Uses MCP elicitation when supported; otherwise requires owner_note quoted verbatim from the owner.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'mode': {'type': 'string', 'enum': list(routes.ROUTES)},
                'clip': {'type': ['string', 'null'], 'description': 'Optional clip ID (e.g. C01); omit for production default.'},
                'owner_note': {'type': 'string', 'description': OWNER_NOTE_DESC},
                **_identity_props(),
            },
            'required': ['production', 'mode', 'host', 'model'],
        },
    },
    {
        'name': 'vibe2_settings',
        'description': (
            'Inspect or change library presets and scene genre mixes. Read-only actions: list, show, impact, stale. '
            'Owner-gated actions: apply, pin, fork, recover, stale_dismiss (use elicitation when supported, otherwise require owner_note quoted verbatim from the owner).'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'action': {
                    'type': 'string',
                    'enum': ['list', 'show', 'impact', 'stale', 'apply', 'pin', 'fork', 'recover', 'stale_dismiss'],
                },
                'kind': {'type': 'string'},
                'spec': {'type': 'string'},
                'resolved': {'type': 'boolean'},
                'to': {'type': 'string'},
                'scene': {'type': 'string'},
                'mix': {'type': 'object'},
                'lead_tie_break': {'type': ['string', 'null']},
                'upgrade': {'type': 'boolean'},
                'choice': {'type': 'string'},
                'from_spec': {'type': 'string'},
                'name': {'type': 'string'},
                'intent': {'type': 'string'},
                'step': {'type': 'string'},
                'item': {'type': ['string', 'null']},
                'owner_note': {'type': 'string', 'description': OWNER_NOTE_DESC},
                **_identity_props(),
            },
            'required': ['production', 'action'],
        },
    },
    {
        'name': 'vibe2_trace',
        'description': 'Build, explain, cite, or register untraced prompts via trace.py.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'action': {'type': 'string', 'enum': ['build', 'explain', 'cites', 'untraced']},
                'src': {'type': 'string'},
                'out': {'type': 'string'},
                'target': {'type': 'string'},
                'prompt': {'type': 'string'},
                'line': {'type': 'integer'},
                'prefix': {'type': 'string'},
                **_identity_props(),
            },
            'required': ['production', 'action'],
        },
    },
    {
        'name': 'vibe2_feedback_add',
        'description': 'Record a feedback signal via feedback.add. Teach stays off unless owner-gated.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'item': {'type': 'object', 'description': '{type, id, step}'},
                'verdict': {'type': 'string', 'enum': ['good', 'needs_change', 'wrong']},
                'what': {'type': 'array', 'items': {'type': 'string'}},
                'note': {'type': 'string'},
                'kind': {'type': 'string', 'default': 'feedback'},
                'teach': {'type': 'object', 'description': 'Optional {on, target}. Turning Teach on is owner-gated.'},
                'owner_note': {'type': 'string', 'description': OWNER_NOTE_DESC},
                **_identity_props(),
            },
            'required': ['production', 'item', 'what', 'host', 'model'],
        },
    },
    {
        'name': 'vibe2_teach',
        'description': 'Owner-gated: turn Teach on or off for a feedback signal via feedback.teach. Uses elicitation when supported, otherwise requires owner_note quoted verbatim from the owner.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'signal': {'type': 'string', 'description': 'Signal ID, e.g. F0001.'},
                'target': {'type': ['string', 'null'], 'description': 'Target preset (kind:id) or null to turn Teach off.'},
                'owner_note': {'type': 'string', 'description': OWNER_NOTE_DESC},
                **_identity_props(),
            },
            'required': ['production', 'signal', 'host', 'model'],
        },
    },
    {
        'name': 'vibe2_learn',
        'description': 'Manage learning proposals (pending, draft, fixture, decide). decide is owner-gated.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'action': {'type': 'string', 'enum': ['pending', 'draft', 'fixture', 'decide']},
                'target': {'type': 'string', 'description': 'kind:id for draft.'},
                'signals': {'type': 'array', 'items': {'type': 'string'}},
                'bump': {'type': 'string', 'enum': ['patch', 'minor', 'major']},
                'changes': {'type': 'array', 'items': {'type': 'object'}},
                'project_only_hint': {'type': 'boolean'},
                'proposal': {'type': 'string', 'description': 'Proposal ID (PRP-001) or relative path.'},
                'old': {'type': 'string', 'description': 'Old fixture folder (production-relative).'},
                'new': {'type': 'string', 'description': 'New fixture folder (production-relative).'},
                'notes': {'type': 'string'},
                'decision': {'type': 'string', 'enum': ['approve', 'reject', 'project-only']},
                'owner_note': {'type': 'string', 'description': OWNER_NOTE_DESC},
                **_identity_props(),
            },
            'required': ['production', 'action'],
        },
    },
    {
        'name': 'vibe2_ask',
        'description': 'Record an open question for the owner in log/approvals.jsonl via approve.ask.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'step': {'type': 'string'},
                'question': {'type': 'string'},
                **_identity_props(),
            },
            'required': ['production', 'step', 'question', 'host', 'model'],
        },
    },
    {
        'name': 'vibe2_job',
        'description': 'Record a generation job that the owner started (never starts any job or generation itself).',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'item': {'type': 'string'},
                'provider': {'type': 'string'},
                'job_id': {'type': 'string'},
                'status': {'type': 'string'},
                'request': {'type': ['string', 'null']},
                'seed': {'type': ['integer', 'null']},
            },
            'required': ['production', 'item', 'provider', 'job_id', 'status'],
        },
    },
    {
        'name': 'vibe2_takes',
        'description': (
            'Manage takes, clip plans, timing draft, cue sheet export, and edit/audio assembly '
            '(list, file, clips_plan, clips_draft_direct, clips_draft_refs, timing_draft, '
            'cue_sheet_export, edit_assemble, audio_post_mix). Never starts generation or Blender.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'action': {
                    'type': 'string',
                    'enum': [
                        'list', 'file', 'clips_plan', 'clips_draft_direct', 'clips_draft_refs',
                        'timing_draft', 'cue_sheet_export', 'edit_assemble', 'audio_post_mix',
                    ],
                },
                'clip': {'type': 'string'},
                'video': {'type': 'string'},
                'seed': {'type': ['integer', 'null']},
                'job_id': {'type': ['string', 'null']},
                'write': {'type': 'boolean', 'default': False},
                'variant': {'type': 'string', 'default': 'gray'},
                'overrides': {'type': 'object'},
                'partial': {'type': 'boolean', 'default': False},
                'cut': {'type': ['string', 'null']},
                'out': {'type': ['string', 'null']},
                'preview': {'type': 'boolean', 'default': True},
            },
            'required': ['production', 'action'],
        },
    },
    {
        'name': 'vibe2_approve',
        'description': (
            'Owner-gated: record an owner approval decision (approve, select, reject, reopen) via approve.py. '
            'Uses MCP elicitation when supported; otherwise requires owner_note quoted verbatim from the owner.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'production': {'type': 'string'},
                'action': {'type': 'string', 'enum': ['approve', 'select', 'reject', 'reopen']},
                'step': {'type': 'string'},
                'item': {'type': ['string', 'null']},
                'files': {'type': 'array', 'items': {'type': 'string'}},
                'sheet': {'type': 'string'},
                'file': {'type': 'string'},
                'reason': {'type': 'string'},
                'expect_prior': {'type': ['string', 'null']},
                'owner_note': {'type': 'string', 'description': OWNER_NOTE_DESC},
                **_identity_props(),
            },
            'required': ['production', 'action', 'host', 'model'],
        },
    },
]


SCHEMA_BY_TOOL = {tool['name']: tool['inputSchema'] for tool in TOOLS}
WORKING_FOLDERS = {folder for folders in STEPS.values() for folder in folders}


def _draft(root, rel, *, prompt=False):
    """Generic writes cannot substitute for a decision, a renderer, or an audit writer."""
    path = changes.working_file(root, rel)
    name = path.relative_to(root)
    require(len(name.parts) >= 2 and name.parts[0] in WORKING_FOLDERS
            and name.as_posix() != routes.FILE
            and name.as_posix() not in DELIVERABLES
            and not (name.parts[0] == '10_takes' and set(takes.STATES).intersection(name.parts))
            and name.name not in {'selected.json', 'project.json', 'state.json', 'request.json'}
            and not name.name.endswith('.trace.json')
            and name.suffix in {'.md', '.txt', '.json', '.csv', '.srt', '.vtt'},
            f'protected or non-draft path: {rel}')
    if prompt:
        require(name.name in ('prompt.md', 'prompt.txt') or name.name.endswith(
            ('.prompt.txt', '.prompt.md')), 'trace output must be a working prompt')
    return name.as_posix()


def _proposal(root, value):
    if re.fullmatch(r'PRP-[0-9]{3}', value):
        value = f'feedback/proposals/{value}/proposal.json'
    path = safe(root, value)
    require(re.fullmatch(r'feedback/proposals/PRP-[0-9]{3}(/proposal.json)?',
                         path.relative_to(root).as_posix()), 'invalid proposal path')
    return path


def _reviewed(root, ns):
    """Bind the human response to the files and decisions present when the form opened."""
    names = ['log/approvals.jsonl', 'project.json', routes.FILE, routes.LEGACY, edit.EDIT]
    if ns.command == 'approve':
        names.extend(ns.files)
        names.extend(name + '.trace.json' for name in ns.files)
    elif ns.command == 'select':
        names.append(ns.file)
    elif ns.command == 'reject':
        names.extend(approvals.reject(root, ns))
    return {str(name): changes.current_hash(root, name) for name in names}


class MCPServer:
    def __init__(self, stdin, stdout, *, productions_root=None, recent_path=None, library=None):
        self.stdin = stdin
        self.stdout = stdout
        self.productions_root = (
            Path(productions_root).expanduser().resolve()
            if productions_root is not None
            else _default_productions_root()
        )
        self.recent_path = Path(recent_path) if recent_path is not None else RECENT_DEFAULT
        self.library = Path(library).resolve() if library is not None else None
        self.client_elicitation = False
        self.protocol_version = SUPPORTED_VERSIONS[0]
        self.initialized = False
        self.call_id = None

    def send(self, message):
        self.stdout.write(json.dumps(message, ensure_ascii=False, separators=(',', ':')) + '\n')
        self.stdout.flush()

    def send_result(self, req_id, result):
        self.send({'jsonrpc': '2.0', 'id': req_id, 'result': result})

    def send_error(self, req_id, code, message, data=None):
        err = {'code': code, 'message': message}
        if data is not None:
            err['data'] = data
        self.send({'jsonrpc': '2.0', 'id': req_id, 'error': err})

    def resolve_production(self, value, *, must_exist=True):
        require(isinstance(value, str) and value.strip(), 'production is required')
        text = value.strip()
        if (self.productions_root is not None
                and re.fullmatch(new_production.SLUG, text)
                and (self.productions_root / text).is_dir()):
            root = safe(self.productions_root, text)
        else:
            root = Path(text).expanduser().resolve()
        if must_exist:
            require(not any(_is_production(parent) for parent in root.parents),
                    'nested production path is not allowed')
            require(_is_production(root), f'not a Vibe2 production: {value}')
        return root

    def elicit_or_require_owner_note(self, summary, args):
        """Spec §3 owner gate: ask via MCP elicitation when supported, else require quoted owner_note."""
        if self.client_elicitation:
            req_id = 'vibe2-elicit-' + uuid4().hex
            self.send({
                'jsonrpc': '2.0',
                'id': req_id,
                'method': 'elicitation/create',
                'params': {
                    'mode': 'form',
                    'message': summary,
                    'requestedSchema': {
                        'type': 'object',
                        'properties': {
                            'owner_words': {
                                'type': 'string',
                                'title': "Owner's words",
                                'description': 'Type your confirmation or instruction in your own words.',
                            },
                        },
                        'required': ['owner_words'],
                    },
                },
            })
            while True:
                raw = self.stdin.readline()
                if not raw:
                    raise Refusal('elicitation failed: client closed connection before responding')
                line = raw.strip()
                if not line:
                    continue
                try:
                    msg = parse_json(line)
                except (ValueError, RecursionError):
                    self.send_error(None, -32700, 'Parse error')
                    continue
                if not isinstance(msg, dict):
                    self.send_error(None, -32600, 'Invalid Request')
                    continue
                if msg.get('id') == req_id:
                    require(msg.get('jsonrpc') == '2.0' and 'method' not in msg and
                            ('result' in msg) != ('error' in msg), 'invalid elicitation response')
                    if 'error' in msg:
                        detail = msg['error'].get('message', str(msg['error'])) if isinstance(msg['error'], dict) else str(msg['error'])
                        raise Refusal(f'elicitation declined or failed: {detail}')
                    res = msg.get('result') or {}
                    require(isinstance(res, dict), 'invalid elicitation result')
                    action = res.get('action')
                    require(action == 'accept', f'owner gate refused: client returned action={action!r}')
                    content = res.get('content') or {}
                    words = content.get('owner_words') if isinstance(content, dict) else None
                    require(isinstance(words, str) and words.strip(),
                            'owner gate refused: owner_words must not be empty')
                    return _tag_note(words, 'elicitation')
                if msg.get('method') == 'notifications/cancelled' and isinstance(msg.get('params'), dict):
                    require(msg['params'].get('requestId') != self.call_id, 'owner request cancelled')
                elif msg.get('method') == 'ping' and 'id' in msg:
                    self.send_result(msg['id'], {})
                elif 'method' in msg and 'id' in msg:
                    self.send_error(msg['id'], -32000, 'Owner confirmation pending, retry after it finishes')
        raw_note = args.get('owner_note')
        require(isinstance(raw_note, str) and raw_note.strip(),
                'owner_note is required (the owner’s own words from chat, quoted verbatim)')
        return _tag_note(raw_note, 'owner_note')

    # ---------- Tool implementations ----------

    def _tool_productions(self, _args):
        candidates = []
        if self.recent_path.is_file() and not self.recent_path.is_symlink():
            try:
                raw = parse_json(self.recent_path.read_text(encoding='utf-8'))
                if isinstance(raw, list):
                    candidates.extend(str(p) for p in raw if isinstance(p, str))
                elif isinstance(raw, dict) and isinstance(raw.get('paths'), list):
                    candidates.extend(str(p) for p in raw['paths'] if isinstance(p, str))
            except (OSError, ValueError):
                pass
        if self.productions_root is not None and self.productions_root.is_dir():
            for child in sorted(self.productions_root.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    candidates.append(str(child))
        seen = set()
        items = []
        for item in candidates:
            resolved = str(Path(item).expanduser().resolve())
            if resolved in seen:
                continue
            p = Path(resolved)
            if _is_production(p):
                seen.add(resolved)
                items.append(_production_summary(p))
        return {'productions': items}

    def _tool_new_production(self, args):
        slug = args.get('slug')
        require(isinstance(slug, str) and slug.strip(), 'slug is required')
        path = args.get('path')
        if path:
            target = Path(path).expanduser().resolve()
        elif self.productions_root is not None:
            target = safe(self.productions_root, slug.strip())
        else:
            target = None
        if target is not None:
            require(not any(_is_production(parent) for parent in target.parents),
                    'cannot create a production inside another production')
        steps = tuple(args.get('steps') or ())
        return new_production.create(
            slug.strip(),
            path=target,
            example=args.get('example') or None,
            steps=steps,
            name=args.get('name') or None,
            presets=args.get('presets') or None,
        )

    def _tool_status(self, args):
        root = self.resolve_production(args.get('production'))
        with approvals.lock(root):
            rows = records(root, 'approvals')
            jobs = records(root, 'jobs')
            approvals.refresh_selections(root, rows)
            approvals.rebuild(root, rows, jobs)
        return parse_json(existing(root, 'state.json').read_text(encoding='utf-8'))

    def _tool_read(self, args):
        root = self.resolve_production(args.get('production'))
        rel = args.get('path')
        require(isinstance(rel, str) and rel.strip(), 'path is required')
        target = existing(root, rel.strip())
        raw = target.read_bytes()
        text = raw.decode('utf-8')
        result = {
            'path': target.relative_to(root).as_posix(),
            'content': text,
            'hash': 'sha256:' + digest(raw),
        }
        reader = args.get('reader')
        if isinstance(reader, str) and reader.strip():
            result['pending_changes'] = changes.since(root, reader.strip(), peek=True)
        return result

    def _tool_write(self, args):
        root = self.resolve_production(args.get('production'))
        host, model = _require_identity(args)
        rel = args.get('path')
        reason = args.get('reason')
        require(isinstance(rel, str) and rel.strip(), 'path is required')
        require(isinstance(reason, str) and reason.strip(), 'reason is required')
        who = {'host': host, 'model': model}
        rel = _draft(root, rel.strip())
        tagged_reason = f'{reason.strip()} [via: mcp]'
        base_hash = args.get('base_hash')
        pointer = args.get('pointer')
        if pointer is not None:
            require(isinstance(pointer, str) and pointer.startswith('/'), 'pointer must start with /')
            require('value' in args, 'value is required when pointer is set')
            return changes.set_json(
                root, rel.strip(), pointer, args['value'],
                base_hash=base_hash, who=who, reason=tagged_reason,
            )
        content = args.get('content')
        require(isinstance(content, str), 'content must be a string')
        return changes.write_file(
            root, rel.strip(), content,
            base_hash=base_hash, who=who, reason=tagged_reason,
        )

    def _tool_changes(self, args):
        root = self.resolve_production(args.get('production'))
        reader = args.get('reader')
        require(isinstance(reader, str) and reader.strip(), 'reader is required')
        return {'changes': changes.since(root, reader.strip(), peek=bool(args.get('peek', False)))}

    def _tool_route_show(self, args):
        root = self.resolve_production(args.get('production'))
        return routes.read(root)

    def _tool_route_set(self, args):
        root = self.resolve_production(args.get('production'))
        host, model = _require_identity(args)
        mode = args.get('mode')
        clip = args.get('clip') or None
        scope_text = f'clip {clip}' if clip else 'production default'
        note = self.elicit_or_require_owner_note(
            f'Change route for {scope_text} in {root.name} to {mode}?',
            args,
        )
        return routes.set_route(root, mode, clip=clip, owner_note=note, host=host, model=model)

    def _tool_settings(self, args):
        root = self.resolve_production(args.get('production'))
        action = args.get('action')
        require(isinstance(action, str) and action.strip(), 'action is required')

        if action == 'list':
            return {'presets': preset_settings.list_presets(root, library=self.library)}
        if action == 'show':
            kind, spec = args.get('kind'), args.get('spec')
            require(isinstance(kind, str) and isinstance(spec, str), 'kind and spec are required')
            return preset_settings.show(kind, spec, resolved=bool(args.get('resolved', False)), library=self.library)
        if action == 'stale':
            sfile = _safe_regular(root, 'settings/stale.json')
            return parse_json(sfile.read_text(encoding='utf-8')) if sfile is not None else {'items': []}
        if action == 'impact':
            return preset_settings.impact(root, library=self.library, **_settings_change_kwargs(args))

        # Mutating settings actions are owner-gated (§3)
        host, model = _require_identity(args)
        if action == 'apply':
            kwargs = _settings_change_kwargs(args)
            choice = args.get('choice')
            note = self.elicit_or_require_owner_note(
                f'Apply settings change ({kwargs}, choice={choice}) in {root.name}?',
                args,
            )
            return preset_settings.apply(
                root, choice=choice, owner_note=note, host=host, model=model,
                library=self.library, **kwargs,
            )
        if action == 'pin':
            kind, spec = args.get('kind'), args.get('spec')
            require(isinstance(kind, str) and isinstance(spec, str), 'kind and spec are required')
            self.elicit_or_require_owner_note(f'Pin {kind} {spec} in {root.name}?', args)
            return preset_settings.pin(root, kind, spec, library=self.library)
        if action == 'fork':
            kind, source, name = args.get('kind'), args.get('from_spec'), args.get('name')
            require(isinstance(kind, str) and isinstance(source, str) and isinstance(name, str) and name.strip(),
                    'kind, from_spec, and name are required')
            note = self.elicit_or_require_owner_note(f'Fork preset {kind} {source} as "{name.strip()}"?', args)
            return preset_settings.fork(
                kind, source, name.strip(), args.get('intent') or '',
                who={'host': host, 'model': model, 'owner_note': note}, library=self.library,
            )
        if action == 'recover':
            self.elicit_or_require_owner_note(f'Recover interrupted settings transaction in {root.name}?', args)
            return preset_settings.recover(root)
        if action == 'stale_dismiss':
            step = args.get('step')
            require(isinstance(step, str) and step.strip(), 'step is required')
            item = args.get('item') or None
            note = self.elicit_or_require_owner_note(f'Dismiss stale marker for step {step} ({item or "all"})?', args)
            return preset_settings.stale_dismiss(root, step, item, host=host, model=model, owner_note=note)
        raise Refusal(f'unknown settings action: {action}')

    def _tool_trace(self, args):
        root = self.resolve_production(args.get('production'))
        action = args.get('action')
        if action == 'build':
            host, model = _require_identity(args)
            src, out, target = args.get('src'), args.get('out'), args.get('target')
            require(isinstance(src, str) and isinstance(out, str) and isinstance(target, str),
                    'src, out, and target are required')
            out = _draft(root, out, prompt=True)
            return tracing.build(root, src, out, target, who={'host': host, 'model': model})
        if action == 'untraced':
            host, model = _require_identity(args)
            prompt = args.get('prompt')
            require(isinstance(prompt, str) and prompt.strip(), 'prompt is required')
            prompt = _draft(root, prompt, prompt=True)
            return tracing.untraced(root, prompt, target=args.get('target') or None,
                                    who={'host': host, 'model': model})
        if action == 'explain':
            prompt, line = args.get('prompt'), args.get('line')
            require(isinstance(prompt, str) and isinstance(line, int), 'prompt and integer line are required')
            return tracing.explain(safe(root, prompt), line)
        if action == 'cites':
            prefix = args.get('prefix')
            require(isinstance(prefix, str) and prefix.strip(), 'prefix is required')
            return {'citations': tracing.cites(root, prefix)}
        raise Refusal(f'unknown trace action: {action}')

    def _tool_feedback_add(self, args):
        root = self.resolve_production(args.get('production'))
        host, model = _require_identity(args)
        who = {'host': host, 'model': model}
        teach = args.get('teach')
        if isinstance(teach, dict) and teach.get('on'):
            raw_target = teach.get('target')
            tgt = (feedbacks.target(raw_target) if isinstance(raw_target, str)
                   else feedbacks.target(f"{raw_target['kind']}:{raw_target['id']}")
                   if isinstance(raw_target, dict) and 'kind' in raw_target and 'id' in raw_target
                   else None)
            require(tgt is not None, 'Teach requires a valid target (kind:id)')
            note = self.elicit_or_require_owner_note(
                f'Turn Teach ON for {args.get("item")} feedback {args.get("note", "")!r} targeting {tgt["kind"]}:{tgt["id"]} in {root.name}?',
                args,
            )
            who['owner_note'] = note
            teach_obj = {'on': True, 'target': tgt}
        else:
            teach_obj = {'on': False}
        payload = {
            'kind': args.get('kind') or 'feedback',
            'who': who,
            'item': args.get('item'),
            'what': args.get('what') or [],
            'note': args.get('note') or '',
            'teach': teach_obj,
        }
        if args.get('verdict'):
            payload['verdict'] = args['verdict']
        return feedbacks.add(root, payload, trusted_studio=False)

    def _tool_teach(self, args):
        root = self.resolve_production(args.get('production'))
        host, model = _require_identity(args)
        signal_id = args.get('signal')
        require(isinstance(signal_id, str) and signal_id.strip(), 'signal is required')
        raw_target = args.get('target')
        target_obj = None
        if raw_target is not None and raw_target != '' and raw_target != 'off':
            if isinstance(raw_target, str):
                target_obj = feedbacks.target(raw_target)
            elif isinstance(raw_target, dict) and 'kind' in raw_target and 'id' in raw_target:
                target_obj = feedbacks.target(f"{raw_target['kind']}:{raw_target['id']}")
            else:
                raise Refusal('invalid Teach target')
        summary = (f'Turn Teach ON for signal {signal_id} → {target_obj["kind"]}:{target_obj["id"]}?'
                   if target_obj else f'Turn Teach OFF for signal {signal_id}?')
        note = self.elicit_or_require_owner_note(f'{root}: {summary}', args)
        who = {'host': host, 'model': model, 'owner_note': note}
        return feedbacks.teach(root, signal_id.strip(), target_obj, who=who, trusted_studio=False)

    def _tool_learn(self, args):
        root = self.resolve_production(args.get('production'))
        action = args.get('action')
        if action == 'pending':
            return {'pending': learning.pending(root)}
        if action == 'draft':
            host, model = _require_identity(args)
            raw_target = args.get('target')
            require(isinstance(raw_target, str) and raw_target.strip(), 'target (kind:id) is required')
            selection = feedbacks.target(raw_target.strip())
            signals = args.get('signals') or []
            bump = args.get('bump')
            change_list = args.get('changes') or []
            require(isinstance(signals, list) and signals, 'signals list is required')
            require(isinstance(bump, str), 'bump is required')
            require(isinstance(change_list, list) and change_list, 'changes list is required')
            return learning.draft(
                root, selection, signals, bump, change_list,
                who={'host': host, 'model': model},
                library=self.library,
                project_only_hint=bool(args.get('project_only_hint', False)),
            )
        if action == 'fixture':
            prop = args.get('proposal')
            old_dir, new_dir = args.get('old'), args.get('new')
            require(isinstance(prop, str) and isinstance(old_dir, str) and isinstance(new_dir, str),
                    'proposal, old, and new are required')
            prop_path = _proposal(root, prop)
            return learning.fixture(prop_path, safe(root, old_dir), safe(root, new_dir),
                                    notes=args.get('notes') or '')
        if action == 'decide':
            host, model = _require_identity(args)
            prop = args.get('proposal')
            dec = args.get('decision')
            require(isinstance(prop, str) and prop.strip(), 'proposal is required')
            require(isinstance(dec, str) and dec.strip(), 'decision is required')
            prop_path = _proposal(root, prop)
            note = self.elicit_or_require_owner_note(
                f'Decide learning proposal {prop} as "{dec}" in {root.name}?',
                args,
            )
            return learning.decide(prop_path, dec, owner_note=note, host=host, model=model, library=self.library)
        raise Refusal(f'unknown learn action: {action}')

    def _tool_ask(self, args):
        root = self.resolve_production(args.get('production'))
        host, model = _require_identity(args)
        step = args.get('step')
        question = args.get('question')
        require(isinstance(step, str) and step in approvals.STEPS, 'valid step is required')
        require(isinstance(question, str) and question.strip(), 'question must not be empty')
        ns = argparse.Namespace(step=step, question=question.strip(), host=host, model=model)
        with approvals.lock(root):
            rows = records(root, 'approvals')
            jobs = records(root, 'jobs')
            approvals.refresh_selections(root, rows)
            return approvals.ask(root, ns, rows, jobs)

    def _tool_job(self, args):
        root = self.resolve_production(args.get('production'))
        for field in ('item', 'provider', 'job_id', 'status'):
            require(isinstance(args.get(field), str) and args[field].strip(), f'{field} is required')
        ns = argparse.Namespace(
            item=args['item'].strip(),
            provider=args['provider'].strip(),
            job_id=args['job_id'].strip(),
            status=args['status'].strip(),
            request=args.get('request') or None,
            seed=args.get('seed'),
        )
        with approvals.lock(root):
            rows = records(root, 'approvals')
            jobs = records(root, 'jobs')
            return approvals.job(root, ns, rows, jobs)

    def _tool_takes(self, args):
        root = self.resolve_production(args.get('production'))
        action = args.get('action')
        if action == 'list':
            return takes.listing(root)
        if action == 'file':
            clip, video = args.get('clip'), args.get('video')
            require(isinstance(clip, str) and isinstance(video, str), 'clip and video are required')
            return takes.file_take(root, clip, existing(root, video), seed=args.get('seed'), job_id=args.get('job_id'))
        if action == 'clips_plan':
            return clips.write_plan(root) if args.get('write') else clips.plan(root)
        if action == 'clips_draft_direct':
            clip = args.get('clip')
            require(isinstance(clip, str) and clip.strip(), 'clip is required')
            return clips.draft_direct(root, clip.strip())
        if action == 'clips_draft_refs':
            clip = args.get('clip')
            require(isinstance(clip, str) and clip.strip(), 'clip is required')
            return clips.draft_refs(root, clip.strip(), variant=args.get('variant') or 'gray')
        if action == 'timing_draft':
            active = active_approvals(records(root, 'approvals'))
            return {'path': timing.TIMING, 'issues': timing.draft(root, active)}
        overrides = {clip: str(existing(root, name)) for clip, name in (args.get('overrides') or {}).items()}
        if args.get('out') and args.get('preview', True):
            out = safe(root, args['out']).relative_to(root)
            folder = '11_edit' if action == 'edit_assemble' else '12_audio'
            require(out.parent == Path(folder), 'preview path must be in ' + folder)
        if action == 'cue_sheet_export':
            return cue_sheet.export(
                root,
                overrides=overrides,
                partial=bool(args.get('partial', False)),
                cut=args.get('cut') or None,
                preview=bool(args.get('preview', True)),
            )
        if action == 'edit_assemble':
            return edit.assemble(
                root,
                overrides=overrides,
                partial=bool(args.get('partial', False)),
                out=args.get('out') or None,
                preview=bool(args.get('preview', True)),
            )
        if action == 'audio_post_mix':
            return audio_post.mix(
                root,
                out=args.get('out') or None,
                preview=bool(args.get('preview', True)),
            )
        raise Refusal(f'unknown takes action: {action}')

    def _tool_approve(self, args):
        root = self.resolve_production(args.get('production'))
        host, model = _require_identity(args)
        action = args.get('action')
        require(action in ('approve', 'select', 'reject', 'reopen'),
                'action must be approve, select, reject, or reopen')

        if action == 'select':
            sheet = args.get('sheet')
            file_rel = args.get('file')
            require(isinstance(sheet, str) and sheet.strip(), 'sheet is required for select')
            require(isinstance(file_rel, str) and file_rel.strip(), 'file is required for select')
            step, item = '06', sheet.strip()
            summary = f'Select candidate {file_rel} for {sheet} in {root.name}?'
        else:
            step = args.get('step')
            item = args.get('item') or None
            require(isinstance(step, str) and step in approvals.STEPS, 'valid step is required')
            if action == 'approve':
                files = args.get('files')
                require(isinstance(files, list) and files and all(isinstance(f, str) for f in files),
                        'files list is required for approve')
                summary = f'Approve step {step}' + (f' ({item})' if item else '') + f' with files {", ".join(files)}?'
            elif action == 'reject':
                require(isinstance(item, str) and item.strip(), 'item is required for reject')
                reason = args.get('reason')
                require(isinstance(reason, str) and reason.strip(), 'reason is required for reject')
                summary = f'Reject step {step} ({item}) — reason: {reason.strip()}?'
            else:  # reopen
                summary = f'Reopen step {step}' + (f' ({item})' if item else '') + f' in {root.name}?'

        approvals.scope(step, item)
        expect_prior = args.get('expect_prior')
        if expect_prior is not None:
            require(isinstance(expect_prior, str) and re.fullmatch(r'[0-9]{3}', expect_prior),
                    'invalid expect_prior')
        expected = expect_prior or approvals.prior_from_state(root, step, item)
        ns = argparse.Namespace(
            command=action,
            step=step,
            item=item,
            files=args.get('files') or [],
            sheet=args.get('sheet'),
            file=args.get('file'),
            reason=args.get('reason'),
            host=host,
            model=model,
        )
        before = _reviewed(root, ns)
        ns.owner_note = self.elicit_or_require_owner_note(f'{root}: {summary}', args)
        with approvals.lock(root), changes.locked(root):
            rows = records(root, 'approvals')
            jobs = records(root, 'jobs')
            approvals.refresh_selections(root, rows)
            require(before == _reviewed(root, ns), 'draft or approvals changed during confirmation; review again')
            return approvals.decision(root, ns, rows, jobs, expected)

    # ---------- JSON-RPC dispatch ----------

    def dispatch_tool(self, name, arguments):
        handlers = {
            'vibe2_productions': self._tool_productions,
            'vibe2_new_production': self._tool_new_production,
            'vibe2_status': self._tool_status,
            'vibe2_read': self._tool_read,
            'vibe2_write': self._tool_write,
            'vibe2_changes': self._tool_changes,
            'vibe2_route_show': self._tool_route_show,
            'vibe2_route_set': self._tool_route_set,
            'vibe2_settings': self._tool_settings,
            'vibe2_trace': self._tool_trace,
            'vibe2_feedback_add': self._tool_feedback_add,
            'vibe2_teach': self._tool_teach,
            'vibe2_learn': self._tool_learn,
            'vibe2_ask': self._tool_ask,
            'vibe2_job': self._tool_job,
            'vibe2_takes': self._tool_takes,
            'vibe2_approve': self._tool_approve,
        }
        fn = handlers.get(name)
        if fn is None:
            return None
        try:
            if 'host' in arguments:
                _require_identity(arguments)
            schema = SCHEMA_BY_TOOL[name]
            _check(arguments, schema, schema, name)
            result = fn(arguments)
            return {
                'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False, sort_keys=True)}],
                'isError': False,
            }
        except (ValueError, KeyError, TypeError, OSError, AttributeError, IndexError, OverflowError) as error:
            return {
                'content': [{'type': 'text', 'text': json.dumps({'error': str(error)}, ensure_ascii=False)}],
                'isError': True,
            }

    def handle_message(self, msg):
        # A late response to a cancelled elicitation is not a new client request.
        if isinstance(msg, dict) and 'method' not in msg and ('result' in msg or 'error' in msg):
            return
        if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
            self.send_error(None, -32600, 'Invalid Request')
            return
        method = msg['method']
        req_id = msg.get('id')
        params = msg.get('params')
        if params is None:
            params = {}

        # Notifications (no id) require no response
        if 'id' not in msg:
            return

        if type(req_id) not in (str, int) or 'result' in msg or 'error' in msg:
            self.send_error(None, -32600, 'Invalid Request')
            return
        if method == 'initialize':
            if self.initialized:
                self.send_error(req_id, -32600, 'Already initialized')
                return
            if not isinstance(params, dict) or not isinstance(params.get('capabilities'), dict):
                self.send_error(req_id, -32602, 'Invalid params')
                return
            offered = params.get('protocolVersion')
            self.protocol_version = offered if offered in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
            caps = params.get('capabilities') or {}
            if 'elicitation' in caps and not isinstance(caps['elicitation'], dict):
                self.send_error(req_id, -32602, 'Invalid elicitation capability')
                return
            self.client_elicitation = 'elicitation' in caps
            self.initialized = True
            self.send_result(req_id, {
                'protocolVersion': self.protocol_version,
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': SERVER_NAME, 'version': SERVER_VERSION},
            })
            return

        if method == 'ping':
            self.send_result(req_id, {})
            return

        if not self.initialized:
            self.send_error(req_id, -32600, 'Initialize first')
            return
        if method == 'tools/list':
            self.send_result(req_id, {'tools': TOOLS})
            return

        if method == 'tools/call':
            if not isinstance(params, dict) or not isinstance(params.get('name'), str):
                self.send_error(req_id, -32602, 'Invalid params: name is required')
                return
            arguments = params.get('arguments')
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                self.send_error(req_id, -32602, 'Invalid params: arguments must be an object')
                return
            self.call_id = req_id
            try:
                outcome = self.dispatch_tool(params['name'], arguments)
            finally:
                self.call_id = None
            if outcome is None:
                self.send_error(req_id, -32602, f'Unknown tool: {params["name"]}')
                return
            self.send_result(req_id, outcome)
            return

        self.send_error(req_id, -32601, f'Method not found: {method}')

    def serve(self):
        for raw in self.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = parse_json(line)
            except (ValueError, RecursionError) as error:
                self.send_error(None, -32700, f'Parse error: {error}')
                continue
            try:
                self.handle_message(msg)
            except Exception as error:  # pragma: no cover - defensive guard for stdio loop
                sys.stderr.write(f'vibe2-mcp internal error: {error}\n')
                sys.stderr.flush()
                req_id = msg.get('id') if isinstance(msg, dict) else None
                if req_id is not None:
                    self.send_error(req_id, -32603, f'Internal error: {error}')


def _settings_change_kwargs(args):
    if args.get('upgrade'):
        return {'upgrade': True}
    if args.get('scene') is not None:
        mix = args.get('mix')
        if isinstance(mix, str):
            mix = preset_settings.parse_mix(mix)
        require(isinstance(mix, dict) and mix, 'mix object is required')
        return {
            'scene': args['scene'],
            'mix': {str(k): int(v) for k, v in mix.items()},
            'lead_tie_break': args.get('lead_tie_break'),
        }
    kind, to = args.get('kind'), args.get('to')
    require(isinstance(kind, str) and isinstance(to, str) and to.strip(), 'kind and to are required')
    return {'kind': kind, 'to': to.strip()}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument('--productions', type=Path, help='Folder containing Vibe2 productions.')
    cli.add_argument('--library', type=Path, help='Optional library folder override (for tests).')
    cli.add_argument('--recent', type=Path, help='Optional recent.json override (for tests).')
    args = cli.parse_args(argv)
    server = MCPServer(
        sys.stdin, sys.stdout,
        productions_root=args.productions,
        recent_path=args.recent,
        library=args.library,
    )
    server.serve()
    return 0


if __name__ == '__main__':
    sys.exit(main())

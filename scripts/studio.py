"""Serve Vibe2 Studio for one production on this computer only.

    python3 scripts/studio.py <production> [--port 8765]

Opens nothing on the network: it binds to 127.0.0.1. It serves the production's files read-only,
rebuilds studio.html on every page load, and accepts one kind of change: the owner's clip route
(Blender guide or direct H3), recorded in route.json and log/route.jsonl.
"""
import argparse
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

from _production import safe
from _schema import Refusal, parse_json
import build_studio
import route as routes

MAX_BODY = 4096


def handler_for(root, port):
    allowed_hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def log_message(self, fmt, *args):
            sys.stderr.write('studio: ' + fmt % args + '\n')

        def send_json(self, status, body):
            data = json.dumps(body, sort_keys=True).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def trusted(self):
            # Refuse requests from other sites (DNS rebinding, cross-site forms).
            if self.headers.get('Host') not in allowed_hosts:
                return False
            origin = self.headers.get('Origin')
            return origin is None or origin.split('://', 1)[-1] in allowed_hosts

        def route_state(self):
            return build_studio.collect(root)['route']

        def do_GET(self):
            if not self.trusted():
                return self.send_error(HTTPStatus.FORBIDDEN)
            path = unquote(urlsplit(self.path).path)
            if path == '/api/route':
                return self.send_json(HTTPStatus.OK, self.route_state())
            if path in ('/', '/studio.html'):
                build_studio.build(root)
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

        def do_POST(self):
            if not self.trusted() or urlsplit(self.path).path != '/api/route':
                return self.send_error(HTTPStatus.FORBIDDEN)
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {'error': 'JSON only'})
            length = int(self.headers.get('Content-Length') or 0)
            if not 0 < length <= MAX_BODY:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': 'bad body'})
            try:
                body = parse_json(self.rfile.read(length).decode())
                if not isinstance(body, dict):
                    raise Refusal('expected an object')
                routes.set_route(root, body.get('mode'), clip=body.get('clip') or None,
                                 owner_note=body.get('note') or 'Switched in Vibe2 Studio',
                                 host='studio', model='owner, in Vibe2 Studio')
            except (Refusal, ValueError, UnicodeError) as error:
                return self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
            return self.send_json(HTTPStatus.OK, self.route_state())

    return Handler


def serve(root, port):
    server = ThreadingHTTPServer(('127.0.0.1', port), handler_for(root, port))
    return server


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument('production', type=Path)
    cli.add_argument('--port', type=int, default=8765)
    args = cli.parse_args()
    root = args.production.resolve()
    if not (root / 'state.json').is_file():
        print(json.dumps({'error': 'not a Vibe2 production', 'exit_code': 2}))
        return 2
    build_studio.build(root)
    server = serve(root, args.port)
    print(f'Vibe2 Studio: http://127.0.0.1:{args.port}/   (Ctrl+C to stop)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    sys.exit(main())

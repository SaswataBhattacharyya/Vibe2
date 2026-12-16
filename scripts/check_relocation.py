"""Check that Vibe2 works from a copy in an isolated Linux filesystem."""
import argparse
import ast
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

from _production import safe

REPO = Path(__file__).resolve().parents[1]
IGNORED = {'.git', '__pycache__', '.pytest_cache'}
EXEMPT = {'core/specs/relocation_check.md', 'NOTICES.md'}
LOCAL = 'config/local.json'
ABSOLUTE = re.compile(r'(?<![\w/])/(?:' + '|'.join(('home', 'Users', 'mnt', 'tmp')) +
                      r')/|(?<![\w\\])[A-Za-z]:\\')
CLIMB = re.compile(r'(?<![\w.])\.\./(?=[^\s)"\x60\'<>]|$)')
PARENT = tuple('/'.join(parts) for parts in (
    ('backend', ''), ('story_' + 'builder',), ('local_' + 'data', ''),
    ('skills', 'vibe-' + 'director'), ('skills', 'video-' + 'prompting'),
    ('fix' + 'es', ''), ('design', 'vibe-' + 'editor')))
# These two passages quote the bare token as a rule.
RULE_QUOTE = {'core/specs/README.md', 'core/conventions.md'}


def files(folder):
    for directory, folders, names in os.walk(folder):
        folders[:] = sorted(name for name in folders if name not in IGNORED)
        # A git worktree has a .git file (a pointer to the main checkout), not a folder.
        for name in sorted(folders + [name for name in names if name not in IGNORED]):
            path = Path(directory) / name
            if path.is_symlink() or path.is_file():
                yield path


def local_module(folder, name):
    if not name:
        return False
    path = folder.joinpath(*name.split('.'))
    return path.with_suffix('.py').is_file() or path.is_dir()


def imports(path, source, root):
    try:
        tree = ast.parse(source, filename=path.name)
    except SyntaxError as error:
        yield error.lineno or 1, 'invalid Python syntax'
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [entry.name for entry in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parent = path.parent
                for _ in range(node.level - 1):
                    parent = parent.parent
                names = [node.module] if node.module else [entry.name for entry in node.names]
                for name in names:
                    if not parent.is_relative_to(root) or not local_module(parent, name):
                        yield node.lineno, f'non-local relative import: {name}'
                continue
            names = [node.module]
        else:
            continue
        for name in names:
            if (name.split('.')[0] not in sys.stdlib_module_names and
                    not any(local_module(base, name) for base in (root, root / 'scripts', path.parent))):
                yield node.lineno, f'import outside standard library and repository: {name}'


def scan(root, repo=False):
    count = 0
    hits = []
    for path in files(root):
        name = path.relative_to(root).as_posix()
        if repo and name in EXEMPT:
            continue
        if path.is_symlink():
            if not path.resolve().is_relative_to(root):
                hits.append((name, 1, 'symlink points outside the copy'))
            continue
        try:
            raw = path.read_bytes()
            if b'\x00' in raw:
                continue
            content = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            continue
        count += 1
        for line, value in enumerate(content.splitlines(), 1):
            if CLIMB.search(value) or (
                    not (repo and name in RULE_QUOTE) and re.search(r'["\'(]\.\./', value)):
                hits.append((name, line, 'path climbs out'))
            if (ABSOLUTE.search(value) and not (repo and name == LOCAL)) or (
                    name.endswith('.json') and '/absolute/path/' in value and
                    not (repo and name in (LOCAL, 'config/local.example.json', 'core/specs/local_config.md'))):
                hits.append((name, line, 'absolute machine path'))
            for token in PARENT:
                if token in value:
                    hits.append((name, line, f'parent project reference: {token}'))
        if path.suffix == '.py':
            hits.extend((name, line, reason) for line, reason in imports(path, content, root))
    return count, hits


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.anchors = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ('src', 'href') and value is not None:
                self.links.append(value)
            if name == 'id':
                self.anchors.add(value)


def verify_links(root):
    parser = Links()
    parser.feed((root / 'movie_log.html').read_text(encoding='utf-8'))
    for link in parser.links:
        url = urlsplit(link)
        if url.scheme or url.netloc or url.query:
            raise ValueError(f'non-relative movie log link: {link}')
        if url.path and not safe(root, unquote(url.path)).is_file():
            raise ValueError(f'missing movie log target: {link}')
        if not url.path and unquote(url.fragment) not in parser.anchors:
            raise ValueError(f'missing movie log anchor: {link}')
    return len(parser.links)


def isolation_commands(folder):
    system = [path for path in ('/usr', '/lib', '/lib32', '/lib64', '/libx32', '/bin', '/etc')
              if Path(path).exists()]
    if shutil.which('bwrap'):
        command = ['bwrap', '--unshare-all', '--die-with-parent', '--clearenv',
                   '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'TMPDIR', '/' + 'tmp']
        for path in system:
            command.extend(('--ro-bind', path, path))
        command.extend(('--proc', '/proc', '--dev', '/dev', '--tmpfs', '/' + 'tmp',
                        '--bind', str(folder), '/work', '--chdir', '/work/repo'))
        yield command
    if shutil.which('unshare'):
        # Build a mount-only root, then enter it without carrying host paths or environment.
        mount_script = '''
set -eu
mount --make-rprivate /
mount -t tmpfs tmpfs "$1"
root="$1"
shift
mkdir -p "$root/work" "$root/proc" "$root/dev" "$root/tmp"
mount --bind "$1" "$root/work"
shift
while [ "$1" != "--" ]; do
    mkdir -p "$root$1"
    mount --bind "$1" "$root$1"
    mount -o remount,bind,ro "$root$1"
    shift
done
shift
mount -t proc proc "$root/proc"
mount -t tmpfs tmpfs "$root/dev"
mknod "$root/dev/null" c 1 3
mknod "$root/dev/urandom" c 1 9
chmod 666 "$root/dev/null" "$root/dev/urandom"
exec chroot "$root" /usr/bin/env -i PATH=/usr/bin:/bin /bin/sh -c 'cd /work/repo && exec "$@"' sh "$@"
'''
        mount_root = folder / 'mount-root'
        mount_root.mkdir(exist_ok=True)
        yield ['unshare', '--user', '--map-root-user', '--mount', '--pid', '--fork', '--net',
                'sh', '-c', mount_script, 'sh', str(mount_root), str(folder), *system, '--']


def isolated(folder, production):
    failures = []
    for command in isolation_commands(folder):
        try:
            probe = subprocess.run(
                command + ['python3', '-c', 'import os; assert os.getcwd() == "/work/repo"'],
                capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as error:
            failures.append(str(error))
            continue
        if probe.returncode == 0:
            print(f'PASS {command[0]} isolation probe')
            break
        failures.append(probe.stderr.strip() or f'{command[0]} exited {probe.returncode}')
    else:
        print('FAIL isolation unavailable: ' + ' | '.join(failures or ['bwrap and unshare are missing']))
        return False

    def check(name, args, *, timeout=120):
        result = subprocess.run(command + args, capture_output=True, text=True, timeout=timeout)
        print(f'{"PASS" if result.returncode == 0 else "FAIL"} {name}')
        if result.returncode:
            print((result.stderr or result.stdout).strip())
        elif name in ('unit tests', 'production movie log links'):
            print((result.stdout + result.stderr).strip())
        return result.returncode == 0

    passed = True
    if any((folder / 'repo' / 'tests').rglob('test*.py')):
        # The complete suite includes real-time Studio and media fixture replays.
        passed &= check('unit tests', ['python3', '-m', 'unittest', 'discover', 'tests'], timeout=300)
    else:
        print('SKIP unit tests (no tests)')
    for script in sorted((folder / 'repo' / 'scripts').rglob('*.py')):
        path = script.relative_to(folder / 'repo').as_posix()
        passed &= check(path + ' --help', ['python3', path, '--help'])
    if production:
        output = folder / 'production' / 'movie_log.html'
        output.unlink(missing_ok=True)
        passed &= check('production rebuild',
                        ['python3', 'scripts/approve.py', '/work/production', 'rebuild'])
        link_check = ('from pathlib import Path; import sys; sys.path.insert(0, "scripts"); '
                      'from check_relocation import verify_links; '
                      'print(f"  {verify_links(Path(sys.argv[1]))} links")')
        passed &= check('production movie log links',
                        ['python3', '-c', link_check, '/work/production'])
    return passed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--production', type=Path)
    cli.add_argument('--keep', action='store_true')
    args = cli.parse_args()
    production = args.production.resolve() if args.production else None
    if production and not production.is_dir():
        print('FAIL production directory does not exist')
        return 1
    violations = []
    count = 0
    roots = [(REPO, 'repo')]
    if production:
        roots.append((production, 'production'))
    for root, name in roots:
        scanned, hits = scan(root, repo=name == 'repo')
        count += scanned
        for path, line, reason in hits:
            violations.append(f'{name}/{path}:{line}: {reason}')
    print(f'Static scan: {count} text files, {len(violations)} hits')
    for hit in violations:
        print(hit)
    if violations:
        print('FAIL relocation')
        return 1
    folder = Path(tempfile.mkdtemp(prefix='vibe2-relocation-'))
    try:
        ignored = shutil.ignore_patterns(*IGNORED)
        def repo_ignore(directory, names):
            excluded = ignored(directory, names)
            if Path(directory) == REPO / 'config':
                excluded.add('local.json')
            return excluded

        shutil.copytree(REPO, folder / 'repo', symlinks=True, ignore=repo_ignore)
        if production:
            shutil.copytree(production, folder / 'production', symlinks=True, ignore=ignored)
        passed = isolated(folder, production)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f'FAIL isolated run: {error}')
        passed = False
    finally:
        if args.keep:
            print(f'Kept copy: {folder}')
        else:
            shutil.rmtree(folder)
    print('PASS relocation' if passed else 'FAIL relocation')
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())

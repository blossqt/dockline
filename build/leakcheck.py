r"""Stop personal details before they reach GitHub.

    python build\leakcheck.py --install       turn on this clone's git hooks (once per clone)
    python build\leakcheck.py                 check every tracked file
    python build\leakcheck.py --staged        what is about to be committed, and as whom (pre-commit)
    python build\leakcheck.py --message FILE  a commit message (commit-msg)
    python build\leakcheck.py --push REMOTE   the commits about to be pushed, from stdin (pre-push)
    python build\leakcheck.py --range A..B    those commits: files, messages, authors (CI)
    python build\leakcheck.py --text FILE     any text to be published: release notes, a pull request
    python build\leakcheck.py --zip FILE      a release package, the code inside its exe included

It looks for: a Windows, Mac or Linux user folder with a real account name in it; email addresses
other than example and no-reply ones; private keys and access tokens; logs, databases, key stores
and dumps; and pictures, which it cannot read, until someone has looked at them.

On the owner's PC it also knows the account name, the PC's name and git's email without being told,
and reads more private words, one a line, from ~\.hanami\private-words.txt. In CI they can come from
a secret, LEAK_WORDS. They are never kept in the repository, and what is found is never printed.

Something found that really is fine to publish goes in build\leakcheck-allow.txt, only once the
owner has said so. That file is public too: never put a private word in it.

Hanami's build\leakcheck.py is the original; tests\check_copies.py keeps the other apps' the same.
"""

from __future__ import annotations

import argparse
import getpass
import gzip
import hashlib
import io
import itertools
import json
import os
import re
import socket
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

VERSION = 2            # raise it with every change here: clones' installed hooks take the newer copy

HERE = Path(__file__).resolve().parent
# Run from the repository it is in build\; as an installed hook it is in .git, and git says which checkout.
ROOT = HERE.parent if HERE.name == 'build' else Path(subprocess.run(
    ['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True, encoding='utf-8').stdout.strip() or '.')
ALLOW = 'build/leakcheck-allow.txt'
WORDS_FILE = Path.home() / '.hanami' / 'private-words.txt'
SELF = {'tests/test_leakcheck.py'}       # its samples look like finds
HOOKS = {'pre-commit': '--staged', 'pre-merge-commit': '--staged', 'commit-msg': '--message "$1"',
         'pre-push': '--push "$1"'}
# No Python at all stops the commit or push: a check that quietly doesn't run is worse than none.
HOOK = """#!/bin/sh
# Written by build/leakcheck.py --install.
here=$(cd "$(dirname "$0")" && pwd)
for python in '{python}' python3 python py; do
    if "$python" -c "import sys; sys.exit(sys.version_info < (3, 9))" >/dev/null 2>&1; then
        exec "$python" "$here/leakcheck.py" {how}
    fi
done
echo "leakcheck: no Python 3.9 or newer found, so nothing was checked and nothing goes out" >&2
exit 1
"""

# Account names that say nothing about anyone: placeholders, and build machines' own.
PLAIN_NAMES = {'me', 'you', 'user', 'username', 'name', 'yourname', 'x', 'h', 'someone', 'public', 'default',
               'all', 'runner', 'runneradmin', 'root', 'claude', 'admin', 'administrator', 'test', 'example',
               'owner', 'build', 'home', 'localhost', 'ubuntu', 'pi', 'vscode', 'codespace', 'node'}
SEP = rb'(?:[\\/]|%5c|%2f)+'
NAME = rb'([\w\x80-\xff][\w.\x80-\xff-]*)'
USER_FOLDERS = (
    # C:\Users\name however it is escaped, /c/Users/name, \\PC\Users\name
    re.compile(rb'(?i)(?:\b[a-z](?::|%3a)|(?<![\w.])/[a-z]|\\\\[\w.-]+)' + SEP + rb'users' + SEP + NAME),
    re.compile(rb'(?<![\w.:/\\])/(?:Users|home)/' + NAME + rb'/'))
EMAIL = re.compile(rb'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b')
PLAIN_EMAIL = re.compile(r'(?i)^(?:.+@(?:[\w-]+\.)*example\.(?:com|org|net)|.+@users\.noreply\.github\.com|'
                         r'no-?reply@(?:github|anthropic)\.com|support@github\.com|git@[\w.-]+|'
                         r'.+\.(?:png|jpe?g|gif|svg|webp|js|ts|py|css|json|service|weights))$')
PRIVATE_KEY = re.compile(rb'-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----'
                         rb'(?:\s|\\+[rn]|[A-Za-z-]+: [^\r\n]*)+[A-Za-z0-9+/=]{40}')
TOKEN = re.compile(rb'\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_\w{30,}|\bsk-[A-Za-z0-9_-]{32,}|\bAKIA[A-Z0-9]{16}\b|'
                   rb'\bAIza[\w-]{35}|\bxox[abprs]-[\w-]{10,}|\bya29\.[\w-]{20,}|\bGOCSPX-[\w-]{20,}|'
                   rb'\beyJ[\w-]{15,}\.eyJ[\w-]{15,}')
FILE_KIND = re.compile(r'(?i)\.(?:log(?:\.\d+)?|dmp|mdmp|har|(?:db|sqlite3?)(?:-wal|-shm|-journal)?|key|pem|p12|pfx|jks|'
                       r'keystore|jsonl)$|(?:^|/)(?:\.env(?:\.\w+)?|\.credentials\.json|cookies(?:\.\w+)?|'
                       r'private-words\.txt)$')
UNREADABLE = re.compile(r'(?i)\.(?:png|jpe?g|gif|webp|bmp|tiff?|heic|mp4|mov|webm|mkv|wav|mp3|m4a|pdf|'
                        r'zip|7z|rar|gz|tgz|xz|docx?|xlsx?|pptx?)$')
# Packages are full of others' files that name people (language lists, credits, password lists), so
# there a listed word this short counts only as a folder or file name. Our own code is checked as text.
SHORT = 5
ZERO = '0' * 40
MOST = 100             # finds looked at in one file


def git(*args, data: bytes | None = None) -> bytes:
    result = subprocess.run(['git', '-C', str(ROOT), *args], input=data, capture_output=True)
    if result.returncode != 0:
        raise SystemExit(f'leakcheck: git {args[0]} failed: {result.stderr.decode("utf-8", "replace").strip()}')
    return result.stdout


def machine_names() -> list[str]:
    """This PC's account and its own name; none on a build machine, whose names are nobody's."""
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        return []
    names = [Path.home().name, socket.gethostname()]
    try:
        names.append(getpass.getuser())
    except (OSError, KeyError, ImportError):
        pass
    return [name for name in names if name.lower() not in PLAIN_NAMES]


def private_words() -> list[str]:
    """What must never be published from this machine, longest first."""
    words = machine_names()
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        for scope in ('--global', '--local'):
            found = subprocess.run(['git', '-C', str(ROOT), 'config', scope, 'user.email'],
                                   capture_output=True, text=True).stdout.strip()
            if found and not PLAIN_EMAIL.match(found):
                words += [found, found.split('@')[0]]
        try:
            words += WORDS_FILE.read_text(encoding='utf-8-sig').splitlines()
        except FileNotFoundError:
            pass
        for key in Path.home().glob('.*/release/update-signing.key'):       # bare hex: nothing else would know it
            words.append(key.read_text(encoding='ascii', errors='replace'))
    words += os.environ.get('LEAK_WORDS', '').splitlines()
    url = subprocess.run(['git', '-C', str(ROOT), 'config', 'remote.origin.url'],
                         capture_output=True, text=True).stdout.strip().lower()
    repo = re.search(r'github\.com[:/]([^/]+/[^/]+)$', url)
    kept = {word.strip().lower() for word in words if not word.lstrip().startswith('#')} - {''}
    short = sum(len(word) < 4 for word in kept)
    if short:
        print(f'leakcheck: {short} private word(s) under 4 letters are not looked for', file=sys.stderr)
    # A name in the repository's own address is public already.
    return sorted((word for word in kept if len(word) >= 4 and not (repo and word in repo.group(1))),
                  key=len, reverse=True)


class Check:
    def __init__(self, words: list[str] | None = None, allowed: str | None = None):
        words = private_words() if words is None else words
        def forms(some, before=('',)):
            return [form for word in some for sign in before
                    for form in ((sign + word).lower().encode('utf-8'), (sign + word).lower().encode('utf-16-le'))]
        self.private = re.compile(b'|'.join(map(re.escape, forms(words))), re.I) if words else None
        ours = {name.lower() for name in machine_names()}
        # Four letters turn up by chance.
        self.in_binary = forms(word for word in words if len(word) > SHORT or len(word) > 4 and word.lower() in ours) + \
            forms((word for word in words if 4 < len(word) <= SHORT), ('/', '\\'))
        if allowed is None:
            path = ROOT / ALLOW
            allowed = path.read_text(encoding='utf-8') if path.is_file() else ''
        lines = (line.split('#', 1)[0].strip() for line in allowed.splitlines())
        self.allowed = {line.lower() for line in lines if line}
        self.found: list[str] = []

    def add(self, where: str, what: str) -> None:
        if self.private:                                       # the path itself may be what leaks
            where = self.private.sub(b'***', where.encode('utf-8', 'replace')).decode('utf-8', 'replace')
        line = f'{where}: {what}'
        if line not in self.found:
            self.found.append(line)

    def text(self, where: str, data: bytes, patterns: bool = True, binary: bool = False) -> None:
        if data[:2] in (b'\xff\xfe', b'\xfe\xff'):              # UTF-16, as PowerShell's > writes it
            data, binary = data.decode('utf-16', 'replace').encode('utf-8'), False

        def finds(pattern):
            for match in itertools.islice(pattern.finditer(data), MOST):
                yield match, f'{where}:{data.count(10, 0, match.start()) + 1}'
        private = 'a private word (your account, PC or email name, or one from your list)'
        if binary:                                             # plain searches: a pattern takes minutes on a package
            data = data.lower()
            if any(form in data for form in self.in_binary):
                self.add(where, private)
        elif self.private:
            for _, at in finds(self.private):
                self.add(at, private)
        if binary or not patterns:
            return
        for pattern in USER_FOLDERS:
            for match, at in finds(pattern):
                if match.group(1).decode('latin-1').lower().rstrip('.') not in PLAIN_NAMES:
                    self.add(at, "a user folder with an account name in it (use the home folder's variable)")
        for match, at in finds(EMAIL):
            address = match.group(0).decode('ascii').lower()
            if not PLAIN_EMAIL.match(address) and address not in self.allowed:
                self.add(at, 'an email address')
        for pattern, what in ((PRIVATE_KEY, 'a private key'), (TOKEN, 'an access token')):
            for match, at in finds(pattern):
                if 'sha256:' + hashlib.sha256(match.group(0)).hexdigest() not in self.allowed:
                    self.add(at, what)

    def file(self, path: str, data: bytes) -> None:
        self.name(path)
        if path in SELF:
            self.text(path, data, patterns=False)
            return
        if UNREADABLE.search(path) and 'sha256:' + hashlib.sha256(data).hexdigest() not in self.allowed:
            self.add(path, 'a picture, recording, document or archive nobody has approved: look at it, then allow its sha256')
        self.text(path, data, binary=b'\0' in data[:8000])

    def name(self, path: str) -> None:
        before = len(self.found)
        self.text('a file name', path.encode('utf-8', 'replace'))
        if len(self.found) > before:
            self.found[before:] = [f'{line} (in the name)' for line in self.found[before:]]
        if FILE_KIND.search(path) and path.lower() not in self.allowed:
            self.add(path, 'a kind of file that holds private data (log, database, key, dump)')

    def person(self, where: str, name: str, email: str) -> None:
        if not PLAIN_EMAIL.match(email):
            self.add(where, 'made with a real email address. Set your GitHub no-reply one (git config --global '
                            'user.email ID+NAME@users.noreply.github.com); then, for a commit already made, '
                            'git commit --amend --reset-author')
        self.text(where, name.encode('utf-8'))

    # ----------------------------------------------------------- what to look at

    def blobs(self, entries: list[tuple[str, str]], prefix: str = '') -> None:
        """Each (blob, path), read through one git process."""
        if not entries:
            return
        out = git('cat-file', '--batch', data=''.join(f'{blob}\n' for blob, _ in entries).encode())
        at = 0
        for _, path in entries:
            end = out.index(b'\n', at)
            size = int(out[at:end].split()[2])
            before = len(self.found)
            self.file(path, out[end + 1:end + 1 + size])
            if prefix:
                self.found[before:] = [prefix + line for line in self.found[before:]]
            at = end + 1 + size + 1

    @staticmethod
    def changed(raw: bytes) -> list[tuple[str, str]]:
        """(blob, path) for what a raw -z diff adds or changes; submodules have no blob here."""
        parts = raw.decode('utf-8', 'replace').split('\0')
        entries = []
        for meta, path in zip(parts[::2], parts[1::2]):        # a merge has a colon, mode and blob per parent
            parents = len(meta) - len(meta.lstrip(':'))
            fields = meta[parents:].split()
            mode, blob, status = fields[parents], fields[-2], fields[-1]
            if 'D' not in status and mode != '160000':
                entries.append((blob, path))
        return entries

    def tree(self) -> None:
        entries = []
        for line in git('ls-files', '-s', '-z').decode('utf-8', 'replace').split('\0'):
            if line:
                meta, path = line.split('\t', 1)
                mode, blob, _ = meta.split()
                if mode != '160000':
                    entries.append((blob, path))
        self.blobs(entries)

    def staged(self) -> None:
        head = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '-q', '--verify', 'HEAD'],
                              capture_output=True).returncode == 0
        base = 'HEAD' if head else git('hash-object', '-t', 'tree', '--stdin', data=b'').decode().strip()
        self.blobs(self.changed(git('diff-index', '--cached', '--no-renames', '-z', base)))
        for role in ('AUTHOR', 'COMMITTER'):
            who = re.match(r'(.*) <(.*)> ', git('var', f'GIT_{role}_IDENT').decode('utf-8', 'replace'))
            if who:
                self.person(role.lower(), *who.groups())

    def commits(self, *revisions: str) -> None:
        for commit in git('rev-list', '--reverse', *revisions).decode().split():
            short = commit[:10]
            fields = git('show', '-s', '--format=%an%x00%ae%x00%cn%x00%ce%x00%B', commit).split(b'\0', 4)
            name, email, by, by_email = (field.decode('utf-8', 'replace') for field in fields[:4])
            self.person(f'commit {short} author', name, email)
            self.person(f'commit {short} committer', by, by_email)
            self.text(f'commit {short} message', fields[4])
            raw = git('diff-tree', '-r', '-c', '--root', '--no-commit-id', '--no-renames', '-z', commit)
            self.blobs(self.changed(raw), f'commit {short}, ')

    def message(self, data: bytes) -> None:
        """A commit message as git will keep it: not its # lines, nor the diff commit -v shows."""
        lines = []
        for line in data.split(b'\n'):
            if line.startswith(b'# ---') and b'>8' in line:
                break
            lines.append(b'' if line.startswith(b'#') else line)
        self.text('commit message', b'\n'.join(lines))

    def target(self, name: str, wanted: str, *without: str) -> None:
        """What a branch or tag points at: its commits, less those already there, and any tags' words."""
        kind = git('cat-file', '-t', wanted).strip()
        while kind == b'tag':
            body = git('cat-file', 'tag', wanted)
            self.text(f'tag {name}', body)
            wanted = body.split(b'\n', 1)[0].split()[1].decode()
            kind = git('cat-file', '-t', wanted).strip()
        if kind == b'commit':
            self.commits(wanted, *without)
        else:
            self.add(name, 'a tag on something other than a commit, which is not checked')

    def push(self, remote: str, lines: list[str]) -> None:
        known = [f'--remotes={remote}'] if git('for-each-ref', f'refs/remotes/{remote}').strip() else []
        for line in lines:
            local_ref, local, remote_ref, _ = line.rsplit(' ', 3)
            self.text('branch or tag name', remote_ref.encode('utf-8', 'replace'))
            if set(local) != {'0'}:                            # deleting one publishes nothing
                self.target(remote_ref, local, *(['--not', *known] if known else []))

    def package(self, path: Path) -> None:
        """A release zip. Libraries carry their makers' own addresses and folders, so only the private
        words and the kinds of file are looked for - in the exe's packed code too."""
        self.name(path.name)
        self.archive('', path)

    def archive(self, inside: str, source) -> None:
        with zipfile.ZipFile(source) as archive:
            for item in archive.infolist():
                if item.is_dir():
                    continue
                path, data = inside + item.filename, archive.read(item)
                if self.private and self.private.search(path.encode('utf-8')) or FILE_KIND.search(path) and \
                        not path.lower().endswith('certifi/cacert.pem') and path.lower() not in self.allowed:
                    self.add(path, 'a name with a private word in it, or a kind of file that holds private data')
                self.text(path, data, binary=True)
                if data[:4] == b'PK\3\4':
                    try:
                        self.archive(f'{path} > ', io.BytesIO(data))
                    except zipfile.BadZipFile:
                        pass
                elif data[:2] == b'\x1f\x8b':                    # the phone app's Python code
                    try:
                        self.text(f'{path} (packed code)', gzip.decompress(data), binary=True)
                    except (OSError, EOFError, zlib.error):
                        pass
                elif path.lower().endswith('.exe'):
                    for packed in unpacked(data):
                        self.text(f'{path} (packed code)', packed, binary=True)


def unpacked(data: bytes):
    """What a PyInstaller exe holds compressed: every zlib stream in it."""
    view, end = memoryview(data), 0
    for match in re.finditer(rb'\x78[\x01\x5e\x9c\xda]', data):
        start = match.start()
        if start < end:
            continue
        reader, parts, at = zlib.decompressobj(), [], start
        try:
            while not reader.eof and at < len(data):
                parts.append(reader.decompress(view[at:at + 65536]))
                at += 65536
        except zlib.error:
            continue
        if reader.eof:
            end = min(at, len(data)) - len(reader.unused_data)
            yield b''.join(parts)


def install(quiet: bool = False) -> int:
    """The hooks and a copy of this file go in .git, so they work on every branch and worktree,
    whether or not it has this file, and git's line endings and file modes can't break them."""
    folder = Path(os.path.abspath(ROOT / git('rev-parse', '--git-common-dir').decode('utf-8').strip())) / 'leakcheck'
    folder.mkdir(exist_ok=True)
    source = (ROOT / 'build' / 'leakcheck.py').read_bytes()
    (folder / 'leakcheck.py').write_bytes(source)
    python = Path(sys.executable).as_posix().replace("'", "'\\''")
    for name, how in HOOKS.items():
        hook = folder / name
        hook.write_bytes(HOOK.replace('{python}', python).replace('{how}', how).encode('utf-8'))
        hook.chmod(0o755)
    git('config', 'core.hooksPath', folder.as_posix())
    if not quiet:
        print("leakcheck: this clone's commits and pushes are checked from now on")
    return 0


def newer_here() -> bool:
    """Whether this installed copy is older than the checkout's; then the checkout's replaces it."""
    if HERE.name == 'build':
        return False
    try:
        found = re.search(r'^VERSION = (\d+)', (ROOT / 'build' / 'leakcheck.py').read_text(encoding='utf-8'), re.M)
    except OSError:
        return False
    return bool(found) and int(found.group(1)) > VERSION


def github_event(check: Check) -> None:
    """In CI: the commits this event brought, and a pull request's own words."""
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8'))
    pull = event.get('pull_request')
    if pull:
        check.text('pull request title', (pull.get('title') or '').encode('utf-8'))
        check.text('pull request text', (pull.get('body') or '').encode('utf-8'))
        check.text('branch name', pull['head']['ref'].encode('utf-8'))
        check.commits(f'{pull["base"]["sha"]}..{pull["head"]["sha"]}')
    elif event.get('after') and event['after'] != ZERO:
        ref, before = event.get('ref') or '', event.get('before') or ZERO
        check.text('branch or tag name', ref.encode('utf-8'))
        main = f'refs/heads/{event["repository"]["default_branch"]}'
        known = subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', before], capture_output=True)
        if before != ZERO and known.returncode == 0:
            without = ['--not', before]
        else:                                                  # new, or rewritten: main has all to check
            without = [] if ref == main else ['--not', 'origin/' + main.split('/', 2)[2]]
        # A tag's own object, words and all, rather than the commit checkout made of it.
        tag = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '-q', '--verify', ref], capture_output=True, text=True)
        wanted = tag.stdout.strip() if ref.startswith('refs/tags/') and tag.returncode == 0 else event['after']
        check.target(ref, wanted, *without)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--install', action='store_true')
    parser.add_argument('--staged', action='store_true')
    parser.add_argument('--message', type=Path)
    parser.add_argument('--push', metavar='REMOTE')
    parser.add_argument('--range')
    parser.add_argument('--text', type=Path)
    parser.add_argument('--zip', type=Path)
    parser.add_argument('--github', action='store_true', help='in GitHub Actions: this event, and every file')
    args = parser.parse_args()
    if args.install:
        return install()
    if newer_here():
        install(quiet=True)
        return subprocess.run([sys.executable, str(HERE / 'leakcheck.py'), *sys.argv[1:]]).returncode
    check = Check()
    if not check.private and os.environ.get('GITHUB_ACTIONS') != 'true':
        print('leakcheck: no private words known here, so names alone are not caught (LEAK_WORDS can hold them)',
              file=sys.stderr)
    if args.staged:
        check.staged()
    elif args.message:
        check.message(args.message.read_bytes())
    elif args.push:
        check.push(args.push, sys.stdin.buffer.read().decode('utf-8', 'replace').splitlines())
    elif args.range:
        check.commits(args.range)
    elif args.text:
        check.text(args.text.name, args.text.read_bytes())
    elif args.zip:
        check.package(args.zip)
    else:
        check.tree()
        if args.github:
            github_event(check)
    if not check.found:
        print('leakcheck: nothing personal found')
        return 0
    print('\nleakcheck: STOPPED. This would make personal details public:\n', file=sys.stderr)
    for line in check.found[:60]:
        print(f'  {line}', file=sys.stderr)
    if len(check.found) > 60:
        print(f'  ... and {len(check.found) - 60} more', file=sys.stderr)
    print(f'\nRemove them. If one is really fine to publish, ask the owner first, then add it to {ALLOW}.',
          file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())

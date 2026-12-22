"""Tests for build/leakcheck.py, in throwaway repositories: nothing here touches the network or
this clone. The private words are made up.    python tests/test_leakcheck.py"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORD = 'quillonby'
SAFE = '1+someone@users.noreply.github.com'


class LeakcheckTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.home, self.repo, self.remote = (self.folder / name for name in ('me', 'repo', 'remote.git'))
        (self.home / '.hanami').mkdir(parents=True)
        (self.home / '.hanami' / 'private-words.txt').write_text(f'# mine\n{WORD}\n')
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(('GIT_', 'GITHUB_')) and key != 'LEAK_WORDS'}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home), GIT_CONFIG_NOSYSTEM='1',
                        PYTHONDONTWRITEBYTECODE='1')
        self.git('init', '-q', '--bare', str(self.remote), cwd=self.folder)
        self.git('init', '-q', '-b', 'main', str(self.repo), cwd=self.folder)
        (self.repo / 'build').mkdir()
        shutil.copy(ROOT / 'build' / 'leakcheck.py', self.repo / 'build')
        self.git('config', 'user.name', 'someone')
        self.git('config', 'user.email', SAFE)
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('add', '-A')
        self.git('commit', '-qm', 'start')
        self.git('push', '-q', 'origin', 'main')

    def git(self, *args, cwd=None, ok=True):
        result = subprocess.run(['git', *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def check(self, *args, **env):
        return subprocess.run([sys.executable, 'build/leakcheck.py', *map(str, args)], cwd=self.repo,
                              env={**self.env, **env}, capture_output=True, text=True)

    def write(self, name, data):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        self.git('add', '-Af', name)

    def assertStopped(self, result, *said):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for words in said:
            self.assertIn(words, result.stderr)
        self.assertNotIn(WORD, (result.stdout + result.stderr).lower())

    def test_finds_each_kind(self):
        for text, said in ((r"x = r'C:\Users\quentin\AppData'", 'user folder'), ('"C:\\\\\\\\Users\\\\\\\\quentin"', 'user folder'),
                           ('file:///C:/Users/quentin/x', 'user folder'), ('B=/c/Users/quentin/x', 'user folder'),
                           ('/home/quentin/x', 'user folder'), (r'\\PC\Users\quentin', 'user folder'),
                           ('C:%5CUsers%5Cquentin%5C', 'user folder'), ('"/Users/quentin/x"', 'user folder'),
                           ('"-----BEGIN ' + 'PRIVATE KEY-----\\n' + 'b3Bl' * 12, 'private key'), ('mail quentin@gmail.com now', 'email'),
                           ('t = "ghp_' + 'a1' * 18 + '"', 'access token'), (f'my {WORD.upper()} here', 'private word'),
                           ('-----BEGIN OPENSSH ' + 'PRIVATE KEY-----\n' + 'b3Bl' * 12, 'private key')):
            with self.subTest(text[:30]):
                self.write('a.txt', 'one\n' + text)
                result = self.check()
                self.assertStopped(result, 'a.txt:2', said)
                self.assertNotIn('quentin', result.stderr)

    def test_lets_ordinary_text_by(self):
        self.write('a.txt', 'C:\\Users\\me\\x /home/runner/a C:/Users/%USERNAME%/ /c/Users/$env:USERNAME you@example.com\n'
                            'Co-Authored-By: C <noreply@anthropic.com> git@github.com:a/b @decorator a@b\n'
                            "'-----BEGIN OPENSSH PRIVATE KEY-----' https://api.github.com/users/blossom/repos\n"
                            'logo@2x.png /home/index.html fetch("/users/list") git@gitlab.com:a/b\n')
        self.assertEqual(self.check().returncode, 0, self.check().stderr)

    def test_files_and_pictures(self):
        self.write('build.log', 'fine')
        self.write('shot.png', b'\x89PNG\0picture')
        self.write(f'{WORD}.txt', 'fine')
        self.assertStopped(self.check(), 'build.log: a kind of file', 'shot.png: a picture', 'a private word')
        self.git('rm', '-qf', '--cached', 'build.log', f'{WORD}.txt')
        self.write('build/leakcheck-allow.txt', 'sha256:' + hashlib.sha256(b'\x89PNG\0picture').hexdigest() + '  # a sample')
        self.assertEqual(self.check().returncode, 0, self.check().stderr)

    def test_private_words_inside_binaries(self):
        self.write('a.dll', b'\0\1' + WORD.encode('utf-16-le'))
        self.assertStopped(self.check(), 'a.dll')

    def test_hooks_stop_a_commit(self):
        self.assertEqual(self.check('--install').returncode, 0)
        self.write('a.txt', WORD)
        self.assertStopped(self.git('commit', '-qm', 'x', ok=False), 'a.txt:1')
        self.write('a.txt', 'fine')
        self.assertStopped(self.git('commit', '-qm', f'for {WORD}', ok=False), 'commit message')
        self.assertStopped(self.git('-c', 'user.email=q@gmail.com', 'commit', '-qm', 'x', ok=False), 'real email')
        self.git('commit', '-qm', 'x')

    def test_push_catches_what_a_later_commit_removed(self):
        self.write('a.txt', WORD)
        self.git('commit', '-qm', 'x')
        self.write('a.txt', 'fine')
        self.git('commit', '-qm', 'y')
        self.assertEqual(self.check().returncode, 0)
        self.check('--install')
        self.assertStopped(self.git('push', 'origin', 'main', ok=False), 'a.txt:1')
        self.assertStopped(self.git('push', 'origin', 'HEAD:refs/heads/new', ok=False), 'a.txt:1')
        self.git('reset', '-q', '--hard', 'HEAD~2')
        self.write('b.txt', 'fine')
        self.git('commit', '-qm', 'z')
        self.git('push', '-q', 'origin', 'main')

    def test_hooks_hold_on_a_branch_without_the_file(self):
        self.check('--install')
        self.git('checkout', '-q', '--orphan', 'old')
        self.git('rm', '-rqf', '.')
        self.write('a.txt', WORD)
        self.assertStopped(self.git('commit', '-qm', 'x', ok=False), 'a.txt:1')

    def test_installed_hooks_take_a_newer_copy(self):
        self.check('--install')
        path = self.repo / 'build' / 'leakcheck.py'
        text = path.read_text(encoding='utf-8')
        path.write_text(re.sub(r'(?m)^VERSION = \d+ ', 'VERSION = 99 ', text), encoding='utf-8')
        self.git('commit', '-qam', 'x')
        self.assertIn('VERSION = 99 ', (self.repo / '.git' / 'leakcheck' / 'leakcheck.py').read_text(encoding='utf-8'))

    def test_message_leaves_out_what_git_does(self):
        path = self.folder / 'message'
        path.write_text(f'fine\n# new file: {WORD}\n# ------------------------ >8 ----\n-{WORD}\n')
        self.assertEqual(self.check('--message', path).returncode, 0)

    def test_utf16_and_long_lines(self):
        self.write('a.txt', 'one\r\nC:\\Users\\quentin\r\n'.encode('utf-16'))
        self.assertStopped(self.check(), 'a.txt:2: a user folder')
        self.write('a.txt', 'a' * 1_000_000)
        self.assertEqual(self.check().returncode, 0)

    def test_merge_checks_only_what_it_brings(self):
        self.write('main.txt', 'mail q@gmail.com')                       # public already
        self.git('commit', '-qm', 'x')
        self.git('push', '-q', 'origin', 'main')
        self.git('checkout', '-qb', 'work', 'HEAD~1')
        self.write('b.txt', 'fine')
        self.git('commit', '-qm', 'y')
        self.git('merge', '-q', '--no-ff', '-m', 'z', 'main')
        self.check('--install')
        self.git('push', '-q', 'origin', 'work')
        self.git('checkout', '-qb', 'work2', 'HEAD~1')
        self.git('-c', 'core.hooksPath=/dev/null', 'merge', '-q', '--no-ff', '--no-commit', 'main')
        self.write('c.txt', WORD)
        self.git('-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'w')
        self.assertStopped(self.git('push', 'origin', 'work2', ok=False), 'c.txt:1')

    def test_tags(self):
        self.check('--install')
        self.git('tag', '-a', 'v1', '-m', f'for {WORD}')
        self.assertStopped(self.git('push', 'origin', 'v1', ok=False), 'tag refs/tags/v1')

    def test_push_checks_who_made_it(self):
        self.write('a.txt', 'fine')
        self.git('-c', 'user.email=q@gmail.com', 'commit', '-qm', 'x')
        self.check('--install')
        self.assertStopped(self.git('push', 'origin', 'main', ok=False), 'author', 'real email')

    def test_release_zip_and_notes(self):
        path = self.folder / 'App-1.0.0-win64.zip'
        packed = b'MZ' + os.urandom(50) + zlib.compress(b'code ' * 40000 + WORD.encode()) + os.urandom(50)
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('App/App.exe', packed)
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, 'w', zipfile.ZIP_DEFLATED) as library:
                library.writestr('deep.pyc', b'\0' + WORD.encode())
            archive.writestr('App/base_library.zip', inner.getvalue())
            archive.writestr('App/_internal/certifi/cacert.pem', 'public')
            archive.writestr('App/lib.dll', b'\0 C:\\Users\\quentin\\lib.pdb')       # its maker's, not ours
        result = self.check('--zip', path)
        self.assertStopped(result, 'App/App.exe (packed code)', 'base_library.zip > deep.pyc')
        self.assertNotIn('cacert', result.stderr)
        self.assertNotIn('lib.dll', result.stderr)
        notes = self.folder / 'notes.md'
        notes.write_text(f'Thanks {WORD}')
        self.assertStopped(self.check('--text', notes), 'notes.md:1')

    def test_a_short_word_in_a_package(self):
        """Others' language lists, credits and password lists hold people's names by chance."""
        path = self.folder / 'App-1.0.0-win64.zip'

        def package(data, **env):
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('App/some.dll', data)
            return self.check('--zip', path, LEAK_WORDS='quell', **env)
        self.assertEqual(package(b'\0 Quell Computers \0' + 'Quell'.encode('utf-16-le')).returncode, 0)
        for data in (rb'\0 C:\Users\Quell\qt', b'\0' + '/home/quell/'.encode('utf-16-le'), b'\0' + WORD.encode()):
            self.assertStopped(package(data), 'App/some.dll')
        self.assertStopped(package(b'\0 Quell Computers', USERNAME='quell', LOGNAME='quell'), 'App/some.dll')   # the account's
        self.write('a.txt', 'Quell')                            # our own text: anywhere
        self.assertStopped(self.check(LEAK_WORDS='quell'), 'a.txt:1')

    def test_in_ci(self):
        base = self.git('rev-parse', 'HEAD').stdout.strip()
        self.write('a.txt', WORD)
        self.git('commit', '-qm', 'x')
        self.git('rm', '-qf', 'a.txt')
        self.git('commit', '-qm', 'y')
        head = self.git('rev-parse', 'HEAD').stdout.strip()
        event = self.folder / 'event.json'

        def ci(body, words=WORD):
            event.write_text(json.dumps(body))
            return self.check('--github', GITHUB_ACTIONS='true', GITHUB_EVENT_PATH=str(event), LEAK_WORDS=words)
        self.assertStopped(ci({'before': base, 'after': head, 'repository': {'default_branch': 'main'}}), 'a.txt:1')
        self.assertEqual(ci({'before': base, 'after': head, 'repository': {'default_branch': 'main'}}, words='').returncode, 0)
        self.assertStopped(ci({'before': '0' * 40, 'after': head, 'repository': {'default_branch': 'main'}}), 'a.txt:1')
        self.assertStopped(ci({'before': '0' * 40, 'after': head, 'ref': 'refs/heads/main',
                               'repository': {'default_branch': 'main'}}), 'a.txt:1')
        pull = {'title': 'x', 'body': 'see C:\\Users\\quentin', 'base': {'sha': head}, 'head': {'sha': head, 'ref': 'b'}}
        self.assertStopped(ci({'pull_request': pull}), 'pull request text')


if __name__ == '__main__':
    unittest.main()

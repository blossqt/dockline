"""One offline Windows installer with the same files available to signed update clients."""
from __future__ import annotations

import hashlib
import mmap
import os
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def installer_for(name, repo, version, archive):
    compiler = os.environ.get('ISCC') or shutil.which('ISCC.exe')
    if not compiler:
        raise RuntimeError('Set ISCC to the Inno Setup 6.7 compiler before releasing.')
    app = SimpleNamespace(name=name, repo=repo, exe_name=name + '.exe')
    return build_setup(app, version, archive.parent / name, archive.parent, compiler, archive)[0]


def digest_stream(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(block)
    return h.hexdigest()


def digest_file(path):
    with path.open('rb') as src:
        return path.stat().st_size, digest_stream(src)


def inventory(folder):
    return {p.relative_to(folder): digest_file(p) for p in folder.rglob('*') if p.is_file()}


def expose_archive(setup, archive):
    """Index the embedded, uncompressed payload for existing ZIP-based updaters.

    Inno places its own metadata after the payload. Append just the ZIP directory,
    pointing into the original data. Refuse split archives, ZIP64 or a changed layout.
    """
    with archive.open('rb') as src, setup.open('r+b') as dest:
        with mmap.mmap(src.fileno(), 0, access=mmap.ACCESS_READ) as data, \
                mmap.mmap(dest.fileno(), 0, access=mmap.ACCESS_READ) as image:
            end = struct.unpack_from('<4s4H2IH', data, len(data) - 22)
            magic, disk, start_disk, count, entries, size, start, comment = end
            if (magic != b'PK\x05\x06' or disk or start_disk or comment or count != entries
                    or count == 65535 or start + size != len(data) - 22 or len(image) + size >= 2**32):
                raise ValueError('Expected a single standard ZIP without a comment')
            offset = image.find(data)
            if offset < 0:
                raise ValueError('The installer does not contain an intact update payload')
            directory = bytearray(data[start:])
            at = 0
            for _ in range(count):
                if directory[at:at+4] != b'PK\x01\x02':
                    raise ValueError('Invalid file index')
                pos = struct.unpack_from('<I', directory, at + 42)[0]
                struct.pack_into('<I', directory, at + 42, offset + pos)
                at += 46 + sum(struct.unpack_from('<HHH', directory, at + 28))
            if at != size:
                raise ValueError('Invalid directory length')
            struct.pack_into('<I', directory, size + 16, len(image))
        dest.seek(0, 2)
        dest.write(directory)


def build_setup(app, version, source, output, compiler, archive=None):
    # Single-file releases and existing installers can also be packaged for manual setup.
    if archive is None:
        with tempfile.TemporaryDirectory() as folder:
            payload = Path(folder) / 'package.zip'
            with zipfile.ZipFile(payload, 'w', zipfile.ZIP_DEFLATED) as zf:
                for file in sorted(source.rglob('*')):
                    if file.is_file():
                        zf.write(file, Path(app.name) / file.relative_to(source))
            return build_setup(app, version, source, output, compiler, payload)
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or not (source / app.exe_name).is_file():
        raise ValueError('Missing application or invalid version')
    slug = app.exe_name[:-4]
    output.mkdir(parents=True, exist_ok=True)
    args = dict(Name=app.name, Version=version, Exe=app.exe_name, Slug=slug,
                Repo=app.repo, Archive=archive.resolve(), OutDir=output.resolve(),
                Total=sum(f.stat().st_size for f in source.rglob('*') if f.is_file()))
    subprocess.run([str(compiler), '/Q', *[f'/D{k}={v}' for k, v in args.items()],
                    str(ROOT / 'build' / 'windows.iss')], check=True)
    setup = output / f'{slug}-Setup.exe'
    expose_archive(setup, archive)
    with tempfile.TemporaryDirectory(prefix='suite-setup-') as folder:
        expected = inventory(source)
        with zipfile.ZipFile(setup) as payload:
            indexed = {}
            for entry in payload.infolist():
                if entry.is_dir():
                    continue
                path = Path(entry.filename).relative_to(app.name)
                if path in indexed:
                    raise ValueError('Duplicate package file')
                with payload.open(entry) as stream:
                    indexed[path] = (entry.file_size, digest_stream(stream))
            if indexed != expected:
                raise RuntimeError('Update payload differs from the build')
        # Use an isolated copy without Start menu, uninstall registration or automatic launch.
        dest = Path(folder) / 'Test installation'
        subprocess.run([str(setup.resolve()), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/SP-', '/NORESTART',
                        '/NOCLOSEAPPLICATIONS', '/PORTABLE=1', '/NOICONS', f'/DIR={dest}'],
                       check=True, timeout=240, creationflags=subprocess.CREATE_NO_WINDOW)
        if expected != inventory(dest):
            raise RuntimeError(f'{app.name} setup did not reproduce the release')
    size, digest = digest_file(setup)
    checksum = setup.with_suffix('.exe.sha256')
    checksum.write_text(f'{digest}  {setup.name}\n', encoding='ascii')
    print(f'Verified {setup.name} {version} ({size} bytes)', flush=True)
    return setup, checksum

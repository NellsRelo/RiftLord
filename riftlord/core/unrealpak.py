"""Write and extract paks with Unreal Engine 4.27's own UnrealPak, called in the engine
install (never bundled: the UE EULA governs who may receive engine tools).

    if unrealpak.available():
        unrealpak.write('/path/X.pak', {'OMD/Content/...uasset': b'...', ...})
        data = unrealpak.extracted('/path/Mod.pak', 'Content/Blueprints/BP_X.uasset')

The engine is the one riftlord.core.ueroot finds (shared with pxcook). A written pak is
version 11 (UnrealPak's default), uncompressed, mounted at ../../../ like the game's own.

Extraction is how Rift Lord reads Oodle-compressed paks: 4.27 ships Oodle only as a static
library, which UnrealPak links. Each pak is extracted once into the user's cache, in a
folder named by the pak's path, size and modification time, and read from there.
"""

import hashlib
import os
import shutil
import subprocess
import tempfile
import threading

#: Seconds one pak may take.
TIMEOUT = 600
#: The cache folder (gamepath.scratch) extracted paks are kept in.
EXTRACT_CACHE = 'unrealpak-extract'

_EXTRACT_LOCK = threading.Lock()
#: Extraction folder, or the error message, per pak key, for this process.
_EXTRACTED = {}


def root():
    """The UE 4.27 folder (riftlord.core.ueroot), or None."""
    from riftlord.core import ueroot
    return ueroot.find()


def binary():
    """UnrealPak in the engine install, or None."""
    if not root():
        return None
    name = 'UnrealPak.exe' if os.name == 'nt' else 'UnrealPak'
    folder = 'Win64' if os.name == 'nt' else 'Linux'
    path = os.path.join(root(), 'Engine', 'Binaries', folder, name)
    return path if os.path.isfile(path) else None


def available():
    return binary() is not None


def write(pak_path, files):
    """Write `files` ({entry under the mount point: bytes}) to `pak_path` with UnrealPak."""
    exe = binary()
    if exe is None:
        raise SystemExit('UnrealPak is not built in %s' % root())
    tmp = tempfile.mkdtemp(prefix='unrealpak-')
    try:
        staged = os.path.join(tmp, 'files')
        lines = []
        for entry, data in sorted(files.items()):
            src = os.path.join(staged, *entry.split('/'))
            os.makedirs(os.path.dirname(src), exist_ok=True)
            with open(src, 'wb') as fh:
                fh.write(data)
            lines.append('"%s" "../../../%s"' % (src, entry))
        response = os.path.join(tmp, 'files.txt')
        with open(response, 'w') as fh:
            fh.write('\n'.join(lines) + '\n')
        part = pak_path + '.part'
        got = subprocess.run([exe, part, '-create=' + response], capture_output=True,
                             text=True, errors='replace', timeout=TIMEOUT)
        if got.returncode != 0 or not os.path.isfile(part):
            raise SystemExit('UnrealPak failed (%s): %s' % (got.returncode,
                                                            (got.stdout + got.stderr)[-600:]))
        from riftlord.core import pakguard
        pakguard.replace(part, pak_path)
        return pak_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _pak_key(pak_path):
    st = os.stat(pak_path)
    got = '%s|%d|%d' % (os.path.realpath(pak_path), st.st_size, st.st_mtime_ns)
    return hashlib.sha1(got.encode('utf-8')).hexdigest()[:16]


def _extract(pak_path, key):
    """The folder UnrealPak extracted `pak_path` into (in the cache), or an error message."""
    from riftlord.core import gamepath
    cache = gamepath.scratch(EXTRACT_CACHE)
    done = os.path.join(cache, key)
    if os.path.isdir(done):
        return done
    exe = binary()
    if exe is None:
        return 'Unreal Engine 4.27\'s UnrealPak was not found'
    part = tempfile.mkdtemp(prefix=key + '-', dir=cache)
    try:
        got = subprocess.run([exe, os.path.abspath(pak_path), '-Extract', part],
                             capture_output=True, text=True, errors='replace', timeout=TIMEOUT,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError) as e:
        shutil.rmtree(part, ignore_errors=True)
        return 'UnrealPak could not run: %s' % e
    if got.returncode != 0:
        shutil.rmtree(part, ignore_errors=True)
        tail = (got.stdout + got.stderr).strip().splitlines()[-3:]
        return 'UnrealPak failed (%s): %s' % (got.returncode, ' / '.join(tail))
    try:
        os.rename(part, done)
    except OSError:                       # another process finished the same pak first
        shutil.rmtree(part, ignore_errors=True)
    return done


def extracted(pak_path, rel):
    """The bytes of `rel` (a path under the pak's mount point) from UnrealPak's extraction of
    `pak_path`. Raises pak.UnsupportedCompression, naming the pak, when UnrealPak cannot
    extract it."""
    from riftlord.formats.ue.pak import UnsupportedCompression
    key = _pak_key(pak_path)
    with _EXTRACT_LOCK:
        if key not in _EXTRACTED:
            _EXTRACTED[key] = _extract(pak_path, key)
        got = _EXTRACTED[key]
    folder = got if os.path.isdir(got) else None
    if folder is None:
        raise UnsupportedCompression('%s: %s' % (os.path.basename(pak_path), got))
    path = os.path.join(folder, *rel.split('/'))
    try:
        with open(path, 'rb') as fh:
            return fh.read()
    except OSError:
        raise UnsupportedCompression('%s: UnrealPak did not extract %s'
                                     % (os.path.basename(pak_path), rel)) from None

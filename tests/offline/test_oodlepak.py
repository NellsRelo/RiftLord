"""Offline checks on reading Oodle-compressed paks through the user's UnrealPak
(riftlord.core.unrealpak.extracted) and on skipping paks Rift Lord cannot read.

With UnrealPak built in the engine: an Oodle pak UnrealPak writes reads back byte-identical,
in the root folder and in subfolders, and a second read reuses the cached extraction.
Without UnrealPak (or with it hidden): the pak reports why it is unreadable, a read names the
pak, and the game-file index leaves the pak out so the earlier pak's copy of a file is kept.
A method no reader handles names the pak too.

    python3 tests/offline/test_oodlepak.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix='oodlepak-test-')
# every cache this test touches goes under TMP
os.environ['RIFTLORD_SOURCE_CACHE'] = os.path.join(TMP, 'source-cache')
os.environ['XDG_CACHE_HOME'] = os.path.join(TMP, 'cache')
os.environ['LOCALAPPDATA'] = os.path.join(TMP, 'cache')

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from riftlord.core import gamefiles, gamepath, unrealpak  # noqa: E402
from riftlord.formats.ue import pak, pakv4  # noqa: E402

checks = []


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))


FILES = {'OMD/Content/Test/BP_Root.uasset': b'BlueprintGeneratedClass root ' * 5000,
         'OMD/Content/Test/Sub/BP_Deep.uasset': b'UserDefinedStruct deep ' * 7000,
         'OMD/Content/Test/Sub/BP_Deep.uexp': bytes(range(256)) * 300}


def oodle_pak(path, files):
    """`files` written by UnrealPak with Oodle compression, mounted at ../../../."""
    staged = os.path.join(TMP, 'staged-' + os.path.basename(path))
    lines = []
    for entry, data in files.items():
        src = os.path.join(staged, *entry.split('/'))
        os.makedirs(os.path.dirname(src), exist_ok=True)
        with open(src, 'wb') as fh:
            fh.write(data)
        lines.append('"%s" "../../../%s"' % (src, entry))
    response = os.path.join(TMP, os.path.basename(path) + '.txt')
    with open(response, 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    got = subprocess.run([unrealpak.binary(), path, '-create=' + response, '-compress',
                          '-compressionformats=Oodle'], capture_output=True, text=True,
                         timeout=unrealpak.TIMEOUT)
    if got.returncode != 0 or not os.path.isfile(path):
        raise SystemExit('UnrealPak could not write the Oodle pak: %s'
                         % (got.stdout + got.stderr)[-400:])


def stored(p, entry):
    """The pak's own key for `entry` (a v11 index may double the slash before a name)."""
    for k in p.files:
        if k.replace('//', '/') == '../../../' + entry:
            return k
    return None


def hide_unrealpak():
    real = unrealpak.binary
    unrealpak.binary = lambda: None
    unrealpak._EXTRACTED.clear()
    return real


def main():
    if not unrealpak.available():
        # no Oodle pak can be made without UnrealPak; the backend is optional
        print('SKIP  UnrealPak is not built in %s' % unrealpak.root())
        shutil.rmtree(TMP, ignore_errors=True)
        return 0
    paks = os.path.join(TMP, 'Paks')
    os.makedirs(paks)
    shipped = os.path.join(paks, 'pakchunk0-WindowsNoEditor.pak')
    pakv4.write(shipped, {'OMD/Content/Test/BP_Root.uasset': b'shipped copy'})
    mod = os.path.join(paks, 'zz_OodleMod.pak')

    oodle_pak(mod, FILES)
    p = pak.Pak(mod)
    check('UnrealPak writes a pak naming Oodle', 'Oodle' in p.methods, p.methods)
    check('an Oodle pak is readable while UnrealPak is', p.unreadable() is None,
          p.unreadable())
    bad = [e for e, data in FILES.items() if p.read_file(stored(p, e)) != data]
    check('every Oodle entry reads back byte-identical', not bad, bad)
    cache = gamepath.scratch(unrealpak.EXTRACT_CACHE)
    folders = os.listdir(cache)
    unrealpak._EXTRACTED.clear()
    again = pak.Pak(mod).read_file(stored(p, 'OMD/Content/Test/BP_Root.uasset'))
    check('a second process reuses the cached extraction',
          again == FILES['OMD/Content/Test/BP_Root.uasset']
          and sorted(os.listdir(cache)) == sorted(folders) and len(folders) == 1, folders)

    # without UnrealPak: the pak says why, a read names it, the index leaves it out
    real = hide_unrealpak()
    try:
        p = pak.Pak(mod)
        why = p.unreadable()
        check('without UnrealPak the pak says it needs UnrealPak',
              why and 'Oodle' in why and 'UnrealPak' in why, why)
        try:
            p.read_file(stored(p, 'OMD/Content/Test/BP_Root.uasset'))
            check('without UnrealPak a read names the pak', False, 'read succeeded')
        except pak.UnsupportedCompression as e:
            check('without UnrealPak a read names the pak',
                  str(e).startswith('zz_OodleMod.pak: '), str(e))
        real_root = gamefiles._root
        gamefiles._root = lambda: paks
        gamefiles._index = None
        gamefiles._open.clear()
        try:
            index = gamefiles.index(refresh=True)
            check('the index leaves the unreadable pak out',
                  'zz_OodleMod.pak' in gamefiles.SKIPPED
                  and 'zz_OodleMod.pak' not in set(index.values()), gamefiles.SKIPPED)
            got = gamefiles.read('../../../OMD/Content/Test/BP_Root.uasset')
            check('the earlier pak\'s copy of the file is kept', got == b'shipped copy', got[:20])
        finally:
            gamefiles._root = real_root
            gamefiles._index = None
            gamefiles._open.clear()
    finally:
        unrealpak.binary = real
        unrealpak._EXTRACTED.clear()

    # a method no reader handles names the pak
    p = pak.Pak(mod)
    p.methods = ['None' if m == 'None' else ('Gzip' if m else m) for m in p.methods]
    try:
        p.read_file(stored(p, 'OMD/Content/Test/BP_Root.uasset'))
        check('an unknown method names the pak', False, 'read succeeded')
    except pak.UnsupportedCompression as e:
        check('an unknown method names the pak',
              str(e).startswith('zz_OodleMod.pak: ') and 'Gzip' in str(e), str(e))
    check('an unknown method makes the pak unreadable', p.unreadable() and 'Gzip' in
          p.unreadable(), p.unreadable())

    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print('%s  %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': %r' % (detail,)))
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

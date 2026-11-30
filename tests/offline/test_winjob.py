"""Offline checks on riftlord.core.winjob, on Windows (or the Windows Python under Wine; off
Windows it says so and passes):

a contained child dies when the process that contained it is killed outright; a child over
its memory ceiling gets MemoryError (not checkable under Wine, which does not enforce it);
what a contained child started is killed when it ends.

    python tests/offline/test_winjob.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from riftlord.core import winjob  # noqa: E402

checks = []

#: A process that touches a heartbeat file every 0.1 s.
BEAT = r'''
import sys, time
while True:
    with open(sys.argv[1], 'w') as fh:
        fh.write(str(time.time()))
    time.sleep(0.1)
'''
#: Contains a heartbeat child, says so, and waits to be killed.
PARENT = r'''
import subprocess, sys, time
sys.path.insert(0, sys.argv[1])
from riftlord.core import winjob
child = subprocess.Popen([sys.executable, '-c', sys.argv[3], sys.argv[2]])
print('contained' if winjob.contain(child) else 'refused', flush=True)
time.sleep(120)
'''
#: Starts a heartbeat grandchild, then exits.
SPAWNER = r'''
import subprocess, sys, time
subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[1]])
time.sleep(1.0)
'''
ALLOCATE = r'''
try:
    block = bytearray(400 << 20)
    print('allocated')
except MemoryError:
    print('memoryerror')
'''


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))


def under_wine():
    """Whether this Windows Python runs under Wine (its ntdll exports wine_get_version)."""
    import ctypes
    try:
        return hasattr(ctypes.WinDLL('ntdll'), 'wine_get_version')
    except OSError:
        return False


def beating(path, seconds=1.5):
    """Whether the heartbeat file changes within `seconds`."""
    try:
        before = os.path.getmtime(path), open(path).read()
    except OSError:
        before = None
    time.sleep(seconds)
    try:
        return (os.path.getmtime(path), open(path).read()) != before
    except OSError:
        return False


def main():
    if not winjob.WINDOWS:
        print('SKIP  not Windows: job objects are Windows only')
        return 0
    tmp = tempfile.mkdtemp(prefix='winjob-test-')
    try:
        beat = os.path.join(tmp, 'beat-1')
        parent = subprocess.Popen([sys.executable, '-c', PARENT, ROOT, beat, BEAT],
                                  stdout=subprocess.PIPE, text=True)
        said = parent.stdout.readline().strip()
        check('the child is contained', said == 'contained', said)
        check('the contained child runs', beating(beat))
        parent.kill()                         # TerminateProcess: no cleanup in the parent
        parent.wait(timeout=30)
        time.sleep(0.5)
        check('it dies when its container is killed outright', not beating(beat))

        if under_wine():
            # Wine 11 accepts JOB_OBJECT_LIMIT_PROCESS_MEMORY and does not enforce it
            print('SKIP  the memory ceiling: Wine does not enforce job memory limits')
        else:
            child = subprocess.Popen([sys.executable, '-c', ALLOCATE], stdout=subprocess.PIPE,
                                     text=True)
            winjob.contain(child, memory_limit=200 << 20)
            out = child.communicate(timeout=60)[0].strip()
            check('a child over its memory ceiling gets MemoryError', out == 'memoryerror', out)

        beat = os.path.join(tmp, 'beat-2')
        spawner = subprocess.Popen([sys.executable, '-c', SPAWNER, beat, BEAT])
        winjob.contain(spawner)
        spawner.wait(timeout=60)
        time.sleep(0.5)
        check('what it started dies when it ends', not beating(beat))
    finally:
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print('%s  %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': %r' % (detail,)))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

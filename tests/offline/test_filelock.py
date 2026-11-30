"""Offline checks on riftlord.core.filelock between two real processes, on whichever platform
runs it (the gate on Linux; the Windows Python under Wine for the msvcrt path):

a held lock refuses a second process; the holder's text stays readable to it; unlocking
frees it; a holder that dies frees it; a waiting lock() gets it once the holder lets go.

    python3 tests/offline/test_filelock.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from riftlord.core import filelock  # noqa: E402

checks = []

CHILD = r'''
import sys, time
sys.path.insert(0, sys.argv[1])
from riftlord.core import filelock
fh = open(sys.argv[2], 'a+')
mode = sys.argv[3]
if mode == 'try':
    got = filelock.try_lock(fh)
    fh.seek(0)
    print('locked' if got else 'refused', fh.read().strip())
elif mode == 'hold':
    filelock.lock(fh)
    fh.seek(0); fh.truncate(); fh.write('child holder\n'); fh.flush()
    print('holding', flush=True)
    time.sleep(float(sys.argv[4]))
elif mode == 'wait':
    t = time.time()
    filelock.lock(fh)
    print('got after %.1f' % (time.time() - t))
'''


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))


def child(path, *args, wait=True):
    cmd = [sys.executable, '-c', CHILD, ROOT, path] + list(args)
    if wait:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)


def main():
    tmp = tempfile.mkdtemp(prefix='filelock-test-')
    try:
        path = os.path.join(tmp, 'slot.lock')
        fh = open(path, 'a+')
        check('a free lock is taken', filelock.try_lock(fh))
        fh.seek(0)
        fh.truncate()
        fh.write('parent holder\n')
        fh.flush()
        got = child(path, 'try')
        check('a held lock refuses another process', got.startswith('refused'), got)
        check('the holder\'s text stays readable', got.endswith('parent holder'), got)
        filelock.unlock(fh)
        got = child(path, 'try')
        check('unlocking frees it', got.startswith('locked'), got)

        holder = child(path, 'hold', '1.5', wait=False)
        check('a child takes it', holder.stdout.readline().strip() == 'holding')
        check('the parent is refused while the child holds it', not filelock.try_lock(fh))
        t = time.time()
        filelock.lock(fh)
        waited = time.time() - t
        holder.wait(timeout=30)
        check('a waiting lock() gets it once the holder exits', 0.3 < waited < 20, waited)
        filelock.unlock(fh)

        holder = child(path, 'hold', '60', wait=False)
        holder.stdout.readline()
        holder.kill()
        holder.wait(timeout=30)
        deadline = time.time() + 10           # Windows frees a dead process's locks soon after
        while not filelock.try_lock(fh) and time.time() < deadline:
            time.sleep(0.2)
        check('a killed holder frees it', time.time() < deadline)
        filelock.unlock(fh)
        fh.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print('%s  %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': %r' % (detail,)))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

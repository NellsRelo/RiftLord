"""Exclusive locks on an open file between processes: flock on Linux and macOS, msvcrt byte
locks on Windows.

    fh = open(path, 'a+')
    if filelock.try_lock(fh):       # or filelock.lock(fh) to wait
        ...
        filelock.unlock(fh)
        fh.close()

A lock is dropped when its process dies, on every platform. Windows locks a byte range and
refuses other processes' reads of it, so the lock is taken on one byte at LOCK_OFFSET, far
past any text the lock file holds: other processes can still read who holds it.
"""

import os
import time

WINDOWS = os.name == 'nt'
#: The byte Windows locks (a region past the end of a file can be locked).
LOCK_OFFSET = 1 << 30
#: Seconds between tries while waiting for a Windows lock.
POLL = 0.25

if WINDOWS:
    import msvcrt
else:
    import fcntl


def _win(fh, mode):
    """msvcrt.locking on the lock byte; the file is left at its start."""
    fh.flush()
    os.lseek(fh.fileno(), LOCK_OFFSET, os.SEEK_SET)
    try:
        msvcrt.locking(fh.fileno(), mode, 1)
    finally:
        fh.seek(0)


def try_lock(fh):
    """Take the lock if it is free: True, or False when another process holds it."""
    try:
        if WINDOWS:
            _win(fh, msvcrt.LK_NBLCK)
        else:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def lock(fh):
    """Take the lock, waiting while another process holds it."""
    if not WINDOWS:
        fcntl.flock(fh, fcntl.LOCK_EX)
        return
    while not try_lock(fh):
        time.sleep(POLL)


def unlock(fh):
    """Drop the lock (closing the file drops it too; on Windows only eventually)."""
    try:
        if WINDOWS:
            _win(fh, msvcrt.LK_UNLCK)
        else:
            fcntl.flock(fh, fcntl.LOCK_UN)
    except OSError:
        pass

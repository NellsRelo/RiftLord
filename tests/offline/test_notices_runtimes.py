"""Offline checks on tools/notices.py's compiler runtimes: every runtime's licence is on the
allow-list and its licence texts are in tools/licenses; every Rust target names known
runtimes; linked_runtimes reads MSVC, MinGW-w64, LLVM and GCC from made-up PE and ELF bytes.

    python tests/offline/test_notices_runtimes.py
"""
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import notices  # noqa: E402

checks = []


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))


def pe(rich, *strings):
    """A PE file's first bytes: the DOS header pointing at 0x100, a Rich header or not."""
    head = bytearray(0x100)
    head[:2] = b'MZ'
    struct.pack_into('<I', head, 0x3c, 0x100)
    if rich:
        head[0xc0:0xc4] = b'Rich'
    return bytes(head) + b'PE\0\0' + b'\0'.join(strings)


def found(data):
    with tempfile.NamedTemporaryFile(delete=False) as fh:
        fh.write(data)
    try:
        return notices.linked_runtimes(fh.name)
    finally:
        os.unlink(fh.name)


def main():
    for key, (name, licence, files) in notices.RUNTIMES.items():
        check('%s: licence allowed' % name, notices.allowed(licence), licence)
        missing = [f for f in files if not notices._read(f)]
        check('%s: licence texts present' % name, not missing, missing)
    for target, keys in notices.TARGET_RUNTIMES.items():
        check('%s: runtimes known' % target, set(keys) <= set(notices.RUNTIMES), keys)
    check('MSVC (Rich header)', found(pe(True)) == ['msvc'], found(pe(True)))
    check('MinGW-w64 and LLVM', found(pe(False, b'Mingw-w64 runtime failure:', b'NSt3__1'))
          == ['mingw', 'llvm'])
    check('no runtime in a bare PE', found(pe(False)) == [])
    elf = b'\x7fELF' + b'\0' * 60
    check('GCC linked in', found(elf + b'N9__gnu_cxx' + b'\0') == ['gcc'])
    check('GCC loaded as libstdc++.so', found(elf + b'libstdc++.so.6\0N9__gnu_cxx') == [])
    failed = [c for c in checks if not c[1]]
    for name, ok, detail in checks:
        print('%s  %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': %r' % (detail,)))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

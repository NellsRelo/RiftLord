"""recastgen-upstream gives the same walkable graph on every platform: it is run on a fixed
generated level (a stepped terrain, boxes and a ramp, all at whole-unit heights so the input
file is the same bytes everywhere) for two agents, and each output's SHA-256 must be the one
the Linux build gives. A Windows build that differs would give Windows players different
enemy paths.

    python tests/offline/test_recastgen_parity.py [--binary PATH] [--print]

Default binary: the frozen app's native/ copy or ~/.cache's build (recastgen.binary). --print
writes the hashes this binary gives (for updating EXPECTED after a deliberate change).
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from riftlord.build.navigation import recastgen  # noqa: E402

#: (radius, step, height) per agent: navregen's two smallest.
AGENTS = [(35.0, 45.0, 180.0), (60.0, 45.0, 200.0)]
#: SHA-256 of the input file and of each agent's output, from the Linux build
#: (recastnavigation v1.6.0, g++ -O2).
EXPECTED = {
    'input': ['428f606165c32706f081a766e430d2706391a8199187273ef93965ca6bd8f849',
              'e12daf0e3c22ca9f591d91ef51f8466d0017c9633e597b68c91c58b5dc9d6b1f'],
    'output': ['12f87b8f85666b91d2d5dda159e0e453302d4762f035fb0668a46e653f0c0849',
               '56d0e8e347f71f345a37dfcca5c9b86a83a055c518a2bd8c69e6d5f827518b16'],
}
#: The terrain: CELLS x CELLS quads of SIZE uu.
CELLS, SIZE = 48, 100


def level():
    """(verts, tris) of the fixed level, in UE space."""
    verts, tris = [], []

    def quad(a, b, c, d):
        n = len(verts)
        verts.extend([a, b, c, d])
        tris.extend([(n, n + 2, n + 1), (n, n + 3, n + 2)])         # clockwise from above, as UE

    def height(i, j):                                 # terraces of 0..60 uu, whole units
        return float(((i * 7 + j * 13) // 9 % 4) * 20)

    half = CELLS * SIZE // 2
    for i in range(CELLS):
        for j in range(CELLS):
            x0, y0 = i * SIZE - half, j * SIZE - half
            z = height(i, j)
            quad((x0, y0, z), (x0 + SIZE, y0, z), (x0 + SIZE, y0 + SIZE, z), (x0, y0 + SIZE, z))
    for (x0, y0, x1, y1, top) in [(-900, -900, -300, -300, 250), (400, -200, 700, 900, 400),
                                  (-1800, 1200, -1200, 1500, 120)]:
        quad((x0, y0, top), (x1, y0, top), (x1, y1, top), (x0, y1, top))        # lid
        for (ax, ay, bx, by) in [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1),
                                 (x0, y1, x0, y0)]:
            quad((ax, ay, 0.0), (bx, by, 0.0), (bx, by, top), (ax, ay, top))      # side
    quad((1000.0, -1600.0, 0.0), (1600.0, -1600.0, 300.0), (1600.0, -1000.0, 300.0),
         (1000.0, -1000.0, 0.0))                                                  # ramp
    return np.array(verts, float), np.array(tris, np.int64)


def sha(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--binary', help='the recastgen-upstream to check')
    ap.add_argument('--print', action='store_true', help='print this binary\'s hashes')
    args = ap.parse_args(argv)
    try:
        exe = args.binary or recastgen.binary('upstream')
    except SystemExit as exc:
        print('SKIP  %s' % exc)
        return 0
    verts, tris = level()
    walk = np.ones(len(tris), bool)
    tmp = tempfile.mkdtemp(prefix='recastgen-parity-')
    got = {'input': [], 'output': []}
    try:
        for n, agent in enumerate(AGENTS):
            src, dst = os.path.join(tmp, 'in%d.bin' % n), os.path.join(tmp, 'out%d.bin' % n)
            recastgen.write_input(src, verts, tris, walk, agent)
            done = subprocess.run([exe, src, dst], capture_output=True, text=True)
            if done.returncode:
                print('FAIL  recastgen exit %d: %s' % (done.returncode, done.stderr.strip()))
                return 1
            got['input'].append(sha(src))
            got['output'].append(sha(dst))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if args.print:
        print(got)
        return 0
    failed = 0
    for kind in ('input', 'output'):
        for n, agent in enumerate(AGENTS):
            ok = got[kind][n] == EXPECTED[kind][n]
            failed += not ok
            print('%s  %s for agent %s %s' % ('PASS' if ok else 'FAIL', kind, agent,
                                              'matches Linux' if ok else
                                              'differs: %s' % got[kind][n]))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

"""Offline checks: on a level from scratch, a floor under another floor it connects to is
kept (navsurffloors.cover LAYER_GAP, 2026-11-29).

The cover joins every piece a walker can step between into one surface, and kept one
height per cell of a surface: the highest. A tunnel that runs under the room its stairs
climb to is joined to that room, so its floor under the room vanished. Mirror Image's
probe G failed its bake on it: "Path Point 157 ... is not on floor enemies can walk".

The plan: a floor at z -600 from x -2400 to 2400 (the tunnel), Stairs_4x_4_SB climbing
+x from x -1200 to 0 over it, and a floor at z 0 from x 0 to 2400 over the tunnel.

    python3 test_scratch_layers.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from riftlord.mapeditor import scratch  # noqa: E402
from riftlord.build.navigation import navsurffloors  # noqa: E402

checks = []


def check(ok, text):
    checks.append(ok)
    print('  %s  %s' % ('PASS' if ok else 'FAIL', text))


def at(x, y, z, yaw=0.0):
    import math
    c, s = round(math.cos(math.radians(yaw)), 9), round(math.sin(math.radians(yaw)), 9)
    return [c, s, 0.0, 0.0, -s, c, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, x, y, z, 1.0]


PLAN = {'level': 'Scenario_01', 'scratch': {'version': 1, 'base': 'Scenario_01', 'name': 'Test'},
        'added': [
            {'name': 'Floor_RB_4x4_C', 'kind': 'kit', 'matrix': at(x, 0, -600)}
            for x in (-2400, -1200, 0, 1200)] + [
            {'name': 'Stairs_4x_4_SB', 'kind': 'mesh', 'matrix': at(-1200, 0, -600, 90.0)},
            {'name': 'Floor_RB_4x4_C', 'kind': 'kit', 'matrix': at(0, 0, 0)},
            {'name': 'Floor_RB_4x4_C', 'kind': 'kit', 'matrix': at(1200, 0, 0)}]}


def centre(q):
    return [sum(v[k] for v in q) / len(q) for k in range(3)]


def main():
    quads = scratch.cover(PLAN)
    under = [q for q in quads if 0 < centre(q)[0] < 2400 and abs(centre(q)[2] + 600) < 30]
    over = [q for q in quads if 0 < centre(q)[0] < 2400 and abs(centre(q)[2]) < 30]
    check(len(under) >= 16, 'the tunnel floor under the upper floor is kept (%d quads)' % len(under))
    check(len(over) >= 16, 'the upper floor is kept (%d quads)' % len(over))
    up = [q for q in quads if -1200 < centre(q)[0] < 0 and centre(q)[2] > -500]
    check(bool(up), 'the cover runs up the stairs (%d quads over x -1200..0 above -500)' % len(up))
    # quads of one layer agree on shared corners; no quad mixes the two layers
    mixed = [q for q in quads if max(v[2] for v in q) - min(v[2] for v in q) > navsurffloors.LAYER_GAP]
    check(not mixed, 'no quad spans both layers (%d)' % len(mixed))
    # a decorative floor a few uu over another still gives one floor per cell
    two = navsurffloors.cover([([0, 0, -50], [600, 600, 0], False, 0.0),
                               ([0, 0, -30], [600, 600, 20], False, 0.0)], cell=300.0)
    check(len(two) == 4, 'two coincident sheets 20 apart still give one floor (%d quads)' % len(two))
    # the same plan turned 180 degrees: its stairs climb toward -x and must still join the
    # floor at their top (the cover's join test lost a slope's flip)
    turned = {'level': PLAN['level'], 'scratch': PLAN['scratch'], 'added': [
        dict(a, matrix=at(-a['matrix'][12] - (1200 if a['kind'] == 'kit' else 0),
                          -a['matrix'][13] - (1200 if a['kind'] == 'kit' else 0),
                          a['matrix'][14], (90.0 + 180.0) if a['kind'] == 'mesh' else 0.0))
        for a in PLAN['added']]}
    quads = scratch.cover(turned)
    top = [v[2] for q in quads for v in q if abs(v[0]) < 1 and abs(centre(q)[2]) < 200]
    check(bool(top) and max(top) - min(top) <= navsurffloors.STEP,
          'turned: the stairs\' top and the floor beside it share their edge (heights %s)'
          % sorted({round(z) for z in top}))
    print('%d checks, %d failed' % (len(checks), checks.count(False)))
    return 0 if all(checks) else 1


if __name__ == '__main__':
    sys.exit(main())

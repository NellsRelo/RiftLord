"""Offline checks: on a level from scratch, plain stair and floor meshes are walked like
the same meshes on a shipped level (scratch._walkable, 2026-11-29).

Before, the scratch cover took only kit and Fab pieces, so a Stairs_4x_4_SB placed as a
plain mesh between two floors left a gap no route could cross (Mirror Image's Big Stairs
failed its bake: "Path Point ... is not on floor enemies can walk").

The plan: a Floor_RB_4x4 kit floor at z -600 (x -1200..0), a Stairs_4x_4_SB mesh climbing
+x from x 0 (turned 90: it climbs toward its local -y), a Floor_RB_4x4 at z 0 (x 1200..2400),
and a Floor_2x2 mesh at z 0 beside the upper floor (x 2400..3000).

    python3 test_scratch_meshes.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from riftlord.mapeditor import scratch  # noqa: E402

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
            {'name': 'Floor_RB_4x4_C', 'kind': 'kit', 'matrix': at(-1200, 0, -600)},
            {'name': 'Stairs_4x_4_SB', 'kind': 'mesh', 'matrix': at(0, 0, -600, 90.0)},
            {'name': 'Floor_RB_4x4_C', 'kind': 'kit', 'matrix': at(1200, 0, 0)},
            {'name': 'Floor_2x2', 'kind': 'mesh', 'matrix': at(2400, 0, 0)},
            {'name': 'Barrel_01', 'kind': 'mesh', 'matrix': at(-600, 600, -600)},
        ]}


def main():
    boxes = scratch.floor_boxes(PLAN)
    slopes = [b for b in boxes if b[2]]
    flats = [b for b in boxes if not b[2]]
    check(len(slopes) == 1, 'the stair mesh is one sloped floor box (%d)' % len(slopes))
    if slopes:
        lo, hi = slopes[0][0], slopes[0][1]
        check(abs(lo[0]) < 15 and abs(hi[0] - 1200) < 15 and hi[2] - lo[2] > 500,
              'it spans x 0..1200 and rises 600 (x %.0f..%.0f, z %.0f..%.0f)'
              % (lo[0], hi[0], lo[2], hi[2]))
    check(len(flats) == 3, 'two kit floors and the Floor_2x2 mesh are flat floor (%d)' % len(flats))
    check(not any(b for b in boxes if b[0][1] > 500 and b[0][0] < -500),
          'a plain decoration mesh (Barrel_01) is not floor')
    quads = scratch.cover(PLAN)
    zs = sorted(sum(v[2] for v in q) / len(q) for q in quads
                if 0 < sum(v[0] for v in q) / len(q) < 1200)
    check(bool(zs) and zs[0] < -300 and zs[-1] > -300,
          'the cover runs up the stairs (%d quads over them, z %s)'
          % (len(zs), ', '.join('%.0f' % z for z in zs[:6])))
    over_mesh_floor = [q for q in quads if 2400 < sum(v[0] for v in q) / len(q) < 3000]
    check(bool(over_mesh_floor), 'the Floor_2x2 mesh is covered (%d quads)' % len(over_mesh_floor))
    print('%d checks, %d failed' % (len(checks), checks.count(False)))
    return 0 if all(checks) else 1


if __name__ == '__main__':
    sys.exit(main())

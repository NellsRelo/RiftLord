"""Offline checks on vertex paint (riftlord/build/world/vertexpaint.py) and the viewport's
weathering descriptions (riftlord/mapeditor/surfacelook.py): a level placement painted by
the plan carries one colour on every LOD of its mesh, its lightmap Guid kept; a placement
that shipped painted is repainted; a channel the plan leaves unset keeps, vertex by vertex,
the placement's own paint or its mesh's own colours; foliage and removed pieces are left
alone; the plan keeps the paint when saved; the rock, wall and prop masters are described
as their shaders blend, and each master's paint channels by what they give.

    python3 test_vertexpaint.py
"""
import os
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from riftlord.build import apply as applier  # noqa: E402
from riftlord.build.navigation import navpatch  # noqa: E402
from riftlord.build.world import vertexpaint  # noqa: E402
from riftlord.formats.omd3 import omd3level  # noqa: E402
from riftlord.formats.ue.uassetio import Package  # noqa: E402
from riftlord.mapeditor import leveldata, surfacelook  # noqa: E402
from riftlord.terrainkit import sources  # noqa: E402

LAVA, ICE = 'Scenario_06', 'Scenario_Ice_02'
#: The Lava Pits: an unpainted Big_Stone_03_A in _Environment, and a foliage piece
ROCK, FOLIAGE = 1835, 2318
BLUE = [0.1, 0.3, 1.0, 1.0]
checks = []


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))


def tail_of(level_pkg, export):
    info, uexp, hdr = omd3level._load(level_pkg)
    a, b = sources._tail(info, uexp, hdr, export - 1)
    return uexp[a:b]


rock = next(p for p in leveldata.level(LAVA)['pieces'] if p['id'] == ROCK)
counts = vertexpaint.lod_vertices(rock['mesh'])
check('Big_Stone_03_A has four LODs', counts == [3302, 1779, 973, 541], counts)

env = leveldata.level(LAVA)['subPackages']['Environment']
old = tail_of(env, rock['export'])
have, end = vertexpaint.entries(old)
check('the shipped placement carries LOD 0 only, unpainted',
      len(have) == 1 and have[0][1] & 1 and end == len(old), have)
new = vertexpaint.painted_tail(old, counts, BLUE)
got, end2 = vertexpaint.entries(new)
check('painted, it carries every LOD, its LOD 0 Guid kept, the rest zero',
      len(got) == 4 and got[0][2] == have[0][2] and all(g[2] == b'\0' * 16 for g in got[1:])
      and end2 == len(new), [(g[0], g[1]) for g in got])
cols = sources.override_colours(new, 0, len(new))
check('LOD 0 reads back blue on every vertex',
      cols is not None and len(cols) == 3302 and (cols == [26, 76, 255, 255]).all(),
      None if cols is None else cols[:2].tolist())

ice_pkg = leveldata.level(ICE)['subPackages']['persistent']
ice_rock = next(p for p in leveldata.level(ICE)['pieces']
                if p['mesh'] == 'Big_Stone_03_A' and p.get('sub') == 'persistent')
shipped = tail_of(ice_pkg, ice_rock['export'])
again = vertexpaint.painted_tail(shipped, counts, BLUE)
check('a placement that shipped painted is repainted, same size',
      len(again) == len(shipped) and
      (sources.override_colours(again, 0, len(again)) == [26, 76, 255, 255]).all())

#: Icebound Mine's WallBrokenA_SM 2873 (_Castle), hand painted: 1,117 colours over its vertices
WALL = 2873
wall = next(p for p in leveldata.level(ICE)['pieces'] if p['id'] == WALL)
wtail = tail_of(leveldata.level(ICE)['subPackages']['Castle'], wall['export'])
was_px = sources.override_colours(wtail, 0, len(wtail))
one = vertexpaint.painted_tail(wtail, vertexpaint.lod_vertices(wall['mesh']), [None, None, 1.0, None],
                               vertexpaint.mesh_colours(wall['mesh']))
now_px = sources.override_colours(one, 0, len(one))
check('an unset channel keeps the shipped paint vertex by vertex, the set one is even',
      now_px is not None and len(now_px) == len(was_px) and (now_px[:, 2] == 255).all()
      and (now_px[:, [0, 1, 3]] == was_px[:, [0, 1, 3]]).all()
      and len({tuple(c) for c in was_px.tolist()}) > 1000, len({tuple(c) for c in was_px.tolist()}))

#: Orc_Decor3C (The Lava Pits, _Environment) carries its own colours, red on every vertex
DECOR = 2111
decor = next(p for p in leveldata.level(LAVA)['pieces'] if p['id'] == DECOR)
own = vertexpaint.mesh_colours(decor['mesh'])
check('Orc_Decor3C carries its own colours on all four LODs',
      own and len(own) == 4 and all(o is not None for o in own))
dtail = tail_of(env, decor['export'])
dnew = vertexpaint.painted_tail(dtail, vertexpaint.lod_vertices(decor['mesh']),
                                [None, 1.0, None, None], own)
dpx = sources.override_colours(dnew, 0, len(dnew))
check('painting one channel keeps the mesh\'s own on the others',
      dpx is not None and (dpx == [255, 255, 0, 255]).all(), None if dpx is None else dpx[:2])
lava_paint = surfacelook.paint(LAVA)
check('the viewport reads a mesh\'s own colours for a placement with no paint',
      lava_paint.get(str(DECOR)) == [1.0, 0.0, 0.0, 1.0], lava_paint.get(str(DECOR)))

plan = {'level': LAVA, 'removed': [], 'look': {'vertexPaint': {
    str(ROCK): BLUE, str(FOLIAGE): BLUE, '999999': BLUE}}}
edits = vertexpaint.level_edits(LAVA, plan)
check('the plan paints the rock in _Environment, not the foliage',
      edits == {'Environment': {rock['export']: (BLUE, 'Big_Stone_03_A')}}, edits)
check('a removed rock is not painted',
      vertexpaint.level_edits(LAVA, dict(plan, removed=[ROCK])) == {})
sub = applier.sublevel_edits(LAVA, plan)
check('the sublevel edits carry it', sub.get('Environment', {}).get('vertexPaint')
      == {rock['export']: (BLUE, 'Big_Stone_03_A')}, sorted(sub))

files = navpatch.fetch_map(env, tempfile.mkdtemp(prefix='vpaint-', dir='/mnt/2tb_pro_a/tmp'))
with open(files['.umap'], 'rb') as fh:
    ua = fh.read()
with open(files['.uexp'], 'rb') as fh:
    ux = fh.read()
out_a, out_x, report = applier.apply_to_sublevel(ua, ux, 'Test_Environment', sub['Environment'])
check('the sublevel build notes it', any('vertex painted' in n for n in report['notes'])
      and not report['skipped'], report)
pkg = Package(out_a, out_x)
pkg.load_payloads()
data = bytes(pkg.exports[rock['export'] - 1]['data'])
before = Package(ua, ux)
before.load_payloads()
grown = len(data) - len(bytes(before.exports[rock['export'] - 1]['data']))
check('the written package grows by the four colour buffers',
      grown == sum(counts) * 4 + 3 * (2 + 16 + 1 + 2 + 16) + (1 + 2 + 16), grown)
check('no other export changed size',
      all(len(bytes(a['data'])) == len(bytes(b['data']))
          for i, (a, b) in enumerate(zip(pkg.exports, before.exports)) if i != rock['export'] - 1))

was = leveldata.PLANS
leveldata.PLANS = tempfile.mkdtemp(prefix='vpaint-plans-', dir='/mnt/2tb_pro_a/tmp')
try:
    leveldata.save_plan(LAVA, dict(leveldata.empty_plan(LAVA), look={'vertexPaint': {
        str(ROCK): [2, 0.5, -1, 1], str(DECOR): [None, 0.25, None, None],
        str(FOLIAGE): [None, None, None, None], 'x': 'bad'}}, added=[
        {'kind': 'mesh', 'name': 'Big_Stone_03_A', 'matrix': rock['matrix'], 'vertexPaint': BLUE}]))
    saved = leveldata.load_plan(LAVA)
finally:
    leveldata.PLANS = was
check('a saved plan keeps the paint, clamped',
      saved['look'].get('vertexPaint') == {str(ROCK): [1.0, 0.5, 0.0, 1.0],
                                           str(DECOR): [None, 0.25, None, None]}
      and saved['added'][0].get('vertexPaint') == BLUE, (saved['look'], saved['added']))

d = surfacelook.describe('BigStone_03A_Lava_WS_INST')
check('a lava rock weathers as rock: snow on top and all over (1 - B), sand tinted by '
      'its own SandTint', d and d['family'] == 'Master_Terrain_Rock' and d['snow']['all'] == '1-b'
      and d['snow']['power'] == 10.0 and d['sand']['mpcColour'] is None, d)
d = surfacelook.describe('ColumnA_CastStone_INST')
check('a wall weathers with stone colour and sand by SandBlend', d and d['stone']
      and d['sand']['up'] == 'blend', d)
ch = surfacelook.channels('BigStone_03A_Lava_WS_INST')
check('rock paint: R snow and sand on top at 1, G ice at 0, B all over at 0, A moss at 1',
      ch == {'r': {'low': [], 'high': ['Snow and sand on top']}, 'g': {'low': ['Ice'], 'high': []},
             'b': {'low': ['Snow and sand all over'], 'high': []},
             'a': {'low': [], 'high': ['Moss']}}, ch)
ch = surfacelook.channels('StoneFloors_MP_Patterns_01_INST')
check('a mesh-paint floor names its four layers by their textures',
      ch and ch['r'] == {'low': ['StoneFloors_Pattern_11_BC'], 'high': ['StoneFloors_Pattern_02_BC']}
      and ch['g']['high'] == ['StoneFloors_Pattern_03_BC'], ch)
ch = surfacelook.channels('Lava_01_Inst')
check('lava paint picks its glow layers', ch and ch['b'] == {'low': ['EM_3 glow'],
                                                             'high': ['EM_1 glow']}, ch)
ch = surfacelook.channels('Orc_Decor3_INST')
check('a prop splits B: snow all over at 0, sand all over at 1, and reads no A',
      ch and ch['b'] == {'low': ['Snow all over'], 'high': ['Sand all over']} and 'a' not in ch, ch)
ch = surfacelook.channels('/Game/Environments/LandScapes/Lava/Mountains/Mat/Snow_Mountain_01')
check('the snow mountains read R only', ch == {'r': {'low': [], 'high': ['Snow on top']}}, ch)
check('a master that reads no paint has no channels, an unknown one is unknown',
      surfacelook.channels('/Game/MasterMaterials/Enviro/Terrain/Foliage/Master_SnowTrees') == {}
      and surfacelook.channels('NoSuchMaterial') is None)
paint = surfacelook.paint(ICE)
check('Icebound Mine\'s paint reads for thousands of placements', len(paint) > 3000, len(paint))

bad = [c for c in checks if not c[1]]
for name, ok, detail in checks:
    print('%s %s%s' % ('ok  ' if ok else 'FAIL', name, '' if ok else ': %s' % (detail,)))
print('%d/%d' % (len(checks) - len(bad), len(checks)))
sys.exit(1 if bad else 0)

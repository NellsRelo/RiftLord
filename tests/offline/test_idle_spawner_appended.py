"""Offline checks on appended waves in which some spawners send nothing.

    python3 test_idle_spawner_appended.py [--keep]

Mirror Image (2026-11-29): a scratch level on Scenario_01 authored 9 waves over 6 spawners
against a host coordinator of 4 waves and 1 spawner. Waves past the host's are appended,
and an appended wave gave a block only to the spawners sending something in it, so a
spawner idle in wave 7 fell through to the host's ladder there, met OnslaughtEnd at wave 7,
and waves 8 and 9 never played ("closes one past the last wave: OnslaughtEnd at wave 7,
wanted 10").

Here Scenario_02's own onslaught (two spawners, five waves) is authored for three
spawners, as a mission level with an added spawner is (the map's report is given a third
spawner; its coordinator still dispatches two), with three appended waves; spawner 3 sends
in the first and last of them and is idle in the middle one. The built coordinator is run through the simulator for every wave and
spawner: every spawner reaches OnslaughtEnd one past the last wave and not before, each
appended wave spawns from exactly the spawners given rows in it, and the read-back has
every wave. Exit 0 when every check passes.
"""

import argparse
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

from riftlord.onslaught import wavespec  # noqa: E402
from test_fewer_waves import SCRATCH_PARENT  # noqa: E402
import test_fewer_waves as fw  # noqa: E402

HOST = 'Scenario_02'
SPAWNERS = 3
EXTRA = 3

checks = []


def check(name, ok, detail=''):
    checks.append((name, bool(ok), detail))
    print('  %s  %s%s' % ('PASS' if ok else 'FAIL', name, (': ' + str(detail)) if detail else ''))


def row(unit='OrcLight', count=2):
    return {'unit': unit, 'count': count, 'promote': 0.5, 'before': None, 'after': None,
            'difficulty': wavespec.ALL, 'addCount': None}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--keep', action='store_true', help='keep the scratch folder')
    args = ap.parse_args(argv)
    scratch = tempfile.mkdtemp(prefix='idle-spawner-test-', dir=SCRATCH_PARENT)
    try:
        return run(scratch)
    finally:
        if args.keep:
            print('kept %s' % scratch)
        else:
            shutil.rmtree(scratch, ignore_errors=True)


def run(scratch):
    from riftlord.onslaught import onslaught
    real = onslaught.map_report

    def with_added(map_name, *a, **kw):
        got = real(map_name, *a, **kw)
        if map_name == HOST and not any(sp['index'] == SPAWNERS for sp in got['spawners']):
            extra = dict(got['spawners'][0], index=SPAWNERS)
            got = dict(got, spawners=list(got['spawners']) + [extra])
        return got
    onslaught.map_report = with_added
    spec = wavespec.read_onslaught(HOST)
    host = len(spec['waves'])
    # every host wave sends from all three spawners; the appended ones leave one idle
    for w in spec['waves']:
        w['spawns'] = {str(s): [row()] for s in range(1, SPAWNERS + 1)}
    senders = {host + 1: (1, 2, 3), host + 2: (1, 2), host + 3: (1, 2, 3)}
    for number in range(host + 1, host + EXTRA + 1):
        spec['waves'].append({'breakKind': 'wave', 'breakSeconds': 10, 'coin': 500,
                              'actions': [], 'spawns': {str(s): [row()] for s in senders[number]}})
    want = len(spec['waves'])
    out = os.path.join(scratch, 'out')
    try:
        res = wavespec.build(dict(spec, map=HOST, raw=True, out=out, title='Idle Spawner Test'),
                             lambda _n: None)
    except (Exception, SystemExit) as exc:        # noqa: BLE001
        from riftlord.core import buildmessage
        check('the build writes the waves', False, buildmessage.technical(exc)[:300])
        return 1
    coord = res['report']['coordinator']
    leaf = os.path.basename(coord) + '.uasset'
    hits = [os.path.join(d, f) for d, _s, fs in os.walk(out) for f in fs if f == leaf]
    check('the build wrote its coordinator', hits, coord)
    if not hits:
        return 1
    with open(hits[0], 'rb') as a, open(hits[0][:-len('.uasset')] + '.uexp', 'rb') as b:
        ua, ux = a.read(), b.read()
    fw.WAVES, fw.SPAWNERS, fw.WANT = want + 2, SPAWNERS, want
    calls, _reached, _spawning = fw.simulate(ua, ux)

    early = sorted(k for k, got in calls.items() if k[0] <= want and got.get('OnslaughtEnd'))
    check('no spawner ends the onslaught before wave %d' % (want + 1), not early, early)
    ends = sorted(s for (w, s), got in calls.items() if w == want + 1 and got.get('OnslaughtEnd'))
    check('every spawner ends the onslaught at wave %d' % (want + 1),
          ends == list(range(1, SPAWNERS + 1)), ends)
    for number, who in senders.items():
        got = tuple(s for s in range(1, SPAWNERS + 1)
                    if calls.get((number, s), {}).get('OnslaughtSpawnEntities'))
        check('appended wave %d spawns from spawners %s' % (number, list(who)), got == who, got)

    from riftlord.build import makelevel
    from riftlord.onslaught import savetest
    _path, coord_name = makelevel.coordinator_of(HOST)
    with savetest._coordinator_as(coord_name, ua, ux):
        back = wavespec.read_onslaught(HOST)
    check('the read-back has %d waves' % want, len(back['waves']) == want, len(back['waves']))

    failed = [c for c in checks if not c[1]]
    print('%d of %d checks passed' % (len(checks) - len(failed), len(checks)))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

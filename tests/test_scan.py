"""Measuring a house that stands already: the scan file, the walls between rooms, and a walk through an invented house."""
import csv
import io
import json
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import houseplan  # noqa: F401  Before numpy, see there.
import numpy as np

from houseplan.__main__ import main
from houseplan.house import House, HouseError
from houseplan.scan import FILE, LEVEL, compare, pretty, read_scan, scan_file
from houseplan.scan_house import write_house

try:
    import cv2  # noqa: F401
    import scipy  # noqa: F401
    READY = True
except ImportError:
    READY = False


def room(id, corners, height=2.5, openings=(), open=(), slopes=0):
    n = len(corners)
    side = lambda i: float(np.hypot(*np.subtract(corners[(i + 1) % n], corners[i])))
    return dict(id=id, corners=corners, height=height, slopes=slopes, openings=list(openings), sides=[dict(side=i + 1, how='open' if i + 1 in open else 'measured', m=side(i)) for i in range(n)])


def hole(id, side, a, b, kind='door', sill=0., head=2.):
    return dict(id=id, side=side, kind=kind, sill=sill, head=head, kept=[], **{'from': a, 'to': b})


def box(x, y, X, Y):
    return [[x, y], [X, y], [X, Y], [x, Y]]


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue() + err.getvalue()


class ScanFiles(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.house = Path(self.dir.name) / 'cottage.json'

    def write(self, **more):
        scan_file(self.house).write_text(pretty(FILE | dict(recordings=[dict(id='a', folder='a')]) | more), encoding='utf-8')

    def test_mistakes_are_named(self):
        level = lambda **r: [LEVEL | dict(id='Ground', floor=0., ceiling=2.5, rooms=[dict(id='Hall', corners=box(0, 0, 2, 3)) | r])]
        for more, word in ((level(corners=[[0, 0], [1, 1]]), 'Hall'), (level(corners=[[0, 0], [2, 2], [2, 0], [0, 2]]), 'Hall'), (level(near=[7]), 'Hall'), (level(wall=1), 'wall')):
            self.write(levels=more)
            with self.assertRaises(HouseError) as e:
                read_scan(self.house)
            self.assertIn(word, str(e.exception))
        self.write(levels=level())
        self.assertEqual(read_scan(self.house)['levels'][0]['rooms'][0]['near'], [])

    def test_a_folder_without_recordings_and_a_missing_file(self):
        self.assertIn('Stray Scanner', run('scan', self.house, '--template', self.dir.name)[1])
        code, said = run('scan', self.house)
        self.assertTrue(code)
        self.assertIn('--template', said)

    def test_a_house_file_is_never_replaced_unasked(self):
        self.write(levels=[LEVEL | dict(id='Ground', floor=0., ceiling=2.5, rooms=[dict(id='Hall', corners=box(0, 0, 2, 3))])])
        self.house.write_text('mine')
        code, said = run('scan', self.house, '--house')
        self.assertTrue(code)
        self.assertIn('--fresh', said)
        self.assertEqual(self.house.read_text(), 'mine')

    def test_tape_only_compares(self):
        rooms = [dict(rooms=[room('Hall', box(0, 0, 2.4, 5))])]
        told = compare(rooms, [{'room': 'Hall', 'from': 2, 'to': 4, 'm': 2.42, 'what': None}, {'room': 'Hall', 'from': None, 'to': None, 'm': 2.5, 'what': 'height'}])
        self.assertEqual([t['off'] for t in told], [-.02, 0])
        with self.assertRaises(HouseError):
            compare(rooms, [{'room': 'Hall', 'from': 1, 'to': 2, 'm': 2.42, 'what': None}])


class WallsFromRooms(unittest.TestCase):
    def made(self, *rooms, **more):
        levels = [dict(id='Ground', floor=0., ceiling=2.5, cellar=False, rooms=list(rooms))]
        data, notes = write_house('Cottage', levels, .4, dict(latitude=48, longitude=11, bearing=0), **more)
        House(json.loads(json.dumps(data)))
        return data, notes

    def test_a_partition_is_as_thick_as_the_gap(self):
        data, _ = self.made(room('Hall', box(0, 0, 2.4, 5)), room('Kitchen', box(2.52, 0, 6.5, 5)))
        inner = [w for w in data['walls'] if w['id'].startswith('Inner')]
        self.assertEqual(len(inner), 1)
        self.assertAlmostEqual(inner[0]['thickness'], .12, 3)
        self.assertAlmostEqual(inner[0]['from'][0], 2.46, 3)
        self.assertEqual(len(data['walls']), 5)

    def test_a_door_seen_from_both_rooms_is_one_door(self):
        data, notes = self.made(room('Hall', box(0, 0, 2.4, 5), openings=[hole('Door', 2, 1.2, 2.1)]), room('Kitchen', box(2.52, 0, 6.5, 5), openings=[hole(None, 4, 2.9, 3.82)]))
        doors = [o for w in data['walls'] for o in w['openings']]
        self.assertEqual(len(doors), 1)
        self.assertAlmostEqual(doors[0]['width'], .91, 2)
        self.assertTrue(any('both sides' in n for n in notes))

    def test_an_open_side_has_no_wall(self):
        data, _ = self.made(room('Hall', box(0, 0, 2, 3), open=[2]), room('Passage', box(2, 0, 5, 3), open=[4]))
        self.assertFalse([w for w in data['walls'] if w['id'].startswith('Inner')])

    def test_what_is_not_known_is_said(self):
        _, notes = self.made(room('Attic', box(0, 0, 4, 3), slopes=.6), room('Store', box(4.1, 0, 6, 3), height=None))
        said = ' '.join(notes)
        self.assertIn('60% of its ceiling slopes', said)
        self.assertIn('Store: no ceiling was seen', said)
        self.assertIn('roof was not scanned', said)


@unittest.skipUnless(READY, 'OpenCV and SciPy are not installed')
class RecordingsThatDoNotMeet(unittest.TestCase):
    def test_it_says_which_ones_belong_together(self):
        from houseplan.path import Path as Way
        way = Way.__new__(Way)
        way.recs = [types.SimpleNamespace(name=n, T=np.eye(4)[None]) for n in ('ground', 'attic', 'stairs', 'cellar')]
        way.links, way.say, way._compare, way._meet = [], lambda *a: None, lambda p: [], lambda *a: []
        asked = []

        def bridge(a, b):
            asked.append((a, b))
            return (np.eye(4), 9) if {a, b} in ({0, 1}, {2, 3}) else None
        way._bridge = bridge
        self.assertEqual(way.join(), [[0, 1], [2, 3]])
        self.assertEqual(len(asked), len(set(asked)))

    def test_what_does_not_fit_is_named_and_not_guessed(self):
        from houseplan import scan
        recs = [types.SimpleNamespace(name=n) for n in ('ground', 'attic', 'stairs', 'cellar')]
        with mock.patch.object(scan.shape, 'join', lambda *a: ([], [([2, 3], 'what both saw fits in more than one place')], [0, 1])), self.assertRaises(HouseError) as e:
            scan.fitted(dict(meet=[]), recs, [[0, 1], [2, 3]], {}, lambda *a: None)
        self.assertIn('ground + attic | stairs + cellar', str(e.exception))
        self.assertIn('more than one place', str(e.exception))


def tread(x, y, z, X, Y):
    a, b = np.array([x, y], float), np.array([X, Y], float)
    return dict(z=z, a=a, b=b, wide=b - a, mid=(a + b) / 2)


@unittest.skipUnless(READY, 'OpenCV and SciPy are not installed')
class Steps(unittest.TestCase):
    def climb(self, skip=()):
        return [tread(0, .25 * (k - 1), .18 * k, .9, .25 * k) for k in range(1, 7) if k not in skip]

    def test_steps_that_were_not_seen_are_counted(self):
        from houseplan.scan_stairs import straight
        for skip in ((), (1,), (3,), (2, 5)):
            (f,), left = straight(self.climb(skip), 0, 1.26)
            self.assertEqual((f['steps'], f['seen'], f['faces'], left), (7, 6 - len(skip), 'south', []))
            np.testing.assert_allclose([*f['min'][1:], *f['max'][1:]], [0, 0, 1.5, 1.26], atol=1e-6)

    def test_something_on_the_stairs_is_not_a_step(self):
        from houseplan.scan_stairs import straight
        own = sorted([*self.climb(), tread(.3, 1.9, .62, .7, 2.2)], key=lambda t: t['z'])
        (f,), _ = straight(own, 0, 1.26)
        self.assertEqual(f['steps'], 7)

    def test_steps_that_turn_are_not_called_a_flight(self):
        from houseplan.scan_stairs import straight
        turning = [tread(1.5 * np.cos(a) - .3, 1.5 * np.sin(a) - .3, .18 * k, 1.5 * np.cos(a) + .3, 1.5 * np.sin(a) + .3) for k, a in enumerate(np.radians([0, 40, 80, 120, 160]), 1)]
        flights, left = straight(turning, 0, 1.08)
        self.assertEqual((flights, len(left)), ([], 5))


@unittest.skipUnless(READY, 'OpenCV and SciPy are not installed')
class WalkThroughAnInventedHouse(unittest.TestCase):
    """The phone drifts and jumps, its video runs late and the stairs are a recording of their own. The true sizes are known."""

    @classmethod
    def setUpClass(cls):
        from tests import invented_scan
        cls.inv = invented_scan
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        root = Path(cls.dir.name)
        cls.truth = invented_scan.house(root / 'walks')
        cls.before = {p: p.read_bytes() for p in (root / 'walks').rglob('*.csv')}
        cls.house = root / 'cottage.json'
        cls.said = [run('scan', cls.house, '--template', root / 'walks'), run('scan', cls.house, '--check'), run('scan', cls.house)]
        cls.found = json.loads(scan_file(cls.house).read_text(encoding='utf-8'))
        data = json.loads(json.dumps(cls.found))
        op = lambda id, side, a, b, kind, s, e: dict(id=id, side=side, kind=kind, sill=s, head=e, **{'from': a, 'to': b})
        data['levels'][0]['rooms'] = [
            dict(id='Hall', corners=[[.1, -.1], [2.35, .1], [2.5, 4.9], [-.05, 5.1]], openings=[op('Hall door', 2, 1.1, 2.1, 'door', 0, 2.1), op('Hall window', 4, 1.0, 1.7, 'window', .9, 2.1)]),
            dict(id='Kitchen', corners=[[2.6, .1], [6.4, -.1], [6.6, 5.1], [2.45, 4.9]], openings=[op('Kitchen window', 1, 1.35, 2.9, 'window', .8, 2.0)])]
        data['levels'][1]['rooms'] = [dict(id='Studio', corners=[[.1, .1], [6.4, 0], [6.6, 4.9], [0, 5.1]], openings=[op('Studio window', 3, 2.25, 4.0, 'window', .95, 2.0)])]
        data['tape'] = [{'room': 'Hall', 'from': 2, 'to': 4, 'm': 2.4}]
        scan_file(cls.house).write_text(json.dumps(data), encoding='utf-8')
        cls.said.append(run('scan', cls.house, '--house'))

    def test_every_step_worked(self):
        for code, said in self.said:
            self.assertFalse(code, said)

    def test_the_jump_is_reported(self):
        self.assertIn('jump', self.said[1][1])

    def test_the_path_is_put_right(self):
        from houseplan.path import fit
        X, Y = [], []
        for name, (_, T) in self.truth.items():
            file = next(p for p in (self.house.parent / 'cottage scan').glob('* odometry.csv') if len(p.read_text().splitlines()) == len(T) + 1)
            X.append(np.array([[float(v) for v in r[2:5]] for r in list(csv.reader(file.read_text().splitlines()))[1:]]))
            Y.append(T[:, :3, 3])
        X, Y = np.concatenate(X), np.concatenate(Y)
        r, t = fit(X, Y)
        off = np.linalg.norm(X @ r.T + t - Y, axis=1)
        self.assertLess(off.max(), .03)

    def test_a_slide_before_a_jump_is_put_right_from_the_pictures(self):
        from houseplan.path import Path as Way, fit
        from houseplan.recording import Recording
        rec = Recording('ground', self.house.parent / 'walks' / 'ground')
        rec.mended = rec.repair()
        k = rec.mended[0]
        true = self.truth['ground'][1][:, :3, 3]

        def off(use):
            r, t = fit(rec.T[use, :3, 3], true[use])
            return np.linalg.norm(rec.T[use, :3, 3] @ r.T + t - true[use], axis=1).max()
        near = np.arange(k - 60, k + 60)
        before = off(near)
        # The phone slid half a metre in the seconds before it noticed, and a little more while it did not know where it was.
        rec.T[:, :3, 3] += np.clip((np.arange(len(rec)) - k + 20) / 20, 0, 1)[:, None] * [.4, 0, .3]
        rec.T[k + 1:, :3, 3] += .1, 0, 0
        self.assertGreater(off(near), .15)
        way = Way([rec], Path(self.dir.name) / 'again', lambda *a: None)
        way.mend()
        # What is left is the slow drift that was there before. Bending the path takes care of that.
        (a, b), = rec.loose
        self.assertLess(b - a, 40)
        self.assertLess(off(near[(near < a) | (near >= b)]), before + .02)
        # Without a picture that ties it to the rest, a stretch is left out and not guessed.
        rec.cuts, rec.loose, way.links = [k], [], []
        way.stray()
        self.assertEqual(len(rec.loose), 1)

    def test_floors_and_ceilings(self):
        got = [(v['floor'], v['ceiling']) for v in self.found['levels']]
        np.testing.assert_allclose(got, [(0, 2.5), (2.75, 5.1)], atol=.015)

    def test_rooms_are_true_to_the_centimetre(self):
        told = json.loads((self.house.parent / 'cottage scan' / 'measured.json').read_text(encoding='utf-8'))
        for v in told['levels']:
            for r in v['rooms']:
                w, s, e, n, f, c = self.inv.ROOMS[r['id']]
                np.testing.assert_allclose([q['m'] for q in r['sides']], [e - w, n - s, e - w, n - s], atol=.015, err_msg=r['id'])
                self.assertAlmostEqual(r['height'], c - f, delta=.01)
                for o in r['openings']:
                    b = self.inv.WINDOWS.get(o['id'], self.inv.DOOR)
                    wide = b[4] - b[1] if o['side'] in (2, 4) else b[3] - b[0]
                    self.assertAlmostEqual(o['to'] - o['from'], wide, delta=.04, msg=o['id'])
                    self.assertAlmostEqual(o['head'], b[5], delta=.03, msg=o['id'])

    def test_the_house_file_can_be_used(self):
        code, said = run('check', self.house)
        self.assertFalse(code, said)
        self.assertIn('3 rooms', said)

    def test_recordings_stay_as_they_were(self):
        for p, b in self.before.items():
            self.assertEqual(p.read_bytes(), b)


@unittest.skipUnless(READY, 'OpenCV and SciPy are not installed')
class FloorsThatShareNoPicture(unittest.TestCase):
    """A cellar and its stair, and the ground floor behind the open door at the top. The light changed, so no picture looks like another."""

    @classmethod
    def setUpClass(cls):
        from tests import invented_scan
        cls.inv = invented_scan
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        root = Path(cls.dir.name)
        cls.truth = invented_scan.tall_house(root / 'walks')
        cls.house = root / 'tall.json'
        run('scan', cls.house, '--template', root / 'walks')
        cls.said = [run('scan', cls.house)]
        if cls.said[0][0]:
            return
        data = json.loads(scan_file(cls.house).read_text(encoding='utf-8'))
        for v, names in zip(data['levels'], (('Cellar',), ('Hall', 'Room'))):
            v['rooms'] = [dict(id=n, corners=box(*np.add(invented_scan.TALL_ROOMS[n][:4], .04).tolist())) for n in names]
        data['levels'][0] |= dict(id='Below', cellar=True)
        data['levels'][1] |= dict(id='Ground')
        scan_file(cls.house).write_text(json.dumps(data), encoding='utf-8')
        cls.said.append(run('scan', cls.house, '--house'))
        cls.told = json.loads((root / 'tall scan' / 'measured.json').read_text(encoding='utf-8'))
        with np.load(root / 'tall scan' / 'path.npz') as z:
            cls.T = z['T0'], z['T1']

    def test_every_step_worked(self):
        for code, said in self.said:
            self.assertFalse(code, said)
        self.assertIn('by shape', self.said[0][1])

    def test_one_floor_lies_over_the_other(self):
        from houseplan.path import fit
        above, below = (self.truth[k][1][:, :3, 3] for k in ('above', 'below'))
        r, t = fit(self.T[0][:, :3, 3], above)
        self.assertLess(np.linalg.norm(self.T[1][:, :3, 3] @ r.T + t - below, axis=1).max(), .03)

    def test_the_stairs_are_true(self):
        (s,), true = self.told['stairs'], self.inv.FLIGHTS
        self.assertEqual([(f['steps'], f['faces']) for f in s['flights']], [(7, q[6]) for q in true])
        for f, q in zip(s['flights'], true):
            np.testing.assert_allclose([*f['min'], *f['max']], q[:6], atol=.05)
        self.assertEqual(len(s['landings']), 1)

    def test_the_cellar_gets_its_stairs_and_keeps_its_place(self):
        cellar, ground = (json.loads((self.house.parent / n).read_text(encoding='utf-8')) for n in ('tall cellar.json', 'tall.json'))
        self.assertEqual([b.get('steps') for b in cellar['boxes'] if b.get('kind') == 'stairs'], [7, 7])
        self.assertNotIn('boxes', ground)
        self.assertAlmostEqual(max(w['top'] for w in cellar['walls']), 2.5, delta=.02)
        for name in ('tall cellar.json', 'tall.json'):
            code, said = run('check', self.house.parent / name)
            self.assertFalse(code, said)

    def test_a_wrong_hint_joins_nothing(self):
        from houseplan import shape
        from houseplan.scan import recordings
        recs = recordings(self.house, read_scan(self.house))
        for r, T in zip(recs, self.T):
            r.T, r.loose = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1.]]) @ T, []
        above, below = (shape.Shape([r], 4) for r in recs)
        p, q = recs[1].T[0, :3, 3], recs[0].T[150, :3, 3]
        self.assertIsNone(shape.place(below, above, [(p, q)])[0])
        near = [np.linalg.norm(recs[1].T[:, None, :3, 3] - recs[0].T[:, :3, 3], axis=2)]
        i, j = np.unravel_index(near[0].argmin(), near[0].shape)
        self.assertIsNotNone(shape.place(below, above, [(recs[1].T[i, :3, 3], recs[0].T[j, :3, 3])])[0])


if __name__ == '__main__':
    unittest.main()

"""Run from this folder with "python3 -m unittest discover tests". Tests that trace light need Radiance."""
import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'examples')]
import make_weather  # noqa: E402
from greenfield import __main__ as cli  # noqa: E402
from greenfield.fabric import READY, construction  # noqa: E402
from greenfield.heat import Network, is_night, openings, scenarios, simulate, warmer  # noqa: E402
from greenfield.house import House, HouseError, inset, load, polygon_area  # noqa: E402
from greenfield.light import Tracer, radiance, sky_patches, slant, solve, tree_factor  # noqa: E402
from greenfield.weather import Weather, read, sun_path  # noqa: E402

try:
    radiance()
    TRACE = True
except HouseError:
    TRACE = False


def cabin(**changes):
    """One 5 x 4 m room inside 300 mm walls, 2.5 m high, with a south window and an east door."""
    def wall(name, a, b, **more):
        return {'id': name, 'from': a, 'to': b, 'thickness': .3, 'top': 2.5, **more}
    data = dict(format=2, name='Cabin', site=dict(latitude=50, longitude=10, weather='w.epw'),
                rooms=[dict(id='Room', outline=[[0, 0], [5, 0], [5, 4], [0, 4]], height=2.5, spacing=1)],
                walls=[wall('S', [-.3, -.15], [5.3, -.15], openings=[dict(id='Window', at=2.8, width=2, sill=.8, head=2.2, panes=2)]),
                       wall('E', [5.15, -.3], [5.15, 4.3], openings=[dict(id='Door', kind='door', at=2.3, width=1, sill=0, head=2.1)]),
                       wall('N', [5.3, 4.15], [-.3, 4.15]), wall('W', [-.15, 4.3], [-.15, -.3])],
                surfaces=[dict(id='Roof', roof=True, points=[[-1, -1, 2.6], [6, -1, 2.6], [6, 5, 2.6], [-1, 5, 2.6]])])
    return data | changes


def parts(house):
    """Area of each part that faces outside, the ground or another zone."""
    out = {}
    for f in house.envelope['surfaces']:
        out[f['part']] = out.get(f['part'], 0) + f['area']
    return out


def steady(air, **settings):
    """An even year with no sun, no wind and a sky as warm as the air."""
    n, zero = 8760, np.zeros(8760)
    dates = np.c_[np.repeat(np.arange(1, 13), 730), np.ones(n, int), np.tile(np.arange(1, 25), 365)]
    return Weather('Nowhere', 1, dates, np.tile(np.arange(24) + .5, 365), np.full(n, float(air)), zero, zero, zero, zero, zero, np.zeros((n, 3)), np.full(n, float(air)), zero, zero)


class HouseFile(unittest.TestCase):
    def rejects(self, data, words):
        with self.assertRaisesRegex(HouseError, words):
            House(data)

    def test_measures(self):
        h = House(cabin())
        zone, got = h.envelope['zones'][0], parts(h)
        self.assertAlmostEqual(zone['floor_m2'], 20)
        self.assertAlmostEqual(zone['volume_m3'], 50)
        # Inside faces, less the window and the door.
        self.assertAlmostEqual(got['wall'], 18 * 2.5 - 2.8 - 2.1, delta=.35)
        self.assertAlmostEqual(got['roof'], 20, delta=.1)
        window = h.windows[0]
        self.assertAlmostEqual(window.samples()[:, 2].sum(), (2 - .18 - .132) * (1.4 - .18))
        self.assertEqual(window.normal.round(6).tolist(), [0, -1, 0])

    def test_wall_direction_does_not_matter(self):
        a, b = cabin(), cabin()
        s = b['walls'][0]
        s['from'], s['to'] = s['to'], s['from']
        s['openings'][0]['at'] = 5.6 - 2.8
        a, b = House(a), House(b)
        self.assertEqual(a.windows[0].normal.round(6).tolist(), b.windows[0].normal.round(6).tolist())
        self.assertAlmostEqual(parts(a)['wall'], parts(b)['wall'], places=6)

    def test_pitched_roof(self):
        d = cabin(surfaces=[dict(id='Low', roof=True, points=[[-1, -1, 2], [6, -1, 2], [6, 2, 5], [-1, 2, 5]]),
                            dict(id='High', roof=True, points=[[-1, 5, 2], [6, 5, 2], [6, 2, 5], [-1, 2, 5]])])
        d['rooms'][0] = dict(id='Room', outline=[[0, 0], [5, 0], [5, 4], [0, 4]], open_to_roof=True)
        for w in d['walls']:
            w['top'] = 'roof'
        h = House(d)
        self.assertAlmostEqual(max(z for _, z in h.walls[1].profile), 5.02, places=4)
        self.assertAlmostEqual(h.envelope['zones'][0]['volume_m3'], 20 * 4, delta=.3)
        self.assertAlmostEqual(parts(h)['roof'], 20 * math.sqrt(2), delta=.8)
        self.assertEqual(len([f for f in h.envelope['surfaces'] if f['part'] == 'roof']), 2)

    def test_upper_floor_shares_heat(self):
        d = cabin()
        d['rooms'].append(dict(id='Loft', outline=d['rooms'][0]['outline'], floor=2.7, height=2.3))
        for w in d['walls']:
            w['top'] = 5
        d['surfaces'][0]['points'] = [[x, y, 5.1] for x, y, _ in d['surfaces'][0]['points']]
        got = parts(House(d))
        self.assertAlmostEqual(got['roof'], 20, delta=.1)
        self.assertAlmostEqual(got['floor'], 20, delta=.1)
        self.assertAlmostEqual(got['inner floor'], 20, delta=.1)

    def two_rooms(self, gap=None):
        d = cabin()
        d['rooms'] = [dict(id='A', outline=[[0, 0], [2.4, 0], [2.4, 4], [0, 4]], height=2.5, spacing=1), dict(id='B', outline=[[2.6, 0], [5, 0], [5, 4], [2.6, 4]], height=2.5, spacing=1)]
        d['walls'].append({'id': 'Spine', 'from': [2.5, 0], 'to': [2.5, 4 - (gap or 0)], 'thickness': .2, 'top': 2.5, 'construction': 'brick wall'})
        d['walls'][0]['openings'][0].update(at=1.5, width=1.5)
        return d

    def test_inner_wall_belongs_to_both_rooms(self):
        h = House(self.two_rooms())
        wall, = [f for f in h.envelope['surfaces'] if f['part'] == 'inner wall']
        self.assertAlmostEqual(wall['area'], 10, delta=.01)
        self.assertEqual({wall['a'], wall['b']}, {0, 1})
        # Plaster 10 mm each side leaves 180 mm of brick in a wall drawn 200 mm thick.
        self.assertAlmostEqual(wall['U'], 1 / (.26 + .02 / .7 + .18 / .7))

    def test_open_plan_rooms_share_air(self):
        d = cabin()
        d['rooms'] = [dict(id='A', outline=[[0, 0], [2.5, 0], [2.5, 4], [0, 4]], height=2.5, spacing=1), dict(id='B', outline=[[2.5, 0], [5, 0], [5, 4], [2.5, 4]], height=2.5, spacing=1)]
        self.assertEqual(len(House(d).envelope['zones']), 1)
        d['rooms'][0]['zone'], d['rooms'][1]['zone'] = 'A', 'B'
        self.assertEqual(len(House(d).envelope['zones']), 2)
        del d['rooms'][0]['zone'], d['rooms'][1]['zone']
        d['walls'].append({'id': 'Screen', 'from': [2.5, 0], 'to': [2.5, 2.9], 'thickness': .1, 'top': 2.5})
        h = House(d)
        self.assertEqual(len(h.envelope['zones']), 2)
        self.assertAlmostEqual(h.envelope['links'][0]['width'], 1.1, delta=.15)

    def test_constructions(self):
        h = House(cabin(constructions={'wall': {'type': 'brick and insulation', 'u': .2}, 'mine': {'layers': [['hemp', .3], ['lime_render', .02]]}}, materials={'hemp': [.06, 300, 1500]}))
        wall = next(f for f in h.envelope['surfaces'] if f['part'] == 'wall')
        self.assertAlmostEqual(wall['U'], .2)
        self.assertAlmostEqual(construction(h, 'mine', 'wall')['R'], .3 / .06 + .02 / .8)
        for name in READY:
            part = 'roof' if 'roof' in name or 'ceiling' in name else 'floor' if 'floor' in name or 'slab' in name or 'screed' in name else 'wall'
            self.assertGreater(construction(h, name, part, .15)['R'], .05, name)
        self.rejects(cabin(constructions={'wall': 'wattle'}), 'wall: not known')
        self.rejects(cabin(constructions={'wall': {'layers': [['mud', .3]]}}), r'each layer is \[material, thickness\]')
        self.rejects(cabin(constructions={'wall': 'wall'}), 'refers back')
        self.rejects(cabin(insulation='thick'), 'choose from basic, good, passive')

    def test_better_insulation_loses_less(self):
        loss = [sum(f['area'] * f['U'] for f in House(cabin(insulation=level)).envelope['surfaces']) for level in ('basic', 'good', 'passive')]
        self.assertEqual(loss, sorted(loss, reverse=True))

    def test_mistakes_are_named(self):
        self.rejects(cabin(rooms=[dict(id='Room', outline=[[0, 0], [5, 0], [5, 4]], hight=2.5)]), 'unknown hight')
        self.rejects(cabin(format=1), 'format 1')
        d = cabin()
        d['walls'][0]['openings'][0]['at'] = 5
        self.rejects(d, 'Window: extends past')
        d = cabin()
        d['walls'][0]['openings'].append(dict(id='Second', at=3.5, width=1, sill=1, head=2))
        self.rejects(d, 'overlaps')
        d = cabin()
        d['walls'][0]['openings'][0]['head'] = 2.7
        self.rejects(d, 'rises above')
        d = cabin()
        d['walls'][0]['top'] = 'roof'
        d['surfaces'] = []
        self.rejects(d, 'no roof above')
        d = cabin()
        d['walls'][0]['openings'][0]['width'] = '2'
        self.rejects(d, 'expected a number')
        self.rejects(cabin(rooms=[dict(id='Room', outline=[[20, 0], [25, 0], [25, 4]], height=2.5)]), 'no room next to it')

    def test_inset(self):
        self.assertAlmostEqual(polygon_area(inset([(0, 0), (2, 0), (2, 1), (0, 1)], .1)), 1.8 * .8)
        with self.assertRaises(HouseError):
            inset([(0, 0), (2, 0), (2, .1), (0, .1)], .1)


class Physics(unittest.TestCase):
    def test_sun(self):
        hour = np.tile(np.arange(24) + .5, 365)
        for lat, noon in ((50, 90 - 50 + 23.44), (-40, 90 - 40 - 23.44)):
            sun = sun_path(lat, 10, 10 / 15, hour)
            self.assertTrue(np.allclose(np.linalg.norm(sun, axis=1), 1))
            june = sun[171 * 24:172 * 24]
            self.assertAlmostEqual(math.degrees(math.asin(june[:, 2].max())), noon, delta=.7)
            self.assertGreater(june[8, 0], 0)
            self.assertLess(june[16, 0], 0)
            self.assertEqual(june[12, 1] < 0, lat > 0)

    def test_sun_against_the_almanac(self):
        """At the pole the sun's height is its declination. Equinox and solstice times are those of 2025."""
        for day, utc, height in ((78, 9 + 1 / 60, 0), (171, 2.7, 23.44), (264, 18 + 19 / 60, 0)):
            up = sun_path(90, 0, 0, np.full(8760, utc))[day * 24, 2]
            self.assertAlmostEqual(math.degrees(math.asin(up)), height, delta=.01)

    def test_glass_at_a_slant(self):
        for layers in (1, 2, 3):
            got = slant(np.cos(np.radians([0, 40, 60, 80, 90])), layers)
            self.assertAlmostEqual(got[0], 1)
            self.assertTrue((np.diff(got) < 0).all())
            self.assertAlmostEqual(got[-1], 0, places=3)
        # A single clear pane, 3.2 mm, passes about 86% straight on and 77.5% at 60 degrees.
        self.assertAlmostEqual(slant(np.array([.5]), 1, solar=False)[0], .91, delta=.02)

    def test_sky_patches_cover_the_sky(self):
        rays, size = sky_patches()
        self.assertEqual(len(rays), 145)
        self.assertAlmostEqual(size.sum(), 2 * math.pi)

    def test_tree(self):
        h = House(cabin(trees=[dict(centre=[3, 0, 0], radius=.4, leaf_months=[6], in_leaf=.2, bare=.8)]))
        got = tree_factor(h, np.zeros((1, 3)), np.array([[1., 0, 0], [1, 0, 0], [-1, 0, 0]]), np.array([6, 1, 6]), np.ones((1, 3), bool))
        self.assertTrue(np.allclose(got, [[.2, .8, 1]]))

    def test_night(self):
        self.assertEqual(is_night(np.array([23., 3, 12]), [22, 7]).tolist(), [True, True, False])
        self.assertEqual(is_night(np.array([23., 3, 12]), [0, 6]).tolist(), [False, True, False])

    def balance(self, air, sun=0., data=None, case=None, **settings):
        d = data or cabin()
        d['heat'] = dict(day_W_m2=0, night_W_m2=0, ground_C=20, leakage=0) | settings
        h = House(d)
        net = Network(h, h.envelope)
        outer = {tuple(np.round(f['normal'], 4)): np.zeros(8760) for f in h.envelope['surfaces'] if f['normal'] is not None}
        got = simulate({'design': net}, steady(air), [dict(sun=np.full((8760, len(net.zones)), 1000. * sun)) | (case or {})], outer)[0]
        return h, net, got

    def loss(self, h, net, zone=0):
        """Steady loss to outside by hand, W/K. Films here split into air and radiant parts, so allow a little."""
        return sum(f['area'] * f['U'] for f in h.envelope['surfaces'] if f['a'] == zone and f['b'] == -1) + net.bridges[zone] + net.fresh[zone] + net.leak[zone]

    def test_rest(self):
        _, _, z = self.balance(20.)
        self.assertTrue(np.allclose(z['air'], 20) and np.allclose(z['felt'], 20))
        self.assertTrue(np.allclose(z['heat'], 0, atol=1e-6))

    def test_steady_heating_matches_hand_calculation(self):
        h, net, z = self.balance(0., ground_C=0)
        air = z['air'][-1, 0]
        radiant = 2 * z['felt'][-1, 0] - air
        self.assertAlmostEqual(air, 20, places=4)
        lost = (net.bridges[0] + net.fresh[0] + net.leak[0]) * air
        for f in h.envelope['surfaces']:
            # Each face takes heat from the air and from the surfaces around it, then passes it through its layers.
            conv = dict(side=2.5, up=.7, down=5.)[f['faces'][0]]
            beyond = .5 / 1.5 + 1 / 200 if f['b'] == -2 else 1 / 25
            lost += f['area'] * (conv * air + 5.13 * radiant) / (conv + 5.13) / (1 / (conv + 5.13) + f['R'] + beyond)
        self.assertAlmostEqual(1000 * z['heat'][-1, 0] / lost, 1, delta=.002)

    def test_steady_sun_matches_hand_calculation(self):
        h, net, z = self.balance(20., .3, case=dict(windows=False), sun_on_furniture=1)
        self.assertAlmostEqual((z['air'][-1, 0] - 20) * self.loss(h, net) / 300, .9, delta=.12)

    def test_cooling_stops_at_its_limit(self):
        _, _, z = self.balance(35., .5, cooling_kW=.3)
        self.assertAlmostEqual(z['cool'].max(), .3, places=5)

    def test_heavy_rooms_swing_less(self):
        swing = []
        for wall in ('timber frame', 'concrete and insulation'):
            d = cabin(constructions={'wall': wall})
            d['heat'] = dict(ground_C=20)
            h = House(d)
            sun = np.tile(np.where(np.abs(np.arange(24) - 12) < 4, 600., 0), 365)[:, None]
            outer = {tuple(np.round(f['normal'], 4)): np.zeros(8760) for f in h.envelope['surfaces'] if f['normal'] is not None}
            z = simulate({'design': Network(h, h.envelope)}, steady(20), [dict(sun=sun, windows=False)], outer)[0]
            swing.append(np.ptp(z['air'][-24:, 0]))
        self.assertGreater(swing[0], 1.15 * swing[1])

    def test_an_open_door_evens_out_rooms(self):
        gap = []
        for share in (0, 1):
            d = HouseFile().two_rooms()
            d['walls'][-1]['openings'] = [dict(id='Door between', kind='door', at=2, width=.9, sill=0, head=2.1, opens=share)]
            h = House(d)
            sun = np.zeros((8760, 2))
            sun[:, 0] = 300
            outer = {tuple(np.round(f['normal'], 4)): np.zeros(8760) for f in h.envelope['surfaces'] if f['normal'] is not None}
            z = simulate({'design': Network(h, h.envelope)}, steady(20), [dict(sun=sun, windows=False)], outer)[0]
            gap.append(z['air'][-1, 0] - z['air'][-1, 1])
        self.assertGreater(gap[0], 2 * gap[1])
        self.assertGreater(gap[1], 0)

    def test_windows_open_only_as_far_as_needed(self):
        _, _, shut = self.balance(18., .4, case=dict(windows=False), heat_to=15)
        _, _, used = self.balance(18., .4, heat_to=15)
        self.assertGreater(shut['air'][-1, 0], 26)
        self.assertAlmostEqual(used['air'][-1, 0], 24, delta=.1)
        # Hotter outside than in, so they stay shut.
        _, _, hot = self.balance(32., heat_to=15, ground_C=32)
        self.assertEqual(hot['vent'].max(), 0)

    def test_airflow(self):
        """Two equal openings facing into and away from the wind, against the formula for flow in series."""
        n = np.array
        vents = [[dict(id='a', area=.5, height=1, middle=1., normal=n([0., 1, 0])), dict(id='b', area=.5, height=1, middle=1., normal=n([0., -1, 0]))]]
        across, rise, _ = openings(vents, n([3.]), n([0.]), np.eye(3), 1)
        self.assertAlmostEqual(across[0, 0], .6 * .5 * math.sqrt((.4 + .2) / 2) * 3, places=6)
        self.assertAlmostEqual(rise[0], 0, places=6)
        vents[0][1]['middle'] = 3.
        _, rise, _ = openings(vents, n([0.]), n([0.]), np.eye(3), 1)
        self.assertAlmostEqual(rise[0], .6 * .5 * math.sqrt(2 * 9.81 * 2 / 293 / 2), places=6)

    def test_hot_summer_follows_the_hemisphere(self):
        w = steady(10)
        for lat, month in ((50, 7), (-40, 1)):
            self.assertTrue((warmer(w, lat, 3)[w.dates[:, 0] == month] == 13).all())
            self.assertTrue((warmer(w, lat, 3)[w.dates[:, 0] == (month + 5) % 12 + 1] == 10).all())


@unittest.skipUnless(TRACE, 'Radiance is not installed')
class Traced(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        make_weather.write(self.folder / 'w.epw', 50, 10, 1, 200, 9, 10)

    def solve(self, data):
        h = House(data, self.folder)
        work = self.folder / 'work'
        work.mkdir(exist_ok=True)
        return h, read(h), solve(Tracer(work), h, read(h), quick=True)

    def test_turning_the_plan_or_the_site_is_the_same(self):
        """The same house drawn a quarter turn round, with the site turned back, gets the same sun and light."""
        a = cabin(trees=[dict(centre=[3, -6, 2], radius=2)])
        a['site']['bearing'] = 30
        b = copy.deepcopy(a)
        turn = lambda p: [-p[1], p[0], *p[2:]]
        b['site']['bearing'] = 30 + 90
        b['rooms'][0]['outline'] = [turn(p) for p in b['rooms'][0]['outline']]
        b['surfaces'][0]['points'] = [turn(p) for p in b['surfaces'][0]['points']]
        b['trees'][0]['centre'] = turn(b['trees'][0]['centre'])
        for w in b['walls']:
            w['from'], w['to'] = turn(w['from']), turn(w['to'])
        (_, _, x), (_, _, y) = self.solve(a), self.solve(b)
        p, q = x['gains'][0]['kWh'].sum(), y['gains'][0]['kWh'].sum()
        self.assertGreater(p, 100)
        self.assertAlmostEqual(q / p, 1, delta=.005)
        # The mean over all points repeats within 1% from run to run. A median of so few points does not.
        p, q = ((s['diffuse'] + s['direct']).mean() for s in (x, y))
        self.assertAlmostEqual(q / p, 1, delta=.02)

    def test_open_window_gets_the_textbook_sun(self):
        """A window with nothing around it but flat ground matches the formula for a vertical surface."""
        d = cabin(surfaces=[])
        d['walls'][0].update(thickness=.02, openings=[dict(id='Window', at=2.8, width=2, sill=.8, head=2.2, frame=0, frame_depth=.001)])
        d['walls'][0]['from'][1] = d['walls'][0]['to'][1] = -.01
        h, w, s = self.solve(d)
        beam = np.maximum(0, -w.sun[:, 1]) * w.direct_n * (w.sun[:, 2] > 0)
        got = s['gains'][0]['kWh'].sum() / (2.8 * .5 / 1000)
        low = beam.sum() + .1 * w.global_h.sum()
        # Diffuse sky on a south wall sits between an even sky and one brighter towards the sun.
        self.assertGreater(got, low + .5 * w.diffuse_h.sum() * .9)
        self.assertLess(got, low + .5 * w.diffuse_h.sum() * 1.6)

    def test_gap_is_found(self):
        d = cabin(surfaces=[])
        d['walls'][2]['top'] = 2.2
        with self.assertRaisesRegex(HouseError, 'every window covered, in Room'):
            self.solve(d)

    def test_run_status_and_change(self):
        path = self.folder / 'cabin.json'
        d = cabin(screens=[dict(name='awning', openings=['Window'], months=[6, 7, 8], cut=.5)])
        path.write_text(json.dumps(d), encoding='utf-8')
        out = self.folder / 'out'
        self.assertEqual(cli.main(['status', str(path), '-r', str(out)]), 1)
        self.assertEqual(cli.main(['run', str(path), '-r', str(out), '--quick']), 0)
        page = (out / 'index.html').read_text(encoding='utf-8')
        self.assertIn('Hot summer', page)
        self.assertIn('Design, awning', page)
        self.assertEqual(cli.main(['status', str(path), '-r', str(out)]), 0)
        d['heat'] = dict(air_changes=.5)
        path.write_text(json.dumps(d), encoding='utf-8')
        self.assertEqual(cli.changed(load(path), out), ['house'])
        (out / 'cases.csv').write_text('damaged')
        self.assertIn('cases.csv', cli.changed(load(path), out))


class Example(unittest.TestCase):
    def test_example_is_valid(self):
        h = load(ROOT / 'examples' / 'corner-house.json')
        self.assertEqual({o.id for o in h.windows if o.normal[0] > .99}, {'Bath east', 'Small bedroom east', 'Bedroom east'})
        w = read(h)
        gains = [dict(id=o.id, room=o.rooms[0], kWh=np.zeros(8760), bare_kWh=np.zeros(8760)) for o in h.windows]
        outer = {tuple(np.round(f['normal'], 4)): np.zeros(8760) for f in h.envelope['surfaces'] if f['normal'] is not None}
        runs, _ = scenarios(h, w, dict(gains=gains, outer=outer))
        self.assertLess(runs['Design, passive insulation']['heat'].sum(), runs['Design']['heat'].sum())
        self.assertEqual({z['name'] for z in h.envelope['zones']}, {r['id'] for r in h.rooms})


if __name__ == '__main__':
    unittest.main()

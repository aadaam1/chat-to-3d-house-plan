"""What leaves the study for other people's programs and lists: areas, schedules, drawings, DXF and IFC."""
import csv
import math
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from test_tools import EXAMPLE, STARTERS, starter  # noqa: E402

from greenfield import bim, drawing, export, measure, report, shade  # noqa: E402
from greenfield.house import House, load, polygon_area  # noqa: E402
from greenfield.rooms import study  # noqa: E402


class Areas(unittest.TestCase):
    def test_against_sums_by_hand(self):
        # An L with one corner cut off: two rectangles to the outer faces, less the triangle.
        house = load(EXAMPLE)
        a = measure.areas(house)
        self.assertAlmostEqual(a['net'], sum(r['area'] for r in house.rooms), places=6)
        self.assertAlmostEqual(a['gross'], 125.04, delta=.4)
        self.assertAlmostEqual(a['footprint'], a['gross'], places=6)
        self.assertLess(a['air'], a['built'])

    def test_a_plain_box(self):
        house = starter('bar')[1]
        pts = np.vstack([w.point(u, 0, d)[:2] for w in house.walls for u in (0, w.length) for d in (-w.thickness / 2, w.thickness / 2)])
        self.assertAlmostEqual(measure.areas(house)['footprint'], float(np.prod(np.ptp(pts, 0))), delta=.3)

    def test_every_starter_adds_up(self):
        for name in STARTERS:
            with self.subTest(name):
                a = measure.areas(starter(name)[1])
                self.assertAlmostEqual(a['gross'], a['net'] + a['walls'], places=6)
                self.assertTrue(.6 < a['use'] < .95, a['use'])
                self.assertTrue(.5 < a['compact'] < 2, a['compact'])


class Lists(unittest.TestCase):
    def test_numbers_are_the_same_everywhere(self):
        house = load(EXAMPLE)
        names = drawing.tags(house)
        self.assertEqual(len(set(names.values())), len(names))
        listed = {q['id']: q['tag'] for q in measure.openings(house)}
        self.assertEqual(listed, names)
        seen = lambda svg: set(re.findall(r'>([WD]\d+)<', svg))
        self.assertEqual(seen(drawing.plan(house, 0, 100, names=names)), set(names.values()))
        self.assertLessEqual(seen(''.join(drawing.elevation(house, way, 100, names) for _, way in drawing.elevations(house))), set(names.values()))
        self.assertLessEqual(set(names.values()), set(re.findall(r"'([WD]\d+)'", bim.ifc(house))))

    def test_files_open_as_tables(self):
        with tempfile.TemporaryDirectory() as t:
            for path in measure.write_tables(starter('two storeys')[1], Path(t)):
                with open(path, encoding='utf-8-sig', newline='') as f:
                    rows = list(csv.reader(f))
                self.assertGreater(len(rows), 2)
                self.assertEqual({len(r) for r in rows}, {len(rows[0])}, path.name)


class StepFree(unittest.TestCase):
    def test_a_raised_door_and_a_narrow_one_are_named(self):
        house = load(EXAMPLE)
        texts = ' '.join(c['text'] for c in measure.step_free(house, study(house)['walk']))
        self.assertIn('0.20 m above the ground', texts)
        self.assertIn('4.0 m long', texts)
        self.assertIn('Bath door', texts)

    def test_two_storeys_ask_about_living_on_one(self):
        house = starter('two storeys')[1]
        self.assertIn('ground floor', ' '.join(c['text'] for c in measure.step_free(house, study(house)['walk'])).lower())


class Daylight(unittest.TestCase):
    def test_levels_of_the_standard(self):
        sky = np.arange(8760, dtype=float)
        for lux, level in ((800, 'high'), (550, 'medium'), (320, 'minimum'), (200, 'below minimum')):
            self.assertEqual(report.daylight_level(np.full((20, 8760), float(lux)), sky)[0], level)
        # A bright half does not make up for a dark end of the room.
        room = np.vstack([np.full((17, 8760), 2000.), np.full((3, 8760), 50.)])
        self.assertEqual(report.daylight_level(room, sky)[0], 'below minimum')


class Shadows(unittest.TestCase):
    def test_an_edge_throws_as_deep_as_it_stands_out(self):
        # A plate that reaches 1 m out over a wall, with the light at 45 degrees.
        wall = ['wall', 'w', '#ffffff', np.array([[0, 0, 0], [6, 0, 0], [6, 0, 3], [0, 0, 3.]]), []]
        plate = ['roof', 'r', '#ffffff', np.array([[0, -1, 3], [6, -1, 3], [6, 0, 3], [0, 0, 3.]]), []]
        fallen = drawing.thrown(drawing.Throwers([wall, plate]), wall, np.array([1, 1, -1.]))
        z = np.vstack([p for p, _ in fallen])[:, 2]
        self.assertAlmostEqual(z.min(), 2, places=2)

    def test_the_terrace_does_not_shade_itself(self):
        house = load(EXAMPLE)
        points, free, *_ = shade.ground(house)
        terrace = next(s for s in house.surfaces if not s['roof'])['points']
        mine = np.all((points[:, :2] > terrace[:, :2].min(0) + .3) & (points[:, :2] < terrace[:, :2].max(0) - .3), 1) & free
        self.assertGreater(mine.sum(), 10)
        self.assertGreater(shade.sun_hours(house, points[mine])['21 June'].mean(), 6)


class Drawn(unittest.TestCase):
    def test_wall_corners_are_mitred_and_layers_add_up(self):
        house = load(EXAMPLE)
        cut = drawing.cut_walls(house, 1.2, True)
        whole = sum(abs(polygon_area(p)) for order, p, _ in cut if order == 0)
        layers = sum(abs(polygon_area(p)) for order, p, _ in cut if order == 2)
        self.assertAlmostEqual(whole, layers, delta=whole * .01)

    def test_the_editor_still_gets_a_plain_plan(self):
        svg = drawing.plan(load(EXAMPLE), 0, 100, live=True)
        self.assertNotIn('>W1<', svg)


    def test_insulation_is_drawn_with_lines_inside_its_layer(self):
        path = drawing.hatch([(0, 0), (40, 0), (40, 3), (0, 3)], [], 'soft')
        points = np.array([[float(v) for v in p.split()] for p in path[1:].split('L')])
        self.assertGreater(len(points), 15)
        self.assertEqual((points.min(0).tolist(), points.max(0).tolist()), ([0, 0], [40, 3]))
        slanted = [float(v) for v in re.findall(r'-?[\d.]+', drawing.hatch([(0, 0), (9, 0), (9, 9), (0, 9)], [[(3, 3), (6, 3), (6, 6), (3, 6)]], 'clay'))]
        middle = (np.array(slanted[::4]) + slanted[2::4]) / 2, (np.array(slanted[1::4]) + slanted[3::4]) / 2
        self.assertFalse(np.any((middle[0] > 3.01) & (middle[0] < 5.99) & (middle[1] > 3.01) & (middle[1] < 5.99)), 'the hole stays clear')
        self.assertNotIn('<pattern', drawing.plan(load(EXAMPLE), 0, 50))


class Cad(unittest.TestCase):
    def test_sizes_numbers_and_sections_have_layers(self):
        text = export.dxf(load(EXAMPLE))
        rows = text.split('\r\n')
        pairs = list(zip(rows[::2], rows[1::2]))
        used = {v for k, v in pairs if k == '8'}
        self.assertLessEqual({'WALLS', 'WALL_LAYERS', 'DIMENSIONS', 'NUMBERS', 'SECTIONS', 'DOORS'}, used)
        self.assertLessEqual(used, set(export.LAYERS))
        words = [v for k, v in pairs if k == '1']
        self.assertIn('12.54', words)
        self.assertIn('W10', words)
        self.assertTrue(all(k.strip().isdigit() for k, _ in pairs))


class Bim(unittest.TestCase):
    def read(self, text):
        return {m[1]: (m[2], m[3]) for m in re.finditer(r'^#(\d+)=([A-Z0-9]+)\((.*)\);$', text, re.M)}

    def test_every_reference_leads_somewhere_and_backwards(self):
        for name in ('bar', 'two storeys', None):
            text = bim.ifc(starter(name)[1] if name else load(EXAMPLE))
            lines = self.read(text)
            self.assertTrue(text.isascii())
            for number, (_, args) in lines.items():
                for ref in re.findall(r'#(\d+)', re.sub(r"'(?:[^']|'')*'", '', args)):
                    self.assertLess(int(ref), int(number))
            names = [m[1] for _, args in lines.values() if (m := re.match(r"'([0-9A-Za-z_$]{22})',\$,", args))]
            self.assertGreater(len(names), 100)
            self.assertEqual(len(names), len(set(names)), 'every part has its own identity')

    def test_everything_is_there(self):
        house = load(EXAMPLE)
        kinds = [k for k, _ in self.read(bim.ifc(house)).values()]
        self.assertEqual(kinds.count('IFCWALL'), len(house.walls))
        self.assertEqual(kinds.count('IFCSPACE'), len(house.rooms))
        self.assertEqual(kinds.count('IFCWINDOW'), len(house.windows))
        self.assertEqual(kinds.count('IFCDOOR'), sum(o.kind == 'door' for o in house.openings))
        self.assertEqual(kinds.count('IFCOPENINGELEMENT'), len(house.openings))

    def test_the_same_house_gives_the_same_identities(self):
        when = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(bim.ifc(load(EXAMPLE), when), bim.ifc(load(EXAMPLE), when))

    def test_the_place_stays_out_and_north_goes_in(self):
        house = load(EXAMPLE)
        data = dict(house.data, site=dict(house.data['site'], **dict(zip(('latitude', 'longitude'), (10.123456, 20.654321))), bearing=30))
        text = bim.ifc(House(data, EXAMPLE.parent))
        self.assertNotRegex(text, r'10\.123|20\.654|IFCMAPCONVERSION')
        self.assertIn('IFCDIRECTION((-0.5,0.866025))', text)

    def test_letters_from_other_languages(self):
        self.assertEqual(bim.text("Dům 'A'"), r"'D\X2\016F\X0\m ''A'''")

    def test_corners_are_counted_once(self):
        house = starter('bar')[1]
        moved, settled = bim.butted(house)
        outer = [w for w in house.walls if drawing.make_up(house, w)[1]]
        self.assertEqual(len(settled), 4)
        area = sum((moved.get((w.id, 1), w.length) - moved.get((w.id, 0), 0)) * w.thickness for w in outer)
        a = measure.areas(house)
        inner = sum(w.length * w.thickness for w in house.walls if w not in outer)
        self.assertAlmostEqual(area, a['gross'] - a['net'] - inner, delta=.5)

    def test_a_window_with_a_sloping_top_keeps_its_glass(self):
        house = load(EXAMPLE)
        for o in house.windows:
            glass = sum(abs(polygon_area(bim.strip(o.inner, a, b))) for a, b in o.panes)
            self.assertTrue(math.isclose(glass, sum(a for *_, a in o.samples(40, 1)), rel_tol=.01), o.id)


if __name__ == '__main__':
    unittest.main()

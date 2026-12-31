"""Layout, drawings, 3D, room checks, walking paths, furniture, costs, exports and the editor. No Radiance needed."""
import contextlib
import copy
import io
import json
import random
import re
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from houseplan import __main__ as cli
from houseplan import book, cost, drawing, edit, export, fabric, local, model, page, rooms, units
from houseplan.furniture import KINDS, OAK, blocks, stairwell
from houseplan.house import House, HouseError, load, polygon_area
from houseplan.standards import RULES, SETS, find, money
from houseplan.walk import Floor, walk

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'examples' / 'corner-house.json'
STARTERS = {
    'bar': {}, 'L': dict(shape='L'), 'two storeys': dict(storeys=2), 'small and warm': dict(style='flat', climate='warm', length=9, depth=6.5),
    'large': dict(length=18, depth=9.5), 'cold': dict(climate='cold', latitude=64), 'south of the equator': dict(latitude=-35, climate='warm'),
    'two storeys, shed roof': dict(storeys=2, length=12, depth=9, style='shed', pitch=12)}
_houses = {}


def starter(name):
    if name not in _houses:
        data = edit.start(**STARTERS[name])
        _houses[name] = data, House(data)
    return _houses[name]


def without_boxes(data):
    return copy.deepcopy(data) | dict(boxes=[])


def quiet(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = cli.main([str(a) for a in argv])
    return code, out.getvalue()


class Starters(unittest.TestCase):
    def test_every_starter_works_as_a_house(self):
        for name in STARTERS:
            with self.subTest(name):
                data, house = starter(name)
                self.assertEqual(house.envelope['notes'], [])
                found = rooms.study(house)
                self.assertEqual(found['walk']['unreached'], [])
                self.assertFalse([c['text'] for r in found['rooms'] + [dict(checks=found['house'])] for c in r['checks'] if c['mark'] == 'poor'])
                self.assertEqual(edit.uneven(house), [])
                self.assertEqual(json.loads(edit.pretty(data)), json.loads(json.dumps(data)))

    def test_the_sun_side_follows_the_hemisphere(self):
        north, south = starter('bar')[1], starter('south of the equator')[1]

        def sunny(house):
            turn = np.radians(house.site['bearing'])
            return sum(o.area * (np.array([[np.cos(turn), -np.sin(turn)], [np.sin(turn), np.cos(turn)]]) @ np.array(o.normal[:2]))[1] for o in house.windows)
        self.assertLess(sunny(north), 0)
        self.assertGreater(sunny(south), 0)

    def test_ready_made_constructions_can_be_chosen(self):
        for part, names in fabric.FOR.items():
            for kind in names:
                with self.subTest(part=part, kind=kind):
                    data, house = edit.do(starter('bar')[0], 'change_house', dict(key=f'construction {part}', value=kind))
                    self.assertTrue(house.envelope['surfaces'])


class Editing(unittest.TestCase):
    def test_random_edits_never_break_the_file(self):
        dice, count = random.Random(4), 0
        for name in ('bar', 'L', 'two storeys'):
            now = starter(name)[0]
            for _ in range(45):
                house = House(now)
                box = dice.choice(house.boxes)['id'] if house.boxes else ''
                action, args = dice.choice([
                    ('move_wall', dict(name=dice.choice(house.walls).id, distance=dice.choice([-.5, -.2, .2, .5]))),
                    ('move_wall', dict(name=dice.choice(house.walls).id, distance=dice.choice([-.5, -.2, .2, .5]))),
                    ('add_opening', dict(wall=dice.choice(house.walls).id, kind=dice.choice(['window', 'door', 'open']))),
                    ('add_box', dict(kind=dice.choice(sorted(KINDS)), at=[dice.uniform(0, 10), dice.uniform(0, 7)])),
                    ('move_box', dict(name=box, dx=.3, dy=-.2)), ('turn_box', dict(name=box)),
                    ('remove', dict(kind='opening', name=dice.choice(house.openings).id if house.openings else '')),
                    ('furnish', dict(room=dice.choice(house.rooms)['id'], fresh=dice.random() < .5))])
                before = json.dumps(now)
                try:
                    now, changed = edit.do(now, action, args)
                    rooms.study(changed)
                    drawing.plan(changed)
                    count += 1
                except HouseError:
                    self.assertEqual(json.dumps(now), before, f'{action} changed the house and then refused')
        self.assertGreater(count, 60)

    def test_windows_line_up(self):
        data = copy.deepcopy(starter('bar')[0])
        wall = next(w for w in data['walls'] if sum(o.get('kind', 'window') == 'window' for o in w.get('openings', [])) > 1)
        o = next(o for o in wall['openings'] if o.get('kind', 'window') == 'window')
        o['head'] -= .2
        self.assertTrue(edit.uneven(House(data)))
        self.assertEqual(edit.uneven(edit.do(data, 'line_up', {})[1]), [])


class Furniture(unittest.TestCase):
    def test_rooms_get_what_they_need(self):
        house = starter('bar')[1]
        kinds = {b['kind'] for b in house.boxes}
        self.assertLessEqual({'kitchen', 'fridge', 'table', 'sofa', 'bed', 'cupboard', 'toilet', 'basin'}, kinds)

    def test_pieces_stay_in_their_room_and_apart(self):
        for name in STARTERS:
            house = starter(name)[1]
            own = [b for b in house.boxes if b['kind'] and b['kind'] not in ('rug', 'wall units', 'stairs')]
            for i, a in enumerate(own):
                for b in own[i + 1:]:
                    over = np.minimum(a['max'], b['max']) - np.maximum(a['min'], b['min'])
                    self.assertFalse((over > .02).all(), f'{name}: {a["id"]} and {b["id"]} overlap')
                middle = (np.array(a['min']) + a['max'])[:2] / 2
                self.assertTrue(any(house_inside(r['outline'], middle) for r in house.rooms), f'{name}: {a["id"]} is outside')

    def test_filling_again_changes_nothing_and_clearing_starts_over(self):
        data = starter('bar')[0]
        self.assertEqual(edit.furnish(data)['boxes'], data['boxes'])
        empty = without_boxes(data)
        self.assertGreater(len(edit.furnish(empty)['boxes']), 15)
        self.assertEqual(empty['boxes'], [])

    def test_every_kind_has_a_shape_a_symbol_and_a_place(self):
        base = without_boxes(starter('large')[0])
        for kind in KINDS:
            with self.subTest(kind):
                data, house = edit.do(base, 'add_box', dict(kind=kind, at=[3, 3]))
                b = next(b for b in house.boxes if b['kind'] == kind)
                solids = blocks(house, b)
                self.assertTrue(solids)
                for low, high, *_ in solids:
                    self.assertTrue((np.array(high) > np.array(low) - 1e-9).all())
                ET.fromstring(drawing.plan(house))
                self.assertTrue(model.model(house))


def house_inside(outline, p):
    from houseplan.house import inside
    return inside(outline, *p)


class Walking(unittest.TestCase):
    def test_a_blocked_door_is_found(self):
        data = copy.deepcopy(starter('bar')[0])
        house = House(data)
        room = next(r for r in house.rooms if rooms.use(house, r) == 'bath')
        p = np.array(room['outline'])
        low, high = p.min(0) + .02, p.max(0) - .02
        data['boxes'] = [b for b in data['boxes'] if not house_inside(room['outline'], (np.array(b['min'])[:2] + np.array(b['max'])[:2]) / 2)]
        next(r for r in data['rooms'] if r['id'] == room['id'])['grid'] = False
        data['boxes'].append(dict(id='Crate', min=[*low.tolist(), 0], max=[*high.tolist(), 1.5]))
        self.assertIn(room['id'], walk(House(data))['unreached'])

    def test_a_narrow_gap_is_measured(self):
        data = without_boxes(starter('bar')[0])
        house = House(data)
        hall = next(r for r in house.rooms if r['id'] == 'Hall')
        p = np.array(hall['outline'])
        low, high = p.min(0), p.max(0)
        x = float((low[0] + high[0]) / 2)
        data['boxes'] = [dict(id='Chest', kind='cupboard', min=[x - .4, float(low[1]), 0], max=[x + .4, float(high[1]) - .7, .9])]
        found = walk(House(data))
        self.assertEqual(found['unreached'], [])
        near = [q['width'] for q in found['pinches'] if q['room'] == 'Hall']
        self.assertTrue(near)
        self.assertAlmostEqual(min(near), .7, delta=.08)

    def test_paths_keep_to_the_floor(self):
        house = starter('two storeys')[1]
        found = walk(house)
        self.assertTrue({w['level'] for w in found['ways']} >= {0, 1})
        tall = [b for b in house.boxes if b['kind'] in ('cupboard', 'fridge', 'bed', 'sofa', 'kitchen')]
        floors = [z for z, _ in model.levels(house)]
        for w in found['ways']:
            for x, y in w['points']:
                for b in tall:
                    if abs(b['min'][2] - floors[w['level']]) < .3:
                        self.assertFalse(b['min'][0] + .05 < x < b['max'][0] - .05 and b['min'][1] + .05 < y < b['max'][1] - .05, f'{w["room"]} goes through {b["id"]}')


class Rooms(unittest.TestCase):
    def check(self, data, room, part):
        found = rooms.study(House(data))
        return next((c for r in found['rooms'] if r['id'] == room for c in r['checks'] if part in c['text']), None)

    def test_too_close_to_the_kitchen(self):
        data = copy.deepcopy(starter('bar')[0])
        kitchen = next(b for b in data['boxes'] if b.get('kind') == 'kitchen')
        house = House(data)
        room = next(r['id'] for r in house.rooms if house_inside(r['outline'], [(kitchen['min'][i] + kitchen['max'][i]) / 2 for i in (0, 1)]))
        self.assertEqual(self.check(data, room, 'front of')['mark'], 'good')
        # An island half a metre in front of the worktop, on its open side.
        flat = kitchen['max'][0] - kitchen['min'][0] > kitchen['max'][1] - kitchen['min'][1]
        middle = np.array(next(r['outline'] for r in house.rooms if r['id'] == room)).mean(0)
        axis = 1 if flat else 0
        side = 1 if middle[axis] > (kitchen['min'][axis] + kitchen['max'][axis]) / 2 else -1
        edge = kitchen['max'][axis] if side > 0 else kitchen['min'][axis]
        low, high = list(kitchen['min']), list(kitchen['max'])
        low[axis], high[axis] = sorted((edge + side * .5, edge + side * 1.1))
        data['boxes'] = [b for b in data['boxes'] if b.get('kind') not in ('table', 'round table')] + [dict(id='Block', kind='island', min=low, max=high)]
        self.assertIn(self.check(data, room, 'front of')['mark'], ('tight', 'poor'))

    def test_furniture_in_a_wall_or_in_another_piece_is_said(self):
        data = copy.deepcopy(starter('bar')[0])
        sofa, table = (next(b for b in data['boxes'] if b.get('kind') == k) for k in ('sofa', 'table'))
        for k in (0, 1):
            sofa['min'][k], sofa['max'][k] = table['min'][k], table['min'][k] + sofa['max'][k] - sofa['min'][k]
        bed = next(b for b in data['boxes'] if b.get('kind') == 'bed')
        wide = bed['max'][1] - bed['min'][1]
        bed['min'][1], bed['max'][1] = -.3, wide - .3
        said = [c['text'] for c in rooms.study(House(data))['house'] if c['mark'] == 'poor']
        self.assertTrue(any('same place' in t and 'Sofa' in t for t in said), said)
        self.assertIn(f'{bed["id"]} stands partly in a wall.', said)

    def test_space_in_front_stops_at_a_closed_door(self):
        """A way through an open doorway counts, but a door is measured shut."""
        data = dict(format=2, name='Two rooms', site=dict(latitude=50, longitude=10), rooms=[dict(id='WC', outline=[[0, 0], [1, 0], [1, 2.5], [0, 2.5]], height=2.6), dict(id='Hall', outline=[[0, 2.6], [1, 2.6], [1, 5], [0, 5]], height=2.6)],
                    walls=[{'id': 'Between', 'from': [0, 2.55], 'to': [1, 2.55], 'thickness': .1, 'top': 2.6, 'openings': [dict(id='Door', kind='door', at=.5, width=.8, head=2.1)]}],
                    boxes=[dict(id='Toilet', kind='toilet', min=[.3, 0, 0], max=[.7, .7, .8], faces='north')])
        for kind, space in (('door', 1.8), ('open', 9)):
            data['walls'][0]['openings'][0]['kind'] = kind
            h = House(copy.deepcopy(data))
            self.assertAlmostEqual(Floor(h).ahead(h.boxes[0]), space, places=2)

    def test_what_is_missing_is_said(self):
        data = copy.deepcopy(starter('bar')[0])
        data['boxes'] = [b for b in data['boxes'] if b.get('kind') != 'toilet']
        text = ' '.join(rooms.advice(rooms.study(House(data))))
        self.assertIn('toilet', text.lower())

    def test_the_plain_form_can_be_sent(self):
        found = rooms.plain(rooms.study(starter('two storeys')[1]))
        json.dumps(found)
        for r in found['rooms']:
            for c in r['checks']:
                self.assertIn(c['mark'], ('good', 'tight', 'poor', 'note'))


class Drawings(unittest.TestCase):
    def test_everything_is_drawn_and_named(self):
        for name in STARTERS:
            house = starter(name)[1]
            text = ''.join(drawing.plan(house, i) for i in range(len(model.levels(house))))
            for r in house.rooms:
                self.assertIn(r['id'], text)
            for c in drawing.cuts(house):
                ET.fromstring(drawing.section(house, c))
            for _, way in drawing.elevations(house):
                ET.fromstring(drawing.elevation(house, way))

    def test_names_are_escaped(self):
        data = copy.deepcopy(starter('bar')[0])
        nasty = '</script><img src=x onerror=alert(1)>'
        data['name'] = data['rooms'][0]['id'] = nasty
        for b in data['boxes'][:1]:
            b['id'] = '"><svg onload=alert(1)>'
        house = House(data)
        ET.fromstring(drawing.plan(house, live=True))
        with tempfile.TemporaryDirectory() as temp:
            for text in (page.page(house), book.document(house, Path(temp))):
                self.assertNotIn('<img src=x', text)
                self.assertNotIn('<svg onload', text)

    def test_a_cut_never_runs_inside_a_wall(self):
        for name in STARTERS:
            house = starter(name)[1]
            for c in drawing.cuts(house):
                axis = 'xy'.index(c['across'])
                for w in house.walls:
                    if abs(w.along[axis]) < .1:
                        self.assertGreater(abs(c['at'] - w.a[axis]), w.thickness / 2, f'{name}: cut along {w.id}')


class Model(unittest.TestCase):
    def test_the_page_never_holds_the_place(self):
        data = copy.deepcopy(starter('bar')[0])
        data['site'].update(zip(('latitude', 'longitude'), (47.12345, 8.98765)))
        data['notes'] = 'Plot 12/345 beside the mill'
        house = House(data)
        with tempfile.TemporaryDirectory() as temp:
            for text in (json.dumps(model.model(house)), page.page(house), book.document(house, Path(temp))):
                # Points of drawings are numbers too, and one can look like a latitude by chance.
                text = re.sub(r'(?<= )d="[-\d\s.MLHVACQZ]+"', '', text)
                for secret in ('47.12', '8.987', '12/345', 'mill'):
                    self.assertNotIn(secret, text)

    def test_rooms_have_a_view_and_a_floor(self):
        m = model.model(starter('two storeys')[1])
        names = [v['name'] for v in m['views']]
        for name in ('Living', 'Bathroom', 'Bedroom', 'Living, kitchen'):
            self.assertIn(name, names)
        finish = {r['id']: r['finish'] for r in m['rooms']}
        self.assertEqual((finish['Bathroom'], finish['Living']), ('tiles', 'wood'))

    def test_faces_are_flat_and_finite(self):
        for name in ('two storeys', 'L'):
            for s in model.shapes(starter(name)[1]):
                p = np.array(s.points, float)
                self.assertTrue(np.isfinite(p).all())
                self.assertGreaterEqual(len(p), 3)


class Sharing(unittest.TestCase):
    def test_the_copy_gives_nothing_away(self):
        with tempfile.TemporaryDirectory() as temp:
            data = copy.deepcopy(starter('bar')[0]) | dict(name='Miller home', notes='Behind the mill')
            data['site'].update(zip(('latitude', 'longitude', 'bearing', 'weather'), (47.12345, 8.98765, 213.47, 'Milltown.epw')))
            path = Path(temp) / 'miller.json'
            path.write_text(edit.pretty(data), encoding='utf-8')
            code, said = quiet('share', path, '--name', 'A house', '-o', Path(temp) / 'out')
            self.assertEqual(code, 0, said)
            for f in (Path(temp) / 'out').iterdir():
                raw = f.read_bytes()
                for secret in (b'47.12', b'8.987', b'213.47', b'Mill', b'mill.', str(Path.home()).encode(), temp.encode()):
                    self.assertNotIn(secret, raw, f'{f.name} holds {secret}')
            site = json.loads((Path(temp) / 'out' / 'house.json').read_text(encoding='utf-8'))['site']
            self.assertEqual((site['latitude'], site['longitude'], site['bearing']), (47, 9, 215))
            self.assertEqual(quiet('share', path, '-o', Path(temp) / 'out')[0], 1)

    def test_starters_of_many_sizes_can_be_walked_through(self):
        for k in [dict(length=n, depth=d) for n, d in ((9, 7.5), (10, 6.5), (11, 10), (12, 8.5), (16, 7.5))] + [dict(shape='L', length=n, depth=d) for n, d in ((12, 6.5), (16, 8.5))] + [dict(storeys=2, length=n, depth=d) for n, d in ((9, 7.4), (13, 10))]:
            with self.subTest(**k):
                found = rooms.study(House(edit.start(**k)))
                self.assertEqual(found['walk']['unreached'], [])
                self.assertFalse([c['text'] for r in found['rooms'] for c in r['checks'] if c['mark'] == 'poor'])


class Costs(unittest.TestCase):
    def prices(self, **changes):
        house = starter('bar')[1]
        p = cost.blank(house, 'Somewhere')
        for v in p['items'].values():
            v.update(low=100, high=200, sources=[dict(name='Example', date='2026-06-01')])
        p['shares'] = {'site setup': [0, 0], 'design and permits': [10, 10], 'contingency': [10, 20]}
        return house, p | changes

    def test_amounts_match_the_house(self):
        house = starter('bar')[1]
        q = cost.quantities(house)
        self.assertAlmostEqual(q['windows'][1], sum(o.area for o in house.windows if o.exterior))
        self.assertAlmostEqual(q['electrics'][1], sum(r['area'] for r in house.rooms if r['heated']))
        self.assertGreater(q['roof: timber roof'][1], q['groundworks'][1])
        two = cost.quantities(starter('two storeys')[1])
        self.assertEqual(two['stairs'][1], 1)
        self.assertGreater(two['upper floor'][1], 40)

    def test_shares_add_up(self):
        house, p = self.prices()
        r = cost.estimate(house, p, date(2026, 7, 1))
        base = sum(v['total'][0] for v in r['rows'])
        self.assertAlmostEqual(r['total'][0], base * 1.1 * 1.1)
        self.assertAlmostEqual(r['total'][1], base * 2 * 1.1 * 1.2)
        self.assertEqual((r['missing'], r['doubts']), ([], []))

    def test_gaps_and_old_prices_are_named(self):
        house, p = self.prices()
        p['items']['windows'].update(low=None, high=None)
        p['items']['heating']['sources'] = []
        r = cost.estimate(house, p, date(2028, 1, 1))
        self.assertIn('Windows and glazed doors', r['missing'])
        self.assertTrue(any('no source' in d for d in r['doubts']))
        self.assertTrue(any('2026-06-01' in d for d in r['doubts']))

    def test_a_whole_house_price_checks_the_sum(self):
        house, p = self.prices()
        p['whole_house'].update(low=1e5, high=2e5, sources=[dict(name='x')])
        self.assertTrue(any('outside the published range' in d for d in cost.estimate(house, p, date(2026, 7, 1))['doubts']))

    def test_bad_files_are_refused(self):
        house, good = self.prices()
        for change in (lambda p: p['items']['windows'].update(low=9, high=1), lambda p: p['items']['windows'].update(high=None), lambda p: p['items']['windows'].update(low='9'),
                       lambda p: p['items']['windows'].update(unit='litre'), lambda p: p['items']['windows'].update(sources=[dict(name='x', date='May')]),
                       lambda p: p.update(currency=''), lambda p: p['shares'].update(luck=[1, 2]), lambda p: p['shares'].update(contingency=[1, 200]), lambda p: p['whole_house'].update(low=3, high=2)):
            bad = copy.deepcopy(good)
            change(bad)
            with self.assertRaises(HouseError):
                cost.check_prices(bad)
        cost.check_prices(good)


class Exports(unittest.TestCase):
    def test_dxf_is_well_formed(self):
        house = starter('two storeys')[1]
        for i in (0, 1):
            lines = export.dxf(house, i).splitlines()
            self.assertEqual(len(lines) % 2, 0)
            pairs = list(zip(lines[::2], lines[1::2]))
            for code, _ in pairs:
                int(code)
            self.assertEqual(pairs[-1], ('0', 'EOF'))
            self.assertEqual(sum(v == 'SECTION' for c, v in pairs if c == '0'), sum(v == 'ENDSEC' for c, v in pairs if c == '0'))

    def test_obj_points_exist(self):
        text, colours = export.obj(starter('bar')[1])
        points = len(re.findall(r'^v ', text, re.M))
        used = [int(n) for line in re.findall(r'^f (.*)$', text, re.M) for n in re.findall(r'(\d+)(?:/\S*)?', line)]
        self.assertEqual((min(used), max(used)), (1, points))
        self.assertLessEqual(set(re.findall(r'^usemtl (\S+)', text, re.M)), set(re.findall(r'^newmtl (\S+)', colours, re.M)))


class Server(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'home.json'
        self.path.write_text(edit.pretty(starter('bar')[0]), encoding='utf-8')
        self.editor = page.Editor(self.path, Path(self.temp.name) / 'home results', 0)
        threading.Thread(target=self.editor.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.editor.server.shutdown()
        self.editor.server.server_close()
        self.temp.cleanup()

    def ask(self, path, body=None, **headers):
        request = urllib.request.Request(self.editor.url.rstrip('/') + path, None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as err:
            with err:
                return err.code, err.read()

    def test_only_this_page_can_change_the_file(self):
        data = starter('bar')[0]
        self.assertEqual(self.ask('/save', dict(data=data))[0], 403)
        self.assertEqual(self.ask('/save', dict(data=data), **{'X-Houseplan': 'guess'})[0], 403)
        self.assertNotEqual(self.ask('/', Host='evil.example')[0], 200)
        for name in ('/report/../home.json', '/study/home.json', '/study/%2e%2e/home.json', '/etc/passwd'):
            self.assertEqual(self.ask(name)[0], 404)

    def test_change_and_save(self):
        key, before = {'X-Houseplan': self.editor.token}, self.path.read_bytes()
        status, text = self.ask('/do', dict(data=starter('bar')[0], action='add_box', args=dict(kind='desk', at=[3, 3])), **key)
        got = json.loads(text)
        self.assertEqual(status, 200)
        self.assertIn('rooms', got['model']['study'])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.ask('/save', dict(data=got['data']), **key)[0], 200)
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')), got['data'])
        self.assertEqual(self.path.with_name('home.before.json').read_bytes(), before)
        status, text = self.ask('/do', dict(data=starter('bar')[0], action='move_wall', args=dict(name='nothing', distance=1)), **key)
        self.assertEqual(status, 422)
        self.assertTrue(json.loads(text)['error'])
        house = self.path.read_bytes()
        self.assertEqual(self.ask('/place', dict(rules='us'))[0], 403)
        self.assertEqual(self.ask('/place', dict(rules='us'), **key)[0], 200)
        self.assertEqual(self.ask('/place', dict(rules='mars'), **key)[0], 422)
        got = json.loads(self.ask('/do', dict(data=starter('bar')[0]), **key)[1])
        self.assertTrue(got['model']['us'] and got['model']['rules'])
        self.assertEqual(self.path.read_bytes(), house)


class Place(unittest.TestCase):
    """Local rules, the plot, units and the weather service, which is played by a small server here."""

    def rows(self, house, **rules):
        here = local.blank()
        here['rules'] = {k: dict(value=v) for k, v in rules.items()}
        return {r['key']: r for r in local.compare(house, here)}

    def test_every_set_is_whole_and_has_sources(self):
        for name, s in SETS.items():
            here = local.apply_set(local.blank(), name)
            local.check_local(here)
            for key, r in here['rules'].items():
                self.assertIn(key, RULES)
                self.assertTrue(r['source']['name'], (name, key))
                if name != 'europe':
                    self.assertTrue(r['source']['url'].startswith('https://') and r['section'], (name, key))

    def test_places_lead_to_rules_and_money(self):
        for place, rules, coin in ((('Czechia', ''), 'cz', 'CZK'), (('Germany', 'Bavaria'), 'de-by', 'EUR'), (('Germany', ''), 'europe', 'EUR'), (('Italy', ''), 'europe', 'EUR'), (('usa', 'Ohio'), 'us', 'USD'),
                                   (('England', ''), 'england', 'GBP'), (('Scotland', ''), 'europe', 'GBP'), (('Atlantis', ''), None, None)):
            self.assertEqual((find(*place), money(place[0])), (rules, coin), place)

    def test_sizes_are_measured_and_compared(self):
        house = starter('bar')[1]
        low = min(r['height'] for r in house.rooms if r['height'])
        self.assertEqual(self.rows(house, ceiling_living=low - .1)['ceiling_living']['mark'], 'good')
        self.assertEqual(self.rows(house, ceiling_living=low)['ceiling_living']['mark'], 'good')
        got = self.rows(house, ceiling_living=low + .1)['ceiling_living']
        self.assertEqual((got['mark'], got['found']), ('poor', f'{low:.2f} m'))
        self.assertEqual(self.rows(house, top=30)['top']['mark'], 'good')
        self.assertEqual(self.rows(house, top=2)['top']['mark'], 'poor')
        self.assertEqual(self.rows(house, boundary=2)['boundary']['mark'], 'note')

    def test_stairs_whose_steps_were_counted(self):
        house = starter('two storeys')[1]
        data = json.loads(json.dumps(house.data))
        b = next(b for b in data['boxes'] if b.get('kind') == 'stairs')
        up, run = b['max'][2] - b['min'][2], max(b['max'][i] - b['min'][i] for i in (0, 1))
        b['steps'] = 12
        house = House(json.loads(json.dumps(data)))
        got = self.rows(house, stair_rise=.19, stair_going=.23)
        self.assertIn('12 steps', got['stair_rise']['where'])
        self.assertEqual([self.rows(house, **{k: v})[k]['mark'] for k, v in (('stair_rise', up / 12 + .005), ('stair_rise', up / 12 - .005), ('stair_going', run / 11 - .005), ('stair_going', run / 11 + .005))], ['good', 'poor', 'good', 'poor'])
        # The last one is the floor above, so eleven are drawn.
        tops = {round(q[1][2], 3) for q in blocks(house, next(b for b in house.boxes if b['kind'] == 'stairs')) if q[2] == OAK}
        self.assertEqual(len(tops), 11)
        for bad in (1, 2.5, True):
            with self.assertRaises(HouseError):
                House(json.loads(json.dumps(data | dict(boxes=[b | dict(steps=bad)]))))

    def test_the_floor_is_open_above_a_stair_that_turns(self):
        """Two flights with a landing between them: the floor above is open over all three, and a shelf below it changes nothing."""
        square = lambda f: dict(id=f'Room {f:g}', outline=[[0, 0], [5, 0], [5, 4], [0, 4]], height=2.5, floor=f)
        flights = [dict(id='Up', kind='stairs', faces='south', steps=7, min=[0, 1, 0], max=[.9, 2.6, 1.4]), dict(id='Landing', min=[0, 2.6, 1.3], max=[2, 3.6, 1.4]), dict(id='On', kind='stairs', faces='north', steps=7, min=[1.1, 1, 1.4], max=[2, 2.6, 2.8])]
        house = House(dict(format=2, name='Turn', site=dict(latitude=50, longitude=10), rooms=[square(0), square(2.8)], boxes=[*flights, dict(id='Shelf', min=[4, 0, 2.5], max=[5, .4, 2.55])],
                           walls=[{'id': f'W{i}', 'from': a, 'to': b, 'thickness': .2, 'top': 5.4} for i, (a, b) in enumerate((([0, -.1], [5, -.1]), ([5.1, 0], [5.1, 4]), ([5, 4.1], [0, 4.1]), ([-.1, 4], [-.1, 0])))],
                           surfaces=[dict(id='Roof', roof=True, points=[[-1, -1, 5.4], [6, -1, 5.4], [6, 5, 5.4], [-1, 5, 5.4]])]))
        self.assertEqual({b['id'] for b in stairwell(house, 2.8)}, {'Up', 'Landing', 'On'})
        self.assertEqual(stairwell(house, 0), [])
        area = sum(abs(polygon_area([p[:2] for p in s.points])) for s in model.shapes(house) if s.kind == 'floor' and abs(s.points[0][2] - 2.8) < .01)
        self.assertAlmostEqual(area, 20 - 2 * .9 * 1.6 - 2, delta=.01)

    def test_a_slope_counts_where_one_can_stand(self):
        """A room 4 m wide under a roof from 1 m to 3 m: half of it is above 2 m."""
        data = dict(format=2, name='Attic', site=dict(latitude=50, longitude=10), rooms=[dict(id='Bedroom', outline=[[0, 0], [4, 0], [4, 4], [0, 4]], open_to_roof=True)],
                    walls=[{'id': 'South', 'from': [0, -.1], 'to': [4, -.1], 'thickness': .2, 'top': 'roof'}], surfaces=[dict(id='Roof', roof=True, points=[[-1, -1, .5], [5, -1, 3.5], [5, 5, 3.5], [-1, 5, .5]])])
        house = House(data)
        h = local.heights(house, house.rooms[0])
        self.assertAlmostEqual(float(np.median(h)), 2, delta=.06)
        for share, need, mark in ((50, 1.9, 'good'), (50, 2.1, 'poor'), (25, 2.4, 'good'), (25, 2.6, 'poor')):
            self.assertEqual(self.rows(house, ceiling_living=need, slope_share=share)['ceiling_living']['mark'], mark, (share, need))
        # Floor under 2 m is left out, so half of what remains is above 2.5 m.
        self.assertEqual(self.rows(house, ceiling_living=2.45, slope_ignore=2)['ceiling_living']['mark'], 'good')

    def test_stairs_and_escape_windows(self):
        house = starter('two storeys')[1]
        got = self.rows(house, stair_rise=.19, stair_width=.8, escape_area=.5, escape_sill=1.1)
        self.assertLessEqual({'stair_rise', 'stair_width', 'escape_area', 'escape_sill'}, set(got))
        self.assertNotIn('note', [r['mark'] for r in got.values()])
        self.assertEqual(self.rows(house, stair_width=3)['stair_width']['mark'], 'poor')
        self.assertEqual(self.rows(house, escape_area=9)['escape_area']['mark'], 'poor')

    def test_distances_to_the_boundary(self):
        house = starter('bar')[1]
        here = local.blank()
        w, d = np.ptp(np.vstack([r['outline'] for r in house.rooms]), 0)
        here['plot'] = dict(outline=local.plot_from_size(house, f'{w + 10:.4f}x{d + 10:.4f}'))
        here['rules'] = dict(boundary=dict(value=2), built_share=dict(value=90))
        got = {r['key']: r for r in local.compare(house, here)}
        thick = max(w.thickness for w in house.walls if w.id == got['boundary']['where'].split(' and ')[0])
        self.assertAlmostEqual(float(got['boundary']['found'].split()[0]), 5 - thick, delta=.02)
        self.assertEqual((got['boundary']['mark'], got['built_share']['mark']), ('good', 'good'))

    def test_corners_keep_their_size_and_not_their_place(self):
        house = starter('bar')[1]
        lat, lon = 47.1, 14.2
        dy, dx = 20 / 110574, 30 / (111320 * np.cos(np.radians(lat)))
        outline, (a, b) = local.plot_from_corners(house, [(lat, lon), (lat, lon + dx), (lat + dy, lon + dx), (lat + dy, lon)])
        self.assertAlmostEqual(abs(polygon_area(outline)), 600, delta=1)
        self.assertLess(np.abs(outline).max(), 60)
        for text in ('91, 0', '10', 'here', '1, 2, 3'):
            with self.assertRaises(HouseError):
                local.degrees(text)
        self.assertEqual(local.degrees('33.9 S, 18.4 E'), (-33.9, 18.4))

    def test_bad_local_files_are_refused(self):
        for change in (dict(format=2), dict(units='yards'), dict(rules=dict(luck=dict(value=1))), dict(rules=dict(boundary=dict(value='2'))), dict(rules=dict(boundary=dict(value=-1))), dict(rules=dict(boundary=dict(value=2, source=dict(url='javascript:alert(1)')))),
                       dict(plot=dict(outline=[[0, 0], [1, 0]])), dict(plot=dict(outline=[[0, 0], [1, 0], [float('nan'), 2]])), dict(place='x')):
            with self.assertRaises(HouseError, msg=str(change)):
                local.check_local(local.blank() | change)

    def test_feet_and_inches(self):
        for metric, us in (('A gap of 0.80 m here', 'A gap of 2′ 7″ here'), ('0.9 by 4 m', '0.9 by 13′ 1″'), ('2.44 m', '8′ 0″'), ('10 m² of window', '108 sq ft of window'), ('0.30 W/m²', '0.30 W/m²'), ('6 to 9 m', '19′ 8″ to 29′ 6″'), ('1,280 m²', '13,778 sq ft'), ('90 mm', '90 mm')):
            self.assertEqual(units.words(metric), us)

    def test_from_a_country_to_a_study(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'home.json'
            quiet('new', path)
            code, said = quiet('place', path, '--country', 'Austria', '--plot', '30x40')
            self.assertEqual(code, 0, said)
            self.assertIn('Compared with Austria', said)
            code, said = quiet('place', path, '--corners', '47.10012, 14.20034; 47.10012, 14.20074; 47.09972, 14.20074; 47.09972, 14.20034')
            self.assertEqual(code, 0, said)
            kept = local.local_file(path).read_text(encoding='utf-8') + path.read_text(encoding='utf-8')
            for exact in ('47.10', '14.20', '47.09'):
                self.assertNotIn(exact, kept)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['site']['latitude'], 47.1)
            quiet('cost', path, '--template')
            prices = json.loads((Path(temp) / 'home prices.json').read_text(encoding='utf-8'))
            self.assertEqual((prices['region'], prices['currency']), ('Austria', 'EUR'))
            self.assertEqual(quiet('book', path, '-o', Path(temp) / 'home.html')[0], 0)
            text = (Path(temp) / 'home.html').read_text(encoding='utf-8')
            for part in ('Sizes and local rules', 'OIB-Richtlinie 3', 'Where it stands', 'What to settle, and with whom'):
                self.assertIn(part, text)
            quiet('share', path)
            self.assertFalse(any('local' in p.name and p.name != 'home local.json' for p in Path(temp).iterdir()))
            code, said = quiet('place', path, '--skip')
            self.assertNotIn('Still open', said)
            self.assertNotIn('Compared', said)
            # Units of the United States run through the texts and the drawings.
            quiet('place', path, '--country', 'United States')
            quiet('book', path, '-o', Path(temp) / 'us.html')
            text = re.sub(r'<script.*?</script>|<style.*?</style>', '', (Path(temp) / 'us.html').read_text(encoding='utf-8'), flags=re.S)
            shown = re.sub(r'<[^>]+>', '|', text)
            self.assertIn('sq ft', shown)
            self.assertEqual(re.findall(r'\d m(?:²)?(?![\w²])', shown), [])

    def test_the_weather_service(self):
        asked = []

        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                asked.append(self.path)
                sea = 'lat=0.0' in self.path
                body = json.dumps(dict(message='Location over the sea. Please, select another location')).encode() if sea else (ROOT / 'examples' / 'invented-weather.epw').read_bytes()
                self.send_response(400 if sea else 200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as temp, unittest.mock.patch.dict('os.environ', HOUSEPLAN_PVGIS=f'http://127.0.0.1:{server.server_address[1]}/tmy'):
                path = Path(temp) / 'home.json'
                quiet('new', path)
                code, said = quiet('place', path, '--at', '47.123456, 14.234567', '--get-weather')
                self.assertEqual(code, 0, said)
                self.assertEqual(asked, ['/tmy?lat=47.1&lon=14.2&outputformat=epw'])
                self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['site']['weather'], 'home weather.epw')
                self.assertEqual(quiet('place', path, '--get-weather')[0], 1)
                other = Path(temp) / 'other.json'
                quiet('new', other)
                code, said = quiet('place', other, '--at', '0, 0', '--get-weather')
                self.assertEqual(code, 1)
                self.assertIn('over the sea', said)
                self.assertFalse((Path(temp) / 'other weather.epw').exists())
        finally:
            server.shutdown()
            server.server_close()


class Attacked(unittest.TestCase):
    """What a red-team pass broke, kept fixed."""

    def said(self, change):
        data = copy.deepcopy(starter('bar')[0])
        change(data)
        with self.assertRaises(HouseError) as got:
            House(data)
        return str(got.exception)

    def test_messages_name_the_real_mistake(self):
        def bow_tie(d):
            d['rooms'][0]['outline'][1], d['rooms'][0]['outline'][2] = d['rooms'][0]['outline'][2], d['rooms'][0]['outline'][1]
        self.assertIn('crosses itself', self.said(bow_tie))
        self.assertIn('above the ceiling', self.said(lambda d: [r.update(height=1.2, open_to_roof=False) for r in d['rooms']]))
        self.assertIn('Basements', self.said(lambda d: d['rooms'].append(dict(id='Cellar', outline=d['rooms'][0]['outline'], floor=-2.7, height=2.4))))

    def test_an_upper_floor_needs_stairs(self):
        data = copy.deepcopy(starter('two storeys')[0])
        poor = lambda: [c['text'] for c in rooms.study(House(copy.deepcopy(data)))['house'] if c['mark'] == 'poor']
        self.assertEqual([t for t in poor() if 'stairs' in t], [])
        data['boxes'] = [b for b in data['boxes'] if b.get('kind') != 'stairs']
        self.assertTrue(any('No stairs' in t for t in poor()))

    def test_an_open_platform_can_be_walked(self):
        data = copy.deepcopy(starter('bar')[0])
        data['rooms'].append(dict(id='Platform', outline=[[3, 3], [5, 3], [5, 5], [3, 5]], floor=9, height=2.4))
        rooms.study(House(data))

    def test_script_in_names_stays_text(self):
        data = copy.deepcopy(starter('bar')[0])
        evil = '</script><img src=x onerror=alert(1)>'
        data['name'] = data['rooms'][0]['id'] = evil
        house = House(data)
        here = local.apply_set(local.blank(), 'us') | dict(country=evil)
        here['rules']['ceiling_living'].update(notes=evil, section=evil)
        for text in (book.document(house, Path('none'), None, here), page.page(house, None, 'token', None, here)):
            self.assertNotIn('<img src=x', text)


class Commands(unittest.TestCase):
    def test_from_nothing_to_a_study(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'home.json'
            self.assertEqual(quiet('new', path, '--storeys', 2)[0], 0)
            self.assertEqual(quiet('new', path)[0], 1)
            for command in ('check', 'rooms', 'draw', 'view'):
                self.assertEqual(quiet(command, path)[0], 0, command)
            names = {p.name for p in (Path(temp) / 'home drawings').iterdir()}
            self.assertLessEqual({'plan.svg', 'plan level 1.svg', 'plan.dxf', 'house.obj', 'house.mtl', 'section 1.svg'}, names)
            self.assertEqual(quiet('cost', path)[0], 1)
            self.assertEqual(quiet('cost', path, '--template', '--region', 'Somewhere')[0], 0)
            prices = Path(temp) / 'home prices.json'
            p = json.loads(prices.read_text(encoding='utf-8'))
            p['items']['windows'].update(low=400, high=700)
            prices.write_text(json.dumps(p), encoding='utf-8')
            quiet('cost', path, '--template')
            self.assertEqual(json.loads(prices.read_text(encoding='utf-8'))['items']['windows']['low'], 400)
            code, text = quiet('cost', path, '--json')
            self.assertEqual(json.loads(text)['rows'][0]['label'], 'Windows and glazed doors')
            self.assertEqual(quiet('furnish', path, '--fresh')[0], 0)
            self.assertTrue((Path(temp) / 'home.before.json').exists())
            self.assertEqual(quiet('book', path, '-o', Path(temp) / 'home.html')[0], 0)

    def test_a_wrong_file_gets_a_plain_message(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'bad.json'
            for text in ('{', '[]', '{}', '{"format": 9}'):
                path.write_text(text, encoding='utf-8')
                code, said = quiet('check', path)
                self.assertEqual(code, 1, text)
                self.assertTrue(said.startswith('houseplan: '), said)

    def test_the_example_is_in_order(self):
        house = load(EXAMPLE)
        self.assertEqual(rooms.study(house)['walk']['unreached'], [])
        self.assertEqual(rooms.advice(rooms.study(house)), [])


if __name__ == '__main__':
    unittest.main()

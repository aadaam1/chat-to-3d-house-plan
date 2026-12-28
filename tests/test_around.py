"""Neighbours traced from a picture, what they do to the sun, and the pieces of a plan that open or stand in the way."""
import datetime
import io
import json
import math
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import numpy as np

from greenfield.__main__ import main
from greenfield.around import START, merged, shadow_cost, sun_height, trace
from greenfield.edit import change, start
from greenfield.furniture import blocks, hinge, spots
from greenfield.house import House, HouseError
from greenfield.model import shapes, views
from greenfield.review import prompts, things
from greenfield.rooms import study
from greenfield.scene import outside, rotation
from greenfield.shade import reach, sun_hours
from greenfield.share import clean
from greenfield.weather import sun_path

DAY = 31 + 28 + 31 + 30 + 31 + 12 - 1  # 12 June, counted from 0


def plain(**more):
    data = start('Test', 'bar', 12, 8, 'gable', 35, 47, 15, None, 1, 'temperate', True)
    data.update(more)
    return data


def room(boxes, openings=()):
    """One room of 6 by 5 m with the given furniture."""
    walls = [dict(id=n, **{'from': a, 'to': b}, thickness=.2, top=2.6, openings=[o for w, o in openings if w == n])
             for n, a, b in (('South', [0, -.1], [6, -.1]), ('East', [6.1, -.2], [6.1, 5.2]), ('North', [6, 5.1], [0, 5.1]), ('West', [-.1, 5.2], [-.1, -.2]))]
    return House(dict(format=2, name='Room', site=dict(latitude=50, longitude=0), rooms=[dict(id='Living', outline=[[0, 0], [6, 0], [6, 5], [0, 5]], height=2.6)], walls=walls, boxes=boxes))


class Picture:
    """An invented picture from above: known heights, and shadows by the sun of the weather code."""

    def __init__(self, house, metre=.08, north=0, hour=10.):
        self.house, self.metre = house, metre
        self.sun = sun_path(house.site['latitude'], 0, 0, np.full(8760, hour))[DAY * 24]
        a = math.radians(north)
        self.turn = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
        self.r = rotation(house.site['bearing'])

    def pixel(self, p):
        east = self.r[:2, :2] @ (np.array(p[:2], float) - [5, 4])
        return [float(v) for v in np.array([600, 500]) + (self.turn @ east) / self.metre * [1, -1]]

    def shadow(self, top, height):
        """From a point of the roof to where its shadow falls."""
        s = self.r.T @ self.sun
        return [self.pixel(top), self.pixel(np.array(top) - s[:2] / s[2] * height)]


class Around(unittest.TestCase):
    def setUp(self):
        self.house = House(plain(site=dict(latitude=47, longitude=15, bearing=-25)))
        self.box = [[22, -2], [31, -1], [29.5, 12.5], [20.5, 11.5]]
        self.photo = Picture(self.house, north=15)

    def data(self, **more):
        a, b = self.photo.pixel([0, 0]), self.photo.pixel([20, 0])
        return START | {'north': 15, 'scale': {'from': a, 'to': b, 'metres': 20}, 'house': dict(at=self.photo.pixel([5, 4]), point=[5, 4])} | more

    def one(self, data, **building):
        near, *rest = trace(self.house, START | data | dict(buildings=[dict(id='N', corners=[self.photo.pixel(p) for p in self.box], **building)]))
        return near[0], rest

    def test_the_sun_height_agrees_with_the_weather_code(self):
        for lat in (-35, 12, 47, 60):
            for hour in (8.5, 10, 14):
                s = sun_path(lat, 0, 0, np.full(8760, hour))[DAY * 24]
                low, mid, high = sun_height(lat, datetime.date(2025, 6, 12), math.degrees(math.atan2(s[0], s[1])))
                up = math.degrees(math.asin(s[2]))
                self.assertTrue(low <= up <= high)
                if lat in (47, 60):
                    self.assertAlmostEqual(mid, up, delta=1.2)

    def test_a_traced_building_lands_where_it_stands(self):
        n, _ = self.one(self.data(), storeys=2)
        self.assertLess(np.abs(np.array(n['outline']) - self.box).max(), .02)

    def test_height_from_its_shadow_and_the_date(self):
        for true in (3., 8., 15.):
            n, _ = self.one(self.data(date='2025-06-12'), shadow=self.photo.shadow(self.box[3], true))
            self.assertAlmostEqual(n['height'], true, delta=.06 * true)
            self.assertTrue(n['low'] <= true <= n['high'])

    def test_height_beside_something_known(self):
        known = dict(zip(('from', 'to'), self.photo.shadow([10, -9], 2.5)), height=2.5, what='a shed')
        n, _ = self.one(self.data(known=known), shadow=self.photo.shadow(self.box[3], 7))
        self.assertAlmostEqual(n['height'], 7, delta=.15)

    def test_a_shadow_that_cannot_be_is_refused(self):
        wrong = self.photo.shadow(self.box[3], 8)[::-1]
        with self.assertRaisesRegex(HouseError, 'never shines'):
            self.one(self.data(date='2025-06-12'), shadow=wrong)

    def test_measured_clues_count_before_storeys_and_disagreement_is_said(self):
        n, (_, _, notes, _) = self.one(self.data(date='2025-06-12'), storeys=5, shadow=self.photo.shadow(self.box[3], 6))
        self.assertAlmostEqual(n['height'], 6, delta=.5)
        self.assertIn('disagree', ' '.join(notes))
        n, _ = self.one(self.data(), storeys=1, photo=dict(top=300, px=75, metres=2.1, what='the front door'))
        self.assertAlmostEqual(n['height'], 8.4)

    def test_mistakes_have_names(self):
        for more, said in ((dict(), 'how tall'), (dict(storeys=2, roof='round'), 'roof is'), (dict(storeys=True), 'storeys needs'), (dict(floors=2), 'unknown')):
            with self.assertRaisesRegex(HouseError, said):
                self.one(self.data(), **more)
        with self.assertRaisesRegex(HouseError, 'scale'):
            self.one(self.data(scale=None), storeys=1)
        self.box = [[2, 1], [9, 1], [9, 6], [2, 6]]
        with self.assertRaisesRegex(HouseError, 'where the house is'):
            self.one(self.data(), storeys=1)

    def test_in_metres_without_a_picture(self):
        near, trees, *_ = trace(self.house, START | dict(buildings=[dict(outline=self.box, storeys=2, roof='gable')], trees=[dict(point=[-6, 2], across=5)]))
        self.assertEqual((len(near), len(trees)), (1, 1))
        self.assertLess(near[0]['eaves'], near[0]['height'])

    def test_a_second_run_replaces_the_first_and_keeps_the_rest(self):
        data = START | dict(buildings=[dict(id='N', outline=self.box, storeys=2)], trees=[dict(point=[-6, 2], across=5)])
        own = House(self.house.data | dict(neighbours=[dict(id='Mine', outline=[[-20, 0], [-12, 0], [-12, 8], [-20, 8]], height=5)]))
        for _ in range(3):
            near, trees, *_ = trace(own, data)
            out, written = merged(own, data, near, trees)
            data, own = data | dict(written=json.loads(json.dumps(written))), House(out)
        self.assertEqual([n['id'] for n in own.neighbours], ['Mine', 'N'])
        self.assertEqual(len(own.trees), len(self.house.trees) + 1)

    def test_the_command_leaves_the_house_alone_when_only_checking(self):
        with tempfile.TemporaryDirectory() as temp:
            h = Path(temp) / 'h.json'
            h.write_text(json.dumps(self.house.data), encoding='utf-8')

            def say(*args):
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(out):
                    code = main(['around', str(h), *args])
                return code, out.getvalue()
            self.assertEqual(say()[0], 1)
            self.assertEqual(say('--template')[0], 0)
            f = Path(temp) / 'h around.json'
            f.write_text(json.dumps(json.loads(f.read_text(encoding='utf-8')) | dict(buildings=[dict(id='N', outline=self.box, storeys=3)])), encoding='utf-8')
            before = h.read_bytes()
            code, said = say('--check')
            self.assertEqual((code, h.read_bytes()), (0, before), said)
            self.assertIn('N: 9.3 m tall', said)
            self.assertEqual(say()[0], 0)
            self.assertEqual(json.loads(h.read_text(encoding='utf-8'))['neighbours'][0]['id'], 'N')


class Neighbours(unittest.TestCase):
    TURNED = dict(id='N', outline=[[20, 0], [28, 2], [26, 10], [18, 8]], height=8, eaves=5)

    def test_faces_look_outwards_and_close(self):
        for n in (self.TURNED, dict(self.TURNED, eaves=None), dict(self.TURNED, outline=self.TURNED['outline'][::-1])):
            n = House(plain(neighbours=[n])).neighbours[0]
            mid = np.array([23, 5, n['base'] + 2])
            for part, p in outside(n):
                p = np.array(p)
                normal = np.cross(p[1] - p[0], p[2] - p[0])
                self.assertGreater(normal @ (p.mean(0) - mid), 0, part)

    def test_the_short_and_the_long_way_to_write_a_block_agree(self):
        a = House(plain(boxes=[dict(id='N', min=[18, 0, -.2], max=[26, 9, 6], material='building')]))
        b = House(plain(boxes=[], neighbours=[dict(id='N', outline=[[18, 0], [26, 0], [26, 9], [18, 9]], height=6 + .2, base=-.2)]))
        self.assertEqual(a.boxes, [])
        points = [[14, 4, 1], [14, 8, 1], [6, -4, 1]]
        for x, y in zip(sun_hours(a, points).values(), sun_hours(b, points).values()):
            np.testing.assert_allclose(x, y)

    def test_shade_against_hand_calculation(self):
        h = House(plain(trees=[], neighbours=[dict(id='N', outline=[[20, -50], [30, -50], [30, 50], [20, 50]], height=10, base=0)]))
        up = lambda deg: [[math.cos(math.radians(deg)), 0, math.sin(math.radians(deg))]]
        edge = math.degrees(math.atan(10 / 6))
        self.assertEqual(reach(h, [[14, 4, 0]], up(edge - 1))[0, 0], 0)
        self.assertEqual(reach(h, [[14, 4, 0]], up(edge + 1))[0, 0], 1)

    def test_taller_takes_more(self):
        h = House(plain(neighbours=[dict(self.TURNED, low=6, high=11)]))
        for days in shadow_cost(h).values():
            for c in days.values():
                self.assertGreaterEqual(c['none'] + 1e-9, c['low'])
                self.assertGreaterEqual(c['low'] + 1e-9, c['likely'])
                self.assertGreaterEqual(c['likely'] + 1e-9, c['high'])

    def test_they_are_drawn(self):
        h = House(plain(neighbours=[self.TURNED]))
        self.assertTrue(any(s.kind == 'neighbour' for s in shapes(h)))

    def test_a_shared_copy_forgets_their_names(self):
        out, said = clean(plain(neighbours=[dict(self.TURNED, id='Old mill', how='its shadow on 12 June')]))
        self.assertNotIn('Old mill', json.dumps(out))
        self.assertNotIn('12 June', json.dumps(out))
        self.assertIn('neighbours renamed', said)

    def test_mistakes_have_names(self):
        for wrong in (dict(height=0), dict(eaves=9), dict(low=9), dict(outline=[[0, 0], [1, 0]]), dict(outline=[[20, 0], [28, 10], [28, 0], [20, 10]])):
            with self.assertRaisesRegex(HouseError, 'neighbour N'):
                House(plain(neighbours=[self.TURNED | wrong]))


class Opening(unittest.TestCase):
    RUN = dict(id='Kitchen', kind='kitchen', min=[.7, 4.4, 0], max=[4.3, 5, .9], faces='south')
    COLD = dict(id='Fridge', kind='fridge', min=[.08, 4.35, 0], max=[.68, 5, 1.9], faces='south')

    def marks(self, house):
        return [c['text'] for r in study(house)['rooms'] for c in r['checks'] if c['mark'] in ('tight', 'poor')]

    def test_a_fridge_opens_away_from_the_worktop_whichever_way_it_faces(self):
        h = room([self.RUN, self.COLD])
        self.assertEqual(hinge(h, h.boxes[1]), 'left')
        far = dict(self.COLD, min=[4.32, 4.35, 0], max=[4.92, 5, 1.9])
        h = room([self.RUN, far])
        self.assertEqual(hinge(h, h.boxes[1]), 'right')
        # The same corner turned to the west wall. Someone who faces it has the worktop to the left.
        h = room([dict(self.RUN, min=[0, .7, 0], max=[.6, 4.3, .9], faces='east'), dict(self.COLD, min=[0, 4.32, 0], max=[.65, 4.92, 1.9], faces='east')])
        self.assertEqual(hinge(h, h.boxes[1]), 'right')
        # Its handles are on the side of the worktop.
        low = min((p for p in blocks(h, h.boxes[1])), key=lambda p: p[1][1] - p[0][1])
        self.assertLess(low[1][1], 4.6)

    def test_a_door_hung_the_wrong_way_is_named(self):
        self.assertTrue(any('between you and the worktop' in t for t in self.marks(room([self.RUN, dict(self.COLD, hinge='right')]))))
        self.assertFalse(any('hinged' in t for t in self.marks(room([self.RUN, self.COLD]))))

    def test_something_in_front_of_the_fridge_is_named(self):
        block = dict(id='Stove', kind='stove', min=[.05, 3.2, 0], max=[.5, 3.75, 1], faces='east')
        self.assertTrue(any('Space to open Fridge' in t for t in self.marks(room([self.RUN, self.COLD, block]))))

    def test_a_pipe_in_front_of_a_window_is_seen(self):
        # The stove is lower than the sill. Its pipe is not.
        stove = dict(id='Stove', kind='stove', min=[.05, 2, 0], max=[.5, 2.55, .8], faces='east')
        glass = ('West', dict(id='View', at=2.9, width=1.4, sill=1.0, head=2.3))
        self.assertTrue(any('Stove stands in front of View' in t for t in self.marks(room([stove], [glass]))))
        self.assertFalse(any('View' in t for t in self.marks(room([dict(stove, min=[5.5, 2, 0], max=[5.95, 2.55, .8], faces='west')], [glass]))))

    def test_the_sink_gets_the_window_and_the_hob_the_wall(self):
        for at, side in ((4.6, 'left'), (2.2, 'right')):
            h = room([self.RUN], [('North', dict(id='W', at=at, width=1.2, sill=1.1, head=2.2))])
            sink, hob = spots(h, h.boxes[0])
            self.assertEqual('left' if sink < hob else 'right', side)
        h = room([dict(self.RUN, sink='left')], [('North', dict(id='W', at=2.8, width=1.2, sill=1.1, head=2.2))])
        self.assertTrue(any('hob stands under W' in t for t in self.marks(h)))

    def test_the_editor_sets_the_side(self):
        data = room([self.RUN, self.COLD]).data
        turned = change(data, 'box', 'Fridge', 'hinge', 'right')
        self.assertEqual(hinge(*(lambda h: (h, h.boxes[1]))(House(turned))), 'right')
        self.assertEqual(change(turned, 'box', 'Fridge', 'hinge', ''), data)
        with self.assertRaises(HouseError):
            House(change(data, 'box', 'Kitchen', 'hinge', 'left'))

    def test_only_what_has_a_door_has_a_hinge(self):
        for wrong in (dict(self.RUN, hinge='left'), dict(self.COLD, sink='left'), dict(self.COLD, hinge='up')):
            with self.assertRaises(HouseError):
                room([wrong])


class Review(unittest.TestCase):
    def test_every_piece_and_window_is_in_it(self):
        h = House(plain())
        text = things(h)
        for name in [b['id'] for b in h.boxes if b['kind'] not in ('rug', 'wall units')] + [o.id for o in h.openings if o.rooms]:
            self.assertIn(f'**{name}**', text)
        self.assertNotRegex(text, r'latitude|longitude')

    def test_prompts_name_each_picture_and_nothing_about_the_place(self):
        h = House(plain(site=dict(latitude=47.3, longitude=15.4), notes='Secret Lane 4'))
        text = prompts(h, ['Garden side', 'Living', 'Made by hand'], 1, 9.5)
        for word in ('Garden side.jpg', 'Living.jpg', 'Made by hand.jpg', 'winter day', '9:30'):
            self.assertIn(word, text)
        for word in ('47.3', '15.4', 'Secret'):
            self.assertNotIn(word, text)
        # The outer layer is what shows, and every room is told as a room, also one with two pictures.
        self.assertIn('walls of wood', text)
        inside = [re.sub(r'[^\w\- ]', '', v['name']) for v in views(h) if v['roof'] and v['name'] not in ('Garden side', 'Other side')]
        self.assertTrue(any(' ' in n for n in inside))
        for part in prompts(h, inside).split('## ')[1:]:
            self.assertIn('In the room', part)


if __name__ == '__main__':
    unittest.main()

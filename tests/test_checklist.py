"""The checklist of the plot, the slope of the ground and the U-values of energy rules."""
import copy
import json
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from houseplan import checklist, ground, local  # noqa: E402
from houseplan.around import START, terrain  # noqa: E402
from houseplan.book import plot_sheets  # noqa: E402
from houseplan.house import House, HouseError, load  # noqa: E402
from houseplan.scene import rotation  # noqa: E402
from test_study import quiet  # noqa: E402
from test_tools import starter  # noqa: E402

EXAMPLE = ROOT / 'examples' / 'corner-house.json'


def heights(house, percent, towards, spread=20):
    """Points on a perfect slope that falls towards a compass direction."""
    a = math.radians(towards)
    down = np.array([math.sin(a), math.cos(a)]) @ rotation(house.site['bearing'])[:2, :2]
    c = local.middle(house)
    return dict(points=[[float(c[0] + x), float(c[1] + y), 300 - percent / 100 * float(np.array([x, y]) @ down)] for x in (-spread, 0, spread) for y in (-spread, 0, spread)])


class Ground(unittest.TestCase):
    def test_a_known_slope_is_found_whichever_way_the_house_is_turned(self):
        for bearing in (0, -20, 135):
            data = copy.deepcopy(starter('bar')[1].data)
            data['site']['bearing'] = bearing
            house = House(data)
            for towards in (0, 90, 200, 315):
                s = ground.slope(house, heights(house, 8, towards))
                self.assertAlmostEqual(s['percent'], 8, places=6)
                self.assertAlmostEqual((s['towards'] - towards + 180) % 360 - 180, 0, places=4)
                self.assertLess(s['rough'], 1e-6)
                self.assertFalse(s['beside'])

    def test_the_fall_under_the_house_is_its_length_times_the_slope(self):
        house = starter('bar')[1]
        p = np.vstack([r['outline'] for r in house.rooms])
        down = np.array([1., 0.])
        t = dict(points=[[0, 0, 1.], [10, 0, 0.], [0, 10, 1.]])
        self.assertAlmostEqual(ground.slope(house, t)['house'], np.ptp(p @ down) / 10, places=6)
        self.assertAlmostEqual(ground.slope(house, t, [[0, 0], [30, 0], [30, 5], [0, 5]])['plot'], 3)

    def test_a_shed_across_the_yard_is_not_part_of_the_house(self):
        alone = starter('bar')[1]
        slope = dict(points=[[0, 0, 5.], [10, 0, 5.], [0, 10, 4.]])     # falls 1 in 10 towards +y
        right, top = np.vstack([r['outline'] for r in alone.rooms]).max(0)
        room = lambda name, x, y, w, d, **k: dict(id=name, outline=[[x, y], [x + w, y], [x + w, y + d], [x, y + d]], height=2.4, **k)
        def built(*more):
            data = copy.deepcopy(alone.data)
            data['rooms'] += more
            return House(data)
        far = built(room('Shed', 0, top + 12, 4, 3, heated=False), room('Store', 4.2, top + 12, 2, 3, heated=False))
        s = ground.slope(far, slope)
        self.assertAlmostEqual(s['house'], ground.slope(alone, slope)['house'], places=6)
        self.assertEqual([(o['rooms'], round(o['fall'], 3)) for o in s['apart']], [(['Shed', 'Store'], .3)])
        self.assertLess(s['apart'][0]['higher'], -1.2)
        said = ' '.join(ground.told(far, slope))
        self.assertIn('Shed and Store stand apart', said)
        self.assertIn('lower', said)
        # A garage that shares a wall with the house stands on the same ground as the house.
        near = ground.slope(built(room('Garage', 0, top + .3, 4, 3, heated=False)), slope)
        self.assertAlmostEqual(near['house'], ground.slope(alone, slope)['house'] + .33, places=6)
        self.assertEqual(near['apart'], [])
        self.assertEqual(ground.slope(alone, slope)['apart'], [])

    def test_words_give_the_same_slope(self):
        house = starter('bar')[1]
        for text, percent, towards in (('2 over 30 towards south-west', 100 / 15, 225), ('1.5 m over 20 m to the North', 7.5, 0), ('0 over 20 towards east', 0, None), ('1 in 10 towards 100', 10, 100), ('1 over 10 towards SE', 10, 135)):
            s = ground.slope(house, ground.from_words(house, text, local.middle(house)))
            self.assertAlmostEqual(s['percent'], percent, delta=.02, msg=text)
            if towards is not None:
                self.assertAlmostEqual((s['towards'] - towards + 180) % 360 - 180, 0, delta=.2, msg=text)
        for wrong in ('steep', '2 over 0 towards south', '30 over 2 towards south', '2 over 30 towards the church'):
            with self.assertRaises(HouseError, msg=wrong):
                ground.from_words(house, wrong, (0, 0))

    def test_sun_and_slope_turn_round_in_the_south(self):
        data = copy.deepcopy(starter('bar')[1].data)
        north = House(data)
        data['site']['latitude'] = -40
        south = House(data)
        self.assertIn('towards the midday sun', ground.slope(north, heights(north, 10, 180))['sun'])
        self.assertIn('away from the midday sun', ground.slope(south, heights(south, 10, 180))['sun'])
        self.assertEqual(ground.slope(north, heights(north, 2, 180))['sun'], '')

    def test_it_says_when_heights_are_poor(self):
        house = starter('bar')[1]
        far = dict(points=[[100, 0, 1.], [110, 0, 0.], [100, 10, 1.]])
        self.assertIn('beside the house', ' '.join(ground.told(house, far)))
        bumpy = heights(house, 5, 90)
        bumpy['points'][4][2] += 2
        self.assertIn('uneven', ' '.join(ground.told(house, bumpy)))
        for wrong in ([[0, 0, 1], [1, 1, 2]], [[0, 0, 1], [5, 5, 2], [10, 10, 3]], [[0, 0, 'x'], [1, 0, 1], [0, 1, 1]], 'no'):
            with self.assertRaises(HouseError):
                ground.check_terrain(dict(points=wrong))

    def test_contours_read_off_a_map(self):
        """A map at 0.1 m a pixel with contours running east to west, one metre apart every 100 pixels, higher at the top."""
        house = starter('bar')[1]
        data = copy.deepcopy(START) | dict(scale={'from': [0, 0], 'to': [100, 0], 'metres': 10}, house=dict(at=[500, 500]), heights=[{'m': 312 - i, 'line': [[200, 300 + 100 * i], [800, 300 + 100 * i]]} for i in range(5)] + [{'m': 311.5, 'at': [500, 350]}])
        s = ground.slope(house, terrain(house, data))
        self.assertAlmostEqual(s['percent'], 10, places=2)
        self.assertEqual(s['way'], 'south')
        self.assertIsNone(terrain(house, copy.deepcopy(START)))
        for wrong in ({'m': 1}, {'m': 1, 'at': [1, 1], 'line': [[1, 1]]}, {'at': [1, 1]}, {'m': 1, 'line': 4}):
            with self.assertRaises(HouseError):
                terrain(house, data | dict(heights=[wrong]))
        with self.assertRaises(HouseError):
            terrain(house, data | dict(house=None))


class Energy(unittest.TestCase):
    def test_u_values_are_compared_with_the_rules(self):
        house = starter('bar')[1]
        real = {part: max(f['U'] for f in house.envelope['surfaces'] if f['part'] == part and f['b'] < 0) for part in ('wall', 'roof', 'floor', 'window')}
        here = local.blank()
        here['rules'] = {f'u_{k}': dict(value=v + .01) for k, v in real.items()}
        self.assertEqual({r['mark'] for r in local.compare(house, here)}, {'good'})
        here['rules'] = {f'u_{k}': dict(value=v - .02) for k, v in real.items()}
        for r in local.compare(house, here):
            self.assertEqual(r['mark'], 'poor', r['key'])
            self.assertIn('W/m²K', r['need'])
        us = copy.copy(house)
        us.us = True
        self.assertIn('BTU', local.compare(us, here)[0]['need'])


class Checklist(unittest.TestCase):
    def test_it_works_before_there_is_a_house(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'hill-farm.json'
            code, said = quiet('checklist', path)
            self.assertEqual(code, 0, said)
            self.assertIn('Hill farm: 0 of 22', said)
            code, said = quiet('checklist', path, '--template')
            self.assertEqual(code, 0, said)
            self.assertEqual(checklist.read_checklist(path).keys(), checklist.ITEMS.keys())
            self.assertEqual(quiet('checklist', path, '--template')[0], 1)
            self.assertFalse(path.exists())

    def test_other_files_answer_for_themselves(self):
        house = starter('bar')[1]
        here = local.blank() | dict(country='Austria', region='Tyrol', plot=dict(outline=[[-10, -10], [30, -10], [30, 30], [-10, 30]]), terrain=heights(house, 6, 180))
        local.apply_set(here, 'at')
        found = checklist.known(house, here)
        self.assertEqual(found['place'], 'Tyrol, Austria')
        self.assertEqual(found['size'], '1,600 m²')
        self.assertIn('falls 6% towards the south', found['ground'])
        self.assertIn('Austria', found['rules'])
        self.assertNotIn('energy', found)
        self.assertTrue(house.trees)
        self.assertNotIn('around', found)
        self.assertIn('4 buildings', checklist.known(load(EXAMPLE), local.blank())['around'])
        # Rules of thumb are a start and not an answer.
        self.assertNotIn('rules', checklist.known(house, local.apply_set(local.blank(), 'europe')))
        here['rules']['u_wall'] = dict(value=.2)
        self.assertIn('wall', checklist.known(house, here)['energy'])

    def test_a_weather_file_counts_without_any_neighbours(self):
        house = copy.copy(starter('bar')[1])
        self.assertFalse(house.neighbours)
        self.assertNotIn('weather', checklist.known(house))
        house.site = house.site | dict(weather='some.epw')
        self.assertIn('weather file', checklist.known(house)['weather'])
        self.assertNotIn('around', checklist.known(house))

    def test_a_point_says_who_can_answer_it(self):
        own = dict(title='The mill race', ask='Who keeps it clear?')
        a = checklist.check_list(dict(format=1, answers=dict(race=own | dict(who='office'), barn=own | dict(title='The barn', ask='Does it stay?'), ground=dict(who='expert'), size=dict())))
        listed = {r['key']: r for r in checklist.rows(a, {})}
        self.assertEqual({k: listed[k]['who'] for k in ('race', 'barn', 'ground', 'size')}, dict(race='office', barn='you', ground='expert', size='you'))
        said = checklist.show('Mill', [listed['race'], listed['barn']])
        self.assertLess(said.index('Ask the person'), said.index('The barn'))
        self.assertLess(said.index('Ask the municipality'), said.index('The mill race'))
        self.assertIn('<div class="who">Municipality</div>', checklist.sheet('Mill', [listed['race']]))
        with self.assertRaises(HouseError):
            checklist.check_list(dict(format=1, answers=dict(race=own | dict(who='the miller'))))

    def test_states_and_points_of_your_own(self):
        a = checklist.check_list(dict(format=1, answers=dict(allowed=dict(answer='One house', kind='law', source=dict(name='Plan')), rain=dict(answer='A tank', kind='assumed'), soil=dict(),
                                                             mill=dict(title='The mill race', ask='Who keeps it?', when='first'))))
        listed = {r['key']: r for r in checklist.rows(a, dict(size='900 m²'))}
        self.assertEqual({k: listed[k]['state'] for k in ('allowed', 'rain', 'soil', 'size', 'mill')}, dict(allowed='known', rain='assumed', soil='open', size='known', mill='open'))
        said = checklist.show('Mill', list(listed.values()))
        self.assertIn('Who keeps it?', said)
        self.assertIn('assumed Rainwater', said)
        for wrong in (dict(allowed=dict(answer='x', kind='law')), dict(size=dict(answer=3)), dict(mill=dict(answer='x')), dict(size=dict(kind='rumour')), dict(size=dict(checked='soon')), dict(size=dict(source=dict(url='file:///etc')))):
            with self.assertRaises(HouseError, msg=wrong):
                checklist.check_list(dict(format=1, answers=wrong))

    def test_skipping_the_place_is_respected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'h.json'
            local.write_local(path, local.blank() | dict(skipped=True))
            self.assertNotIn('[ ]', quiet('checklist', path)[1])
            self.assertIn('[ ]', quiet('checklist', path, '--all')[1])

    def test_nothing_written_in_it_can_break_a_page(self):
        a = checklist.check_list(dict(format=1, answers=dict(keep=dict(answer='<script>alert(1)</script>', means='<b>', kind='seen', source=dict(name='<img src=x>')))))
        listed = checklist.rows(a, {})
        for text in (checklist.sheet('<h1>', listed), ''.join(plot_sheets(listed))):
            for bad in ('<script>', '<img', '<h1></h1>'):
                self.assertNotIn(bad, text)

    def test_the_study_shows_every_point_once(self):
        listed = checklist.rows(checklist.read_checklist(EXAMPLE), {})
        pages = plot_sheets([r | dict(answer=(r['answer'] or 'known ') * 4, state='known') for r in listed])
        self.assertGreater(len(pages), 1)
        self.assertEqual(sum(p.count('<tr><td>') for p in pages), len(listed))

    def test_the_page_of_words_and_the_file_format_are_whole(self):
        text = (ROOT / 'HOUSE-FILE.md').read_text(encoding='utf-8')
        for key in (*checklist.ITEMS, *(k for k in checklist.ANSWER), *(f'u_{p}' for p in ('wall', 'roof', 'floor', 'window', 'door'))):
            self.assertIn(f'`{key}`', text)
        rows = [r for r in (ROOT / 'skills' / 'plot-checklist' / 'references' / 'where-to-look.md').read_text(encoding='utf-8').splitlines() if r.startswith('| ') and not r.startswith('| Country')]
        self.assertGreaterEqual(len(rows), 8)
        for r in rows:
            self.assertEqual(r.count('|'), 5, r)
            self.assertRegex(r, r'\]\(https://', r)
        self.assertFalse(re.search(r'\d+ m²', ''.join(rows)), 'This page holds words to search with, not figures that go out of date')


if __name__ == '__main__':
    unittest.main()

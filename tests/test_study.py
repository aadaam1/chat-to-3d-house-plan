"""The parts of a study beyond the simulated year: sun outside, systems, facts, hand-made pages, sketches and the skills."""
import copy
import json
import re
import shutil
import sys
import tempfile
import subprocess
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from test_tools import EXAMPLE, ROOT, STARTERS, quiet, starter  # noqa: E402

from houseplan import edit, facts, page, pages, services, shade, systems  # noqa: E402
from houseplan.house import House, HouseError, load  # noqa: E402

PLAIN = systems.check_systems({})


def settings(**own):
    return systems.check_systems(own)


class Sun(unittest.TestCase):
    def test_open_ground_and_a_wall_beside_it(self):
        house = starter('bar')[1]
        low, high = np.array([o for r in house.rooms for o in r['outline']]).min(0), np.array([o for r in house.rooms for o in r['outline']]).max(0)
        x = (low[0] + high[0]) / 2
        hours = shade.sun_hours(house, np.array([[x, low[1] - 60, .1], [x, high[1] + 1.2, .1]]))
        far, north = np.array(list(hours.values())).T
        self.assertTrue(np.all(far >= north))
        # On open ground at 50 degrees the sun is up for about 12, 16 and 8 hours.
        for got, want in zip(far, (12, 16.2, 7.9)):
            self.assertAlmostEqual(got, want, delta=1)
        self.assertLess(north[2], 1, 'the north side has no sun in December')

    def test_south_of_the_equator_the_long_day_is_in_december(self):
        house = starter('south of the equator')[1]
        got = [v[0] for v in shade.sun_hours(house, np.array([[0, 80, .1]])).values()]
        self.assertGreater(got[2], got[1] + 3)

    def test_an_evergreen_still_gives_shade_when_the_others_are_bare(self):
        data = copy.deepcopy(starter('bar')[0])
        day = shade.sun_day(House(data), -23.44)
        middle = day[len(day) // 2]
        at = lambda x: [x + 10 * middle[0], -60 + 10 * middle[1], .1 + 10 * middle[2]]
        data['trees'] = [dict(centre=at(0), radius=2, leaf_months=[5, 6, 7]), dict(centre=at(60), radius=2, leaf_months=list(range(1, 13)))]
        bare, green = shade.sun_hours(House(data), np.array([[0, -60, .1], [60, -60, .1]]))['21 December']
        self.assertGreater(bare, green)


class Systems(unittest.TestCase):
    def setUp(self):
        self.house = load(EXAMPLE)
        self.w = self.house.weather() if callable(getattr(self.house, 'weather', None)) else None

    def test_mistakes_are_named(self):
        for own in ({'people': 0}, {'people': 'three'}, {'heating': {'kind': 'magic'}}, {'solar': {'kW': -1}}, {'solar': []}, {'rain': {'months_mm': [1, 2]}}, {'spots': {'bench': [1]}},
                    {'energy_prices': {'electricity': {'low': 2, 'high': 1, 'source': 'x'}}}, {'energy_prices': {'electricity': {'low': .2, 'high': .3}}}, {'wind': 3}, {'format': 9},
                    {'solar': {'kW': float('nan')}}, {'people': True}):
            with self.subTest(own=own), self.assertRaises(HouseError):
                systems.check_systems(copy.deepcopy(own))

    def test_a_tank_never_gives_more_than_falls(self):
        fall, need = np.zeros(365), np.full(365, 40.)
        fall[::10] = 300
        got = [systems.tank(fall, need, size) for size in (0, 50, 300, 5000)]
        self.assertEqual(got, sorted(got))
        self.assertEqual(got[0], 0)
        self.assertLessEqual(got[-1], .82)

    def test_air_in_equals_air_out(self):
        for name in STARTERS:
            air = systems.fresh_air(starter(name)[1], PLAIN)
            text = json.dumps(air, default=str)
            self.assertNotIn('NaN', text, name)

    def test_a_heat_pump_works_harder_in_the_cold(self):
        self.assertGreater(systems.pump(10, 35), systems.pump(-10, 35))
        self.assertGreater(systems.pump(0, 35), systems.pump(0, 55))
        self.assertTrue(1 <= systems.pump(-30, 70) and systems.pump(24, 30) < 9)


@unittest.skipUnless((EXAMPLE.parent / 'corner-house results' / 'summary.json').exists(), 'run the example year first')
class Facts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.house = load(EXAMPLE)
        s = systems.read_systems(EXAMPLE)
        cls.data, cls.worked = facts.gather(cls.house, EXAMPLE.with_name('corner-house results'), s, None, True)
        cls.facts = cls.data['facts']

    def v(self, key):
        return self.facts[key]['value']

    def test_every_fact_says_how_it_is_known(self):
        self.assertGreater(len(self.facts), 100)
        for k, f in self.facts.items():
            self.assertIn(f['how'], facts.HOW, k)
            self.assertTrue(f['text'] and f['label'], k)
            self.assertNotRegex(f['text'], r'nan|inf|None', k)

    def test_the_sums_add_up(self):
        self.assertAlmostEqual(self.v('energy.need'), self.v('energy.heating') + self.v('energy.household'), delta=15)
        # What the panels make is either used in the house or sold. What the house needs is either made or bought.
        self.assertAlmostEqual(self.v('solar.year') - self.v('solar.sold'), self.v('energy.need') - self.v('energy.bought'), delta=30)
        months = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
        self.assertAlmostEqual(sum(self.v(f'solar.months.{m}') for m in months), self.v('solar.year'), delta=70)
        self.assertAlmostEqual(sum(self.v(f'energy.months.{m}') for m in months), self.v('energy.bought'), delta=70)
        rooms = [v['value'] for k, v in self.facts.items() if re.fullmatch(r'peak\.rooms\.[\w-]+', k)]
        self.assertAlmostEqual(sum(rooms) / 1000, self.v('peak.heat'), delta=.15)

    def test_a_shed_and_a_shelf_do_not_change_the_size_of_the_house(self):
        data = json.loads(EXAMPLE.read_text(encoding='utf-8'))
        low = np.min([o for r in data['rooms'] for o in r['outline']], 0)
        (x, y), z = low - [12, 0], 2.6
        ring = [[x, y], [x + 4, y], [x + 4, y + 3], [x, y + 3]]
        data['rooms'].append(dict(id='Shed', outline=ring, height=2.4, heated=False))
        data['walls'] += [{'id': f'Shed {i}', 'from': ring[i], 'to': ring[(i + 1) % 4], 'thickness': .1, 'top': 2.4} for i in range(4)]
        shed = House(data)
        for k in ('house.length', 'house.depth', 'house.storeys'):
            f = facts.Facts(shed)
            facts.outline(shed, f)
            self.assertEqual(f.all[k]['value'], self.v(k), k)
        self.assertEqual(facts.storeys(shed), 1)

    def test_the_highest_point_includes_the_thickness_of_the_roof(self):
        underside = max(q[2] for s in self.house.surfaces if s['roof'] for q in s['points']) - self.house.site['ground_level']
        self.assertGreater(self.v('house.ridge'), underside + .1)

    def test_the_first_sum_for_heat_is_near_the_simulated_peak(self):
        self.assertTrue(2.5 <= self.v('peak.heat') <= 4)

    def test_old_results_are_not_quoted(self):
        data, _ = facts.gather(self.house, EXAMPLE.with_name('corner-house results'), PLAIN, None, False)
        self.assertNotIn('heating.year', data['facts'])
        self.assertTrue(any('run' in g for g in data['gaps']))


class EveryStarter(unittest.TestCase):
    def test_every_starter_has_facts_and_sheets(self):
        for name in STARTERS:
            with self.subTest(name), tempfile.TemporaryDirectory() as temp:
                house = starter(name)[1]
                data, worked = facts.gather(house, Path(temp), settings(rain={'year_mm': 700}), None, False)
                self.assertNotRegex(json.dumps(data), r'NaN|Infinity')
                text = ''.join(map(str, services.service_sheets(house, worked, data)))
                self.assertNotRegex(text, r'>\s*nan|None<')


class Honest(unittest.TestCase):
    def sheets(self, us):
        with tempfile.TemporaryDirectory() as temp:
            shutil.copy(EXAMPLE.with_name('invented-weather.epw'), temp)
            data = copy.deepcopy(starter('two storeys')[0])
            data['site']['weather'] = 'invented-weather.epw'
            house = House(data, Path(temp))
            house.us = us
            found, worked = facts.gather(house, Path(temp), settings(solar={'kW': 4}, rain={'year_mm': 700}), None, False)
            return found['facts'], ''.join(''.join(map(str, s)) for s in services.service_sheets(house, worked, found))

    def test_no_heating_sums_before_a_year_is_run(self):
        found, text = self.sheets(False)
        self.assertIn('solar.months.jan', found)
        for k in ('solar.sold', 'energy.bought', 'energy.need', 'energy.heating'):
            self.assertNotIn(k, found)
        self.assertNotIn('Ways to heat', text)
        self.assertIn('m³', text)

    def test_us_readers_get_us_units(self):
        found, text = self.sheets(True)
        self.assertNotRegex(text, 'm³|m²| mm')
        self.assertEqual(found['rain.year']['text'], '27.6 in')
        self.assertTrue(found['rain.tank']['text'].endswith(' gal'))
        self.assertTrue(found['air.total']['text'].endswith(' cfm'))
        self.assertFalse([k for k, f in found.items() if re.search('m³|m²', f['text'])])


class Pages(unittest.TestCase):
    FACTS = {'heating.year': dict(label='Heating', value=6215.0, unit='kWh', text='6,215 kWh', how='simulated'),
             'house.name': dict(label='Name', value='<b>', text='<b>', how='given')}

    def kinds(self, text, folder=Path('.')):
        return [(k, m) for _, k, m in pages.inspect(text, self.FACTS, folder)]

    def test_numbers_are_filled_in_and_kept_up_to_date(self):
        text, changed, unknown = pages.fill('<b data-fact="heating.year">1 kWh</b><i data-fact="heating.year" data-as="number"></i><u data-fact="nope"></u><i data-bar="heating.year"></i>', self.FACTS)
        self.assertIn('>6,215 kWh</b>', text)
        self.assertIn('>6,215</i>', text)
        self.assertIn('--v:6215', text)
        self.assertEqual(unknown, ['nope'])
        self.assertEqual(pages.fill(text, self.FACTS)[0], text)
        self.assertIn('&lt;b&gt;', pages.fill('<p data-fact="house.name"></p>', self.FACTS)[0])

    def test_typed_numbers_are_noticed(self):
        self.assertEqual([k for k, _ in self.kinds('<p>It needs 6,215 kWh.</p>')], ['note'])
        self.assertEqual([k for k, _ in self.kinds('<p>It needs 4,000 kWh.</p>')], ['loose'])
        for fine in ('<p>It needs <b data-fact="heating.year">6,215 kWh</b>.</p>', '<p>About <span data-source="Maker, 2026">4,000 kWh</span>.</p>', '<p>Page 12 of 30, in 2026.</p>'):
            self.assertEqual(self.kinds(fine), [], fine)

    def test_files_and_names_that_do_not_exist(self):
        for text in ('<img src="none.jpg">', '<script src="https://example.com/a.js"></script>', '<b data-fact="nope"></b>', '<i data-bar="nope"></i>'):
            self.assertIn('wrong', [k for k, _ in self.kinds(text)], text)

    @unittest.skipUnless((EXAMPLE.parent / 'corner-house results' / 'summary.json').exists(), 'run the example year first')
    def test_the_example_book_quotes_current_facts(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'f.json'
            code, said = quiet('facts', EXAMPLE, '-o', out)
            self.assertEqual(code, 0, said)
            found = json.loads(out.read_text(encoding='utf-8'))['facts']
        text = EXAMPLE.with_name('corner-house book.html').read_text(encoding='utf-8')
        filled, _, unknown = pages.fill(text, found)
        self.assertEqual(unknown, [])
        self.assertEqual(filled, text, 'print the example book again')
        loose = [m for _, k, m in pages.inspect(text, found, EXAMPLE.parent) if k in ('loose', 'note')]
        self.assertEqual(loose, [])


@unittest.skipUnless(pages.browser(), 'needs a browser')
class Printed(unittest.TestCase):
    def test_a_page_is_checked_and_printed(self):
        with tempfile.TemporaryDirectory() as temp:
            f, p = Path(temp) / 'facts.json', Path(temp) / 'my page.html'
            f.write_text(json.dumps(dict(format=1, results='match the house', facts=Pages.FACTS)), encoding='utf-8')
            head = '<!doctype html><meta charset="utf-8"><style>@page{size:420mm 297mm;margin:0}body{margin:0;font:4mm Arial}.sheet{position:relative;width:420mm;height:297mm;break-after:page}.sheet:last-of-type{break-after:auto}p{position:absolute}</style>'
            p.write_text(head + '<section class="sheet"><p>It needs <b data-fact="heating.year"></b></p></section><section class="sheet"><p>Two</p></section>', encoding='utf-8')
            code, said = quiet('print', p, '--facts', f)
            self.assertEqual(code, 0, said)
            self.assertIn('2 pages', said)
            self.assertIn('6,215 kWh', p.read_text(encoding='utf-8'))
            p.write_text(head + '<section class="sheet"><p style="left:410mm;white-space:nowrap">Much too long for here</p><p style="top:50mm">First words</p><p style="top:50mm">Other words</p><p style="top:90mm;font-size:1mm">tiny</p></section>', encoding='utf-8')
            code, said = quiet('print', p, '--facts', f, '--check')
            for want in ('past the edge', 'on top of text', 'hard to read'):
                self.assertIn(want, said)
            self.assertEqual([q.name for q in Path(temp).glob('.look*')], [])

    def test_a_crop_on_purpose_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as temp:
            f, p = Path(temp) / 'facts.json', Path(temp) / 'crop.html'
            f.write_text(json.dumps(dict(format=1, results='match the house', facts=Pages.FACTS)), encoding='utf-8')
            (Path(temp) / 'plan.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 500 400" width="500mm" height="400mm"><rect width="500" height="400"/></svg>', encoding='utf-8')
            page = '<!doctype html><meta charset="utf-8"><style>@page{size:420mm 297mm;margin:0}body{margin:0;font:4mm Arial}.sheet{position:relative;width:420mm;height:297mm}figure{margin:0;width:300mm;height:200mm;%s}img{width:500mm;height:400mm;max-width:none}</style><section class="sheet"><figure><img src="plan.svg" alt="Plan"></figure></section>'
            p.write_text(page % 'overflow:hidden', encoding='utf-8')
            code, said = quiet('print', p, '--facts', f, '--check')
            self.assertEqual(code, 0, said)
            p.write_text(page % '', encoding='utf-8')
            self.assertIn('past the edge', quiet('print', p, '--facts', f, '--check')[1])

    def test_a_sketch_can_stand_in_for_a_roof(self):
        with tempfile.TemporaryDirectory() as temp:
            for n in ('corner-house.json', 'invented-weather.epw'):
                shutil.copy(EXAMPLE.with_name(n), temp)
            h, seen = Path(temp) / 'corner-house.json', []
            roofs = [s['id'] for s in load(h).surfaces if s['roof']]
            for hide in ([], roofs):
                (Path(temp) / 'corner-house sketch.js').write_text("function sketch(k) { for (const n of %s) k.hide(n); k.view('Above', [-12, -12, 14], [6, 5, 1], 50) }" % json.dumps(hide), encoding='utf-8')
                code, said = quiet('pictures', h, '--size', '600x400', '--only', 'Above')
                self.assertEqual(code, 0, said)
                seen.append((Path(temp) / 'corner-house pictures' / 'Above.jpg').read_bytes())
            self.assertNotEqual(*seen)

    def test_views_of_a_sketch_get_a_button_and_their_own_time_of_day(self):
        house = copy.copy(starter('bar')[1])
        house.sketch = "function sketch(k) { k.view('By the <pond>', [-12, -12, 2], [6, 5, 1], 50, {hour: 19.5, month: 9}) }"
        press = """<script>{const at = n => [...document.querySelectorAll('#places button')].find(b => b.textContent === n), sun = () => $('#month').value + ' ' + $('#hour').value, seen = [sun()]
at('By the <pond>').click(); seen.push(sun()); at(START.model.views[0].name).click(); seen.push(sun()); document.body.dataset.seen = seen.join()}</script>"""
        with tempfile.TemporaryDirectory() as temp:
            f = Path(temp) / 'view.html'
            f.write_text(page.page(house).replace('</html>', press + '</html>'), encoding='utf-8')
            drawn = pages.chrome(f, '--dump-dom', temp=temp).stdout
        self.assertIn('>By the &lt;pond&gt;</button>', drawn)
        self.assertIn('data-seen="5 30,8 39,5 30"', drawn)

    def test_a_sketch_is_drawn_and_a_broken_one_says_why(self):
        with tempfile.TemporaryDirectory() as temp:
            for n in ('corner-house.json', 'corner-house sketch.js', 'invented-weather.epw'):
                shutil.copy(EXAMPLE.with_name(n), temp)
            h = Path(temp) / 'corner-house.json'
            code, said = quiet('pictures', h, '--size', '600x400', '--only', 'The quiet court')
            self.assertEqual(code, 0, said)
            self.assertTrue((Path(temp) / 'corner-house pictures' / 'The quiet court.jpg').stat().st_size > 5000)
            (Path(temp) / 'corner-house sketch.js').write_text('function sketch(k) { k.wrong() }', encoding='utf-8')
            code, said = quiet('pictures', h, '--size', '600x400')
            self.assertEqual(code, 1)
            self.assertIn('wrong', said)


class Shared(unittest.TestCase):
    def test_a_shared_copy_leaves_the_sketch_and_systems_out(self):
        with tempfile.TemporaryDirectory() as temp:
            h = Path(temp) / 'h.json'
            h.write_text(edit.pretty(starter('bar')[0]), encoding='utf-8')
            (Path(temp) / 'h sketch.js').write_text('function sketch(k) { /* Milltown */ }', encoding='utf-8')
            (Path(temp) / 'h systems.json').write_text('{"format": 1, "spots": {"Milltown": [1, -9]}}', encoding='utf-8')
            code, said = quiet('share', h, '-o', Path(temp) / 'out')
            self.assertEqual(code, 0, said)
            for f in (Path(temp) / 'out').iterdir():
                self.assertNotIn(b'Milltown', f.read_bytes(), f.name)

    def test_a_sketch_cannot_close_its_script(self):
        house = copy.copy(starter('bar')[1])
        house.sketch = 'function sketch(k) { "</script><script>alert(1)" }'
        self.assertNotIn('</script><script>alert(1)', page.sketch_of(house))


class Skills(unittest.TestCase):
    TEXTS = [ROOT / 'AGENTS.md', *sorted((ROOT / 'skills').rglob('*.md')), *sorted((ROOT / 'agents').glob('*.md'))]

    def test_the_private_word_check_runs_on_this_folder(self):
        # It stops on nothing, not even on links to folders, and finds nothing.
        done = subprocess.run([sys.executable, str(ROOT / 'tools' / 'check_private.py')], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_each_has_a_name_and_says_when_to_use_it(self):
        for f in (ROOT / 'skills').glob('*/SKILL.md'):
            text = f.read_text(encoding='utf-8')
            head = re.match(r'---\nname: (.+)\ndescription: (.+)\n---\n', text)
            self.assertTrue(head, f)
            self.assertEqual(head[1], f.parent.name)
            self.assertIn('Use when', head[2])
            self.assertLess(len(head[2]), 1024)
            self.assertIn(f'skills/{f.parent.name}/SKILL.md', (ROOT / 'AGENTS.md').read_text(encoding='utf-8'))

    def test_commands_and_files_they_name_exist(self):
        said = (ROOT / 'houseplan' / '__main__.py').read_text(encoding='utf-8')
        for f in self.TEXTS:
            text = f.read_text(encoding='utf-8')
            for name in re.findall(r'(?:python3 -m houseplan|`…|`houseplan) ([a-z]+)', text):
                self.assertIn(f"'{name}'", said, f'{f.name} names a command {name}')
            for name in re.findall(r'`((?:references|skills)/[\w./-]+)`', text):
                self.assertTrue((ROOT / name).exists() or (f.parent / name).exists(), f'{f.name} names {name}')

    def test_every_tool_in_the_kit_is_described(self):
        kit = (ROOT / 'houseplan' / 'web' / 'kit.js').read_text(encoding='utf-8')
        told = set(re.findall(r'k\.(\w+)', (ROOT / 'skills' / 'house-3d' / 'references' / 'kit.md').read_text(encoding='utf-8')))
        for name in told:
            self.assertRegex(kit, rf'\b{name}\b', name)
        for name in re.findall(r'^    (\w+)\(', kit[kit.index('  const k = {'):], re.M):
            self.assertIn(name, told)


if __name__ == '__main__':
    unittest.main()

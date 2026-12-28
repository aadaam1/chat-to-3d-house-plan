"""Every number in one place: what it is, its unit, and how it is known. Hand-made pages quote from here and are checked against it."""
import datetime
import json
import re

import numpy as np

from .around import shadow_cost
from .cost import estimate, span
from .drawing import roof_top
from .house import HouseError
from .measure import AREAS, areas, spans
from .model import buildings, levels, losses
from .rooms import study
from .systems import MONTHS, WAYS, coldest, energy, fresh_air, garden, heat_load, heating_hours, rain
from .units import other, words
from .weather import read

HOW = dict(measured='read off the house file', simulated='from the simulated year', calculated='a first sum from the house and its weather', assumed='a rule of thumb nobody has confirmed',
           given='given by the owner', looked='looked up, with its source')


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-')


class Facts:
    def __init__(self, us=False):
        self.us, self.all, self.gaps = us, {}, []

    def add(self, key, label, value, unit='', digits=0, how='calculated', note=''):
        if value is None or isinstance(value, (float, np.floating)) and not np.isfinite(value):
            return
        if isinstance(value, str):
            text = value
        else:
            value = round(float(value), max(0, digits) + 2)
            v, name, n = other(value, 'water' if unit == 'm³' and key.startswith('rain.') else unit, self.us, digits)
            text = f'{round(v, n) + 0.:,.{max(0, n)}f}' + (name if name in ('', '%', '°C', '°') else f' {name}')
        if self.us:
            text = words(text)
        while key in self.all:
            key += '-2'
        self.all[key] = {k: v for k, v in dict(label=label, value=value, unit=unit, text=text, how=how, note=note).items() if v != ''}

    def range(self, key, label, pair, unit, how='calculated', note=''):
        self.add(key, label, f'{span(pair)} {unit}'.strip(), how=how, note=note)
        self.all[key].update(value=[float(v) for v in pair], unit=unit)


def outline(house, f):
    # The size of the main house: a shed on the same plot is not part of its length.
    main = set(buildings(house)[0])
    own = [w for w in house.walls if any(i in main for pair in w.faces for i in pair)] or house.walls
    corners = []
    for w in own:
        d = (w.b - w.a) / np.linalg.norm(w.b - w.a)
        corners += [p + s * w.thickness / 2 * np.array([-d[1], d[0]]) for p in (w.a, w.b) for s in (-1, 1)]
    size = np.ptp(corners, 0)
    f.add('house.name', 'Name', house.name, how='measured')
    f.add('house.length', 'Longer side of the house, outside', max(size), 'm', 1, 'measured')
    f.add('house.depth', 'Shorter side of the house, outside', min(size), 'm', 1, 'measured')
    warm = [r for r in house.rooms if r['heated']]
    f.add('house.floor', 'Heated floor', sum(r['area'] for r in warm), 'm²', 0, 'measured')
    f.add('house.rooms', 'Rooms', len(house.rooms), how='measured')
    f.add('house.storeys', 'Storeys', storeys(house), how='measured')
    f.add('house.glass', 'Window glass', sum(o.area for o in house.windows), 'm²', 1, 'measured')
    f.add('house.volume', 'Heated air', sum(z['volume_m3'] for z in house.envelope['zones'] if z['heated']), 'm³', 0, 'measured')
    f.add('house.ridge', 'Highest point above the ground', roof_top(house) - house.site['ground_level'] if any(s['roof'] for s in house.surfaces) else None, 'm', 1, 'measured')


def storeys(house):
    """Floors to live on. A shelf or an air space above a small room is not a storey."""
    main = set(buildings(house)[0])
    areas = [sum(house.rooms[i]['area'] for i in rooms if i in main) for _, rooms in levels(house)]
    return sum(a > .15 * max(areas) for a in areas)


def by_room(house, f, summary, found):
    for r in house.rooms:
        k = f'rooms.{slug(r["id"])}'
        f.add(f'{k}.name', 'Name', r['id'], how='measured')
        f.add(f'{k}.area', f'{r["id"]}, floor', r['area'], 'm²', 1, 'measured')
        if not r['open_to_roof']:
            f.add(f'{k}.height', f'{r["id"]}, ceiling height', r['height'], 'm', 2, 'measured')
        if summary:
            f.add(f'{k}.warm', f'{r["id"]}, hours above 26°C', summary['room_hours_above_26'].get(r['id']), 'hours', 0, 'simulated')
            f.add(f'{k}.daylight', f'{r["id"]}, daylit hours that reach its goal', summary['daylight_hours'].get(r['id']), 'hours', 0, 'simulated', f'Of {summary["hours"]:,} daytime hours in a year')
            f.add(f'{k}.en17037', f'{r["id"]}, daylight level after EN 17037', summary.get('daylight_level', {}).get(r['id']), how='simulated', note='Minimum, medium or high. Points stand clear of furniture')
    for t in found['walk']['trips']:
        f.add(f'walk.{slug(t["name"])}', t['name'], t['metres'], 'm', 1, 'measured', 'Along the path you would walk')


def running(house, s, folder, fresh, f):
    count, given = s['people'], s['people'] is not None
    air, sun = fresh_air(house, s), garden(house, s)
    if air:
        f.add('people', 'People', air['people'], how='given' if given else 'assumed', note='' if given else 'Counted from the beds')
        f.add('air.total', 'Fresh air through the house', air['total'], 'm³/h', 0, 'calculated', 'From rules of thumb for each wet room and person')
        f.add('air.changes', 'Air changed each hour', air['changes'], '', 2)
        f.add('air.modelled', 'Fresh air the simulated year uses', air['modelled'], 'm³/h', 0, 'assumed')
        for way, name in (('out', 'air taken out'), ('into', 'air brought in')):
            for room, v in air[way].items():
                f.add(f'air.{way}.{slug(room)}', f'{room}, {name}', v, 'm³/h', 0)
    for name, days in sun.items():
        for day, v in days.items():
            f.add(f'sun.{slug(name)}.{slug(day)}', f'{name}, direct sun on {day}', v, 'hours', 1, 'calculated', 'Clear sky. The house, its outbuildings, its trees' + (' and the neighbours drawn throw shade. Hills are left out' if house.neighbours else ' throw shade. Hills and neighbours are left out'))
    fall = rain(house, s)
    if fall:
        f.add('rain.year', 'Rain in a year', fall['year'], 'mm', 0, 'given')
        f.add('rain.roof', 'Roof that catches rain, seen from above', fall['roof'], 'm²', 0, 'measured')
        f.add('rain.caught', 'Rain caught in a year', fall['caught'], 'm³', 0)
        f.add('rain.need', 'Water that rain could replace', fall['need'], 'm³', 0, 'assumed', 'Toilets, washing and the garden')
        f.add('rain.tank', 'Tank', fall['tank'], 'm³', 0, 'given' if fall['given'] else 'calculated')
        f.add('rain.share', 'Share of that need the tank covers', 100 * fall['share'], '%', 0, 'calculated', 'With dry spells of up to twelve days. A drier summer covers less')
    else:
        f.gaps.append('Rain: give rain year_mm or months_mm in the systems file')
    named = house.site['weather']
    if not named or not (house.folder / named).is_file():
        f.gaps.append(f'Heat on the coldest day and solar power: {"the weather file " + named + " is missing" if named else "the house has no weather file"}')
        return dict(air=air, sun=sun, rain=fall)
    w = read(house)
    load = heat_load(house, w, s)
    f.add('peak.outside', 'Coldest day', load['cold'], '°C', 0, 'given' if load['given'] else 'calculated', '' if load['given'] else 'Only 35 hours of the year are colder in this weather file. Local rules may name another figure')
    f.add('peak.heat', 'Heat needed on the coldest day', load['W'] / 1000, 'kW', 1, 'calculated', 'Without sun, people or a margin for warming up. Hot water comes on top')
    f.add('peak.m2', 'Heat needed on the coldest day, each m²', load['W'] / sum(z['floor_m2'] for z in house.envelope['zones'] if z['heated']), 'W/m²')
    for r in load['rooms']:
        for own in r['rooms'][:1]:
            f.add(f'peak.rooms.{slug(own)}', f'{" with ".join(r["rooms"])}, heat on the coldest day', r['W'], 'W', -1)
    heat = heating_hours(folder) if fresh else None
    e = energy(house, w, s, heat)
    f.add('energy.household', 'Power for lights, cooking and appliances', e['household'], 'kWh', 0, 'given' if e['household_given'] else 'assumed')
    f.add('energy.water', 'Heat for hot water', e['water'], 'kWh', -1, 'assumed')
    for r in e['roofs']:
        k = f'solar.roofs.{slug(r["id"])}'
        f.add(f'{k}.each', f'{r["id"]}, power from 1 kW of panels in a year', r['each'], 'kWh', -1)
        f.add(f'{k}.room', f'{r["id"]}, panels it has room for', r['room_kW'], 'kW', 1, 'assumed', '70% of the roof covered')
        f.add(f'{k}.area', f'{r["id"]}, area', r['area'], 'm²', 0, 'measured')
        f.add(f'{k}.pitch', f'{r["id"]}, pitch', r['tilt'], '°', 0, 'measured')
    if e['kW']:
        f.add('solar.kW', 'Solar panels', e['kW'], 'kW', 1, 'given')
        f.add('solar.year', 'Power from the panels', e['made'].sum(), 'kWh', -1)
        for i, m in enumerate(MONTHS):
            f.add(f'solar.months.{m.lower()}', f'{m}, power from the panels', e['made'][i], 'kWh', -1)
    if heat is not None:
        f.add('energy.need', 'Power the house uses in a year', e['need'].sum(), 'kWh', -1)
        f.add('energy.bought', 'Power bought in a year', e['bought'].sum(), 'kWh', -1, 'calculated', 'Matched hour by hour')
        if e['kW']:
            f.add('energy.own', 'Share of its power the house makes itself', 100 * (1 - e['bought'].sum() / e['need'].sum()), '%')
            f.add('solar.sold', 'Power sent to the grid', e['sold'].sum(), 'kWh', -1)
        for i, m in enumerate(MONTHS):
            f.add(f'energy.months.{m.lower()}', f'{m}, power bought', e['bought'][i], 'kWh', -1)
        mine = e['ways'][e['kind']]
        f.add('energy.heating', f'{mine["fuel"].capitalize()} for heating and hot water', mine['kWh'], 'kWh', -1, 'calculated', mine['label'])
        f.add('energy.rate', f'{mine["label"]}, heat for each kWh bought', mine['rate'], 'kWh', 1, 'given' if s['heating']['efficiency'] else 'calculated')
        for k, v in e['ways'].items():
            if v['cost']:
                p = e['price'][v['fuel']]
                f.range(f'energy.bills.{slug(k)}', f'{v["label"]}, a year of heating and hot water', v['cost'], e['currency'], 'looked', f'{v["fuel"]} price from {p["source"]}, {p.get("date") or "no date"}')
    return dict(air=air, sun=sun, rain=fall, load=load, energy=e)


def gather(house, folder, s, prices=None, fresh=False):
    """All the facts about a house, and the working behind them. Fresh says whether the results folder still matches the house."""
    f, summary = Facts(house.us), None
    if fresh:
        summary = json.loads((folder / 'summary.json').read_text(encoding='utf-8'))
    else:
        f.gaps.append('Heating, daylight and summer: run a year first, or run it again if the house changed')
    outline(house, f)
    a = areas(house)
    for k, label, unit, digits, note in AREAS:
        f.add(f'size.{k.replace("_", "-")}', label, a[k] * (100 if unit == '%' else 1), unit, digits, 'calculated' if k == 'mean_U' else 'measured', note)
    widest = spans(house, 1)
    if widest:
        f.add('size.span', 'Widest clear distance for an engineer to look at', widest[0][0], 'm', 1, 'measured', widest[0][1])
    by_room(house, f, summary, study(house))
    for n in house.neighbours:
        k = f'near.{slug(n["id"])}'
        f.add(f'{k}.height', f'{n["id"]}, height', n['height'], 'm', 1, 'given' if not n['how'] or n['low'] == n['high'] else 'calculated', f'From {n["how"]}, between {n["low"]:.1f} and {n["high"]:.1f} m' if n['how'] else '')
    for name, days in shadow_cost(house, more=False).items():
        for day, c in days.items():
            f.add(f'near.sun.{slug(name)}.{slug(day)}', f'{name}, direct sun the neighbours take on {day}', c['none'] - c['likely'], 'hours', 1, 'calculated', 'Clear sky, at the middle of the windows or the terrace')
    lost = losses(house)
    f.add('loss.all', 'Lost for each degree it is colder outside', sum(lost.values()), 'W/K')
    for k, v in lost.items():
        f.add(f'loss.{slug(k)}', f'{k}, lost for each degree', v, 'W/K')
    if summary:
        f.add('summer.limit', 'Too warm starts at this temperature', 26, '°C', how='assumed', note='A common limit for homes. Many people sleep badly above it')
        f.add('heating.year', 'Heating in a year', summary['heating_kWh'], 'kWh', 0, 'simulated')
        f.add('heating.m2', 'Heating in a year, each m²', summary['heating_kWh'] / summary['floor_m2'], 'kWh/m²', 0, 'simulated')
        f.add('heating.sun', 'Sun let in through the windows in a year', summary['solar_kWh'], 'kWh', 0, 'simulated')
        for k, v in summary['hours_above_26'].items():
            f.add(f'summer.{slug(k)}', f'{k}: warmest room, hours above 26°C', v, 'hours', 0, 'simulated')
            f.add(f'summer.{slug(k)}.peak', f'{k}: warmest it gets inside', summary['peak_C'].get(k), '°C', 1, 'simulated')
    worked = running(house, s, folder, fresh, f)
    if prices:
        c = estimate(house, prices)
        if c['rows']:
            f.range('cost.all', 'Building cost', c['total'], c['currency'], 'looked', 'Sum of the priced parts. Sources are in the price file')
        if c['whole']:
            f.range('cost.whole', 'Building cost at published prices for a whole house', c['whole']['total'], c['currency'], 'looked')
        for r in c['rows']:
            f.range(f'cost.{slug(r["label"])}', r['label'], r['total'], c['currency'], 'looked')
    else:
        f.gaps.append('Cost: there is no price file yet')
    return dict(format=1, house=house.name, made=datetime.date.today().isoformat(), results='match the house' if fresh else 'missing or out of date', how=HOW, gaps=f.gaps, facts=f.all), worked


def read_facts(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if data['format'] == 1 and data['facts'] is not None else None
    except (OSError, ValueError, KeyError):
        raise HouseError(f'{path.name} is not a facts file. Make one with: greenfield facts "HOUSE.json"') from None

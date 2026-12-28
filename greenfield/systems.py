"""First sums for what makes a house run: heat on the coldest day, fresh air, power from the roof, rain and energy bills.

Each needs a few facts about the people and the plan. They live in "<house> systems.json" next to the house file.
What is not given is a rule of thumb, and is marked as assumed wherever it is used. An engineer sizes the real thing.
"""
import csv
import json
import math

import numpy as np

from .house import HouseError, inside
from .rooms import sleeps, use, within
from .scene import rotation
from .shade import reach, solids, sun_hours

SOLAR = dict(kW=0, roofs=[], losses=14, battery_kWh=0)
WARMTH = dict(kind='heat pump', efficiency=None, flow_C=35)
RAIN = dict(year_mm=None, months_mm=None, tank_m3=None, garden_m2=0, person_l=37)
SYSTEMS = dict(format=1, people=None, household_kWh=None, hot_water_l=40, coldest_C=None, heating=WARMTH, solar=SOLAR, rain=RAIN,
               energy_prices={}, currency='', spots={}, notes='')
# Heat delivered for each kWh bought. A heat pump depends on the weather, so it is worked out hour by hour.
WAYS = {'heat pump': ('Air to water heat pump', None, 'electricity'), 'electric': ('Direct electric heating', 1., 'electricity'), 'gas': ('Gas boiler', .92, 'gas'),
        'pellets': ('Pellet boiler', .85, 'pellets'), 'wood': ('Wood stove', .75, 'wood'), 'oil': ('Oil boiler', .88, 'oil'), 'district': ('District heating', .97, 'district')}
FUELS = ('electricity', 'electricity sold', 'gas', 'pellets', 'wood', 'oil', 'district')
# Air to take out of wet rooms, m3/h. Guides differ by a few either way.
OUT = dict(bath=40, kitchen=40, toilet=20, service=20)
PER_PERSON = 30
PANEL, FILLED = .21, .7  # kW of panels on each m2, and the share of a roof they can fill.
MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
# How a household spreads its power over the day.
DAY = np.array([5, 4, 4, 4, 4, 5, 8, 10, 9, 8, 8, 9, 11, 10, 8, 8, 9, 12, 15, 16, 15, 13, 10, 7], float)
DAY /= DAY.sum()


def bad(text):
    raise HouseError(f'Systems file: {text}')


def filled(own, spec, where):
    if not isinstance(own, dict):
        bad(f'{where} should be an object')
    unknown = [k for k in own if k not in spec]
    if unknown:
        bad(f'unknown {", ".join(unknown)} in {where}. Accepted: {", ".join(spec)}')
    return spec | own


def amount(v, where, least=0, most=1e6):
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not least <= v <= most):
        bad(f'{where} should be a number from {least:g} to {most:g}')
    return v


def check_systems(own):
    """The settings with everything left out filled in, or a plain message."""
    s = filled(own, SYSTEMS, 'the file')
    if s['format'] != 1:
        bad('expected format 1')
    s['heating'], s['solar'], s['rain'] = (filled(s[k], spec, k) for k, spec in (('heating', WARMTH), ('solar', SOLAR), ('rain', RAIN)))
    amount(s['people'], 'people', 1, 40)
    amount(s['household_kWh'], 'household_kWh', 0, 1e5)
    amount(s['hot_water_l'], 'hot_water_l', 0, 500)
    amount(s['coldest_C'], 'coldest_C', -60, 25)
    if s['heating']['kind'] not in WAYS:
        bad(f'heating kind is one of {", ".join(WAYS)}')
    amount(s['heating']['efficiency'], 'heating efficiency', .3, 8)
    amount(s['heating']['flow_C'], 'heating flow_C', 25, 75)
    for k, most in (('kW', 200), ('losses', 60), ('battery_kWh', 500)):
        amount(s['solar'][k], f'solar {k}', 0, most)
    for k, most in (('year_mm', 12000), ('tank_m3', 1000), ('garden_m2', 1e5), ('person_l', 300)):
        amount(s['rain'][k], f'rain {k}', 0, most)
    months = s['rain']['months_mm']
    if months is not None:
        if not isinstance(months, list) or len(months) != 12:
            bad('rain months_mm holds twelve numbers')
        for v in months:
            amount(v, 'rain months_mm', 0, 3000)
            if v is None:
                bad('rain months_mm holds twelve numbers')
    if not isinstance(s['energy_prices'], dict) or not isinstance(s['spots'], dict):
        bad('energy_prices and spots are objects')
    for fuel, p in s['energy_prices'].items():
        if fuel not in FUELS:
            bad(f'energy_prices {fuel}: use {", ".join(FUELS)}')
        p = filled(p, dict(low=None, high=None, source='', date=''), f'energy_prices {fuel}')
        low, high = amount(p['low'], f'{fuel} low', 0), amount(p['high'], f'{fuel} high', 0)
        if None in (low, high) or low > high:
            bad(f'energy_prices {fuel}: give low and high for one kWh, low first')
        if not p['source']:
            bad(f'energy_prices {fuel}: name the source')
    for name, p in s['spots'].items():
        if not isinstance(p, list) or len(p) != 2:
            bad(f'spots {name}: give [x, y] in metres')
        for v in p:
            if v is None:
                bad(f'spots {name}: give [x, y] in metres')
            amount(v, f'spots {name}', -1e4, 1e4)
    return s


def systems_file(path):
    return path.with_name(f'{path.stem} systems.json')


def read_systems(path):
    file = systems_file(path)
    if not file.is_file():
        return check_systems({})
    try:
        return check_systems(json.loads(file.read_text(encoding='utf-8')))
    except json.JSONDecodeError as err:
        raise HouseError(f'{file.name} is not valid JSON at line {err.lineno}') from None


def people(house, s):
    return s['people'] or max(1, sum(sleeps(b) for b in house.boxes if b['kind'] == 'bed')), s['people'] is not None


# Heat on the coldest day

def coldest(w):
    """The air temperature that all but 0.4% of the hours of the year stay above."""
    return float(np.percentile(w.air, .4))


def heat_load(house, w, s):
    """Heat each room needs to stay warm on the coldest day, with no help from sun, people or cooking, in W."""
    zones, h = house.envelope['zones'], house.heat
    cold = s['coldest_C'] if s['coldest_C'] is not None else coldest(w)
    day = np.arange(8760) / 24
    turn = 2 / 8760 * (w.air * np.exp(2j * np.pi * day / 365)).sum()
    soil = h['ground_C'] if h['ground_C'] is not None else float((w.air.mean() + .32 * (turn * np.exp(-2j * np.pi * (day - 65) / 365)).real).min())
    out = []
    for i, z in enumerate(zones):
        if not z['heated']:
            continue
        warm = z['heat_to'] if z['heat_to'] is not None else h['heat_to']
        parts = {}
        for f in house.envelope['surfaces']:
            if i not in (f['a'], f['b']) or f['b'] == -3:
                continue
            other = f['b'] if f['a'] == i else f['a']
            if other >= 0:
                # An unheated room beside settles about halfway to the outside.
                gap = 0 if zones[other]['heated'] else (warm - cold) / 2
            else:
                gap = warm - (soil if other == -2 else cold)
            if gap:
                key = {'window': 'Windows', 'door': 'Doors', 'wall': 'Walls', 'roof': 'Roof', 'floor': 'Floor'}[f['part']]
                parts[key] = parts.get(key, 0) + f['area'] * f['U'] * gap
                if other < 0 and f['part'] not in ('window', 'door'):
                    parts['Junctions'] = parts.get('Junctions', 0) + f['area'] * h['thermal_bridges'] * gap
        parts['Fresh air'] = z['volume_m3'] * 1207 / 3600 * (h['air_changes'] * (1 - h['heat_recovery']) + h['leakage']) * (warm - cold)
        total = sum(parts.values())
        out.append(dict(name=z['name'], rooms=[house.rooms[j]['id'] for j in z['rooms']], W=total, W_m2=total / z['floor_m2'], parts=parts))
    whole = {}
    for r in out:
        for k, v in r['parts'].items():
            whole[k] = whole.get(k, 0) + v
    return dict(cold=cold, given=s['coldest_C'] is not None, soil=soil, rooms=out, parts=whole, W=sum(r['W'] for r in out))


# Fresh air

def shared(total, weights, step=5):
    """Split a total over weights in whole steps, so that the parts still add up."""
    exact = np.array(weights, float) / sum(weights) * total / step
    out = np.floor(exact).astype(int)
    for i in np.argsort(out - exact, kind='stable')[:int(round(total / step)) - out.sum()]:
        out[i] += 1
    return [int(v) * step for v in out]


def fresh_air(house, s):
    """Air to bring into living rooms and bedrooms and to take out of wet rooms, m3/h, in balance."""
    count, _ = people(house, s)
    gone, given = [], []
    for r in house.rooms:
        if not r['heated']:
            continue
        kind, kinds = use(house, r), {b['kind'] for b in house.boxes if b['kind'] and within(r, b)}
        take = max(OUT.get(kind, 0), OUT['kitchen'] if 'kitchen' in kinds else 0)
        if take:
            gone.append((r['id'], take))
        if kind in ('living', 'bedroom', 'study'):
            beds = sum(sleeps(b) for b in house.boxes if b['kind'] == 'bed' and within(r, b))
            given.append((r['id'], dict(living=40, study=20, bedroom=max(20, 25 * beds))[kind]))
    volume = sum(z['volume_m3'] for z in house.envelope['zones'] if z['heated'])
    if not gone or not given:
        return None
    total = 5 * math.ceil(max(sum(v for _, v in gone), PER_PERSON * count) / 5)
    out = dict(zip([n for n, _ in gone], shared(total, [v for _, v in gone])))
    into = dict(zip([n for n, _ in given], shared(total, [v for _, v in given])))
    return dict(total=total, out=out, into=into, changes=total / volume, modelled=house.heat['air_changes'] * volume, people=count)


# Power from the roof

def roofs(house):
    """Each roof face with its size, slope and the way it looks."""
    turn, out = rotation(house.site['bearing']), []
    for f in house.surfaces:
        if not f['roof']:
            continue
        p = np.array(f['points'], float)
        n = np.cross(p, np.roll(p, -1, 0)).sum(0) / 2
        area = float(np.linalg.norm(n))
        if area < .5 or abs(n[2]) / area < .2:
            continue
        n = n / area * np.sign(n[2])
        east, north, _ = turn @ n
        out.append(dict(id=f['id'], area=area, flat=float(area * n[2]), tilt=math.degrees(math.acos(min(1, n[2]))), faces=math.degrees(math.atan2(east, north)) % 360, normal=n, points=p))
    return out


def on_slope(w, normal, ground=.2):
    """Sun on a tilted face each hour, W/m2, as (straight, rest). Hay and Davies, with the bright ring around the sun going with the straight part."""
    cosine, up = np.maximum(0, w.sun @ normal), np.maximum(math.sin(math.radians(5)), w.sun[:, 2])
    beyond = 1361 * (1 + .033 * np.cos(2 * np.pi * (np.arange(8760) // 24 + 1) / 365))
    ring = np.clip(w.direct_n / beyond, 0, 1)
    straight = w.direct_n * cosine + w.diffuse_h * ring * cosine / up
    rest = w.diffuse_h * (1 - ring) * (1 + normal[2]) / 2 + w.global_h * ground * (1 - normal[2]) / 2
    return straight, rest


def power(house, w, roof, losses=14, found=None):
    """kWh each hour from 1 kW of panels on a roof face, with the shade of the house and its trees."""
    turn = rotation(house.site['bearing'])
    straight, rest = on_slope(w, turn @ roof['normal'], house.site['ground_reflectance'])
    p = roof['points']
    middle = p.mean(0)
    spots = np.array([middle, *(middle + .7 * (q - middle) for q in p)]) + roof['normal'] * .08
    up = np.nonzero((w.sun[:, 2] > .01) & (straight > 1))[0]
    lit = np.zeros(8760)
    if len(up):
        month = w.dates[up, 0]
        lit[up] = reach(house, spots, w.sun[up] @ turn, lambda t: ~np.isin(month, t['leaf_months']), found).mean(0)
    sun = straight * lit + rest
    # Panels lose a little at low angles, and in heat.
    cosine = np.maximum(.05, w.sun @ (turn @ roof['normal']))
    glance = np.clip(1 - .05 * (1 / cosine - 1), 0, 1)
    cell = w.air + .03 * sun
    return (straight * lit * glance + rest * .95) / 1000 * (1 - .0035 * (cell - 25)) * (1 - losses / 100), float(lit[up] @ straight[up] / max(1, straight[up].sum()))


def pump(air, flow):
    """Heat from an air heat pump for each kWh of power: a share of what physics allows at these temperatures."""
    return np.clip(.42 * (flow + 273.15) / np.maximum(5, flow + 3 - air), 1, 6.5)


def heating_hours(folder):
    with open(folder / 'hourly.csv', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f))
    j = rows[0].index('Heating kWh')
    out = np.array([float(r[j]) for r in rows[1:]])
    if len(out) != 8760:
        raise HouseError('hourly.csv does not hold a whole year')
    return out


def energy(house, w, s, heat=None):
    """The year hour by hour: what the house uses, what the roof makes, and what is bought and sold."""
    count, known = people(house, s)
    yearly = s['household_kWh'] if s['household_kWh'] is not None else 2000 + 500 * count
    home = np.tile(DAY, 365) * yearly / 365
    # Water is heated by 40 degrees, and a tank loses about a fifth.
    water = np.tile(np.isin(np.arange(24), (5, 6, 13, 14)) / 4, 365) * count * s['hot_water_l'] * 1.163 * 40 / 1000 * 1.2
    kind, own = s['heating']['kind'], s['heating']['efficiency']
    warm = heat if heat is not None else np.zeros(8760)
    ways = {}
    for k, (label, share, fuel) in WAYS.items():
        rate, hot = (pump(w.air, s['heating']['flow_C']), pump(w.air, 52)) if share is None else (share, share)
        if k == kind and own:
            rate = hot = own
        ways[k] = dict(label=label, fuel=fuel, heating=warm / rate, water=water / hot)
    mine = ways[kind]
    for v in ways.values():
        v['kWh'] = float((v['heating'] + v['water']).sum())
        v['rate'] = float((warm + water).sum() / max(1e-9, v['kWh']))
        price = s['energy_prices'].get(v['fuel'])
        v['cost'] = (v['kWh'] * price['low'], v['kWh'] * price['high']) if price else None
    need = home + (mine['heating'] + mine['water'] if mine['fuel'] == 'electricity' else 0)
    found, faces_, made = solids(house), roofs(house), np.zeros(8760)
    for f in faces_:
        f['hourly'], f['lit'] = power(house, w, f, s['solar']['losses'], found)
        f['each'], f['room_kW'] = float(f['hourly'].sum()), f['area'] * FILLED * PANEL
    size, chosen = s['solar']['kW'], s['solar']['roofs']
    unknown = [n for n in chosen if n not in [f['id'] for f in faces_]]
    if unknown:
        bad(f'solar roofs: there is no roof called {", ".join(unknown)}. The roofs are {", ".join(f["id"] for f in faces_)}')
    placed = {}
    if size:
        # The best faces fill up first, unless some are named.
        left = size
        for f in sorted((f for f in faces_ if not chosen or f['id'] in chosen), key=lambda f: -f['each']):
            put = min(left, f['room_kW'])
            if put > .05:
                placed[f['id']] = put
                made += f['hourly'] * put
            left -= put
        if left > .05:
            bad(f'solar kW: {size:g} kW does not fit. There is room for about {size - left:.1f} kW')
    made = np.maximum(0, made)
    store, kept, bought, sold = 0., s['solar']['battery_kWh'], np.zeros(8760), np.zeros(8760)
    store = kept / 2
    for i in range(8760):
        spare = made[i] - need[i]
        if spare > 0:
            put = min(spare * .95, kept - store, kept / 2)
            store += put
            sold[i] = spare - put / .95
        else:
            take = min(-spare, store * .95, kept / 2)
            store -= take / .95
            bought[i] = -spare - take
    month = w.dates[:, 0].astype(int) - 1
    by = lambda v: np.bincount(month, v, 12)
    return dict(people=count, people_given=known, household=yearly, household_given=s['household_kWh'] is not None, water=float(water.sum()), heat=float(warm.sum()), heat_known=heat is not None,
                roofs=faces_, placed=placed, kW=size, battery=kept, kind=kind, ways=ways, need=by(need), made=by(made), bought=by(bought), sold=by(sold),
                price=s['energy_prices'], currency=s['currency'])


# Rain

def tank(inflow, need, size):
    """Share of the need a tank covers over a year, day by day, after one year of running in."""
    level, met = size / 2, 0.
    for turn in range(2):
        for day in range(365):
            level = min(size, level + inflow[day])
            take = min(level, need[day])
            level -= take
            met += take * turn
    return float(met / max(1e-9, need.sum()))


def rain(house, s):
    """Rain off the roofs against what could use it. None until someone says how much it rains."""
    r = s['rain']
    if r['months_mm'] is None and not r['year_mm']:
        return None
    fall = np.array(r['months_mm'], float) if r['months_mm'] is not None else np.full(12, r['year_mm'] / 12)
    count, _ = people(house, s)
    flat = sum(f['flat'] for f in roofs(house))
    long = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
    month = np.repeat(np.arange(12), long)
    if house.site['latitude'] < 0:
        summer = np.isin(month, (10, 11, 0, 1, 2))
    else:
        summer = np.isin(month, (4, 5, 6, 7, 8))
    # Rain comes in fits and starts: six wet days a month and up to twelve dry ones in a row. A fifth is lost on the roof and in the filter.
    date = np.concatenate([np.arange(1, n + 1) for n in long])
    wet = np.isin(date, (3, 4, 8, 12, 13, 22)).astype(float)
    share = wet / np.bincount(month, wet, 12)[month]
    inflow = flat * fall[month] * share / 1000 * .8
    need = count * r['person_l'] / 1000 + r['garden_m2'] * .002 * summer
    sizes = [1, 2, 3, 5, 8, 12]
    covered = {v: tank(inflow, need, v) for v in sizes}
    # The first that covers most of it. Beyond that a larger tank mostly stands full or empty.
    best = next(v for v in sizes if covered[v] >= min(.85, covered[sizes[-1]] - .04))
    mine = r['tank_m3'] or best
    return dict(by_month=r['months_mm'] is not None, roof=flat, year=float(fall.sum()), caught=float(inflow.sum()), need=float(need.sum()), months=np.bincount(month, inflow, 12), uses=np.bincount(month, need, 12), covered=covered, tank=mine,
                given=bool(r['tank_m3']), share=tank(inflow, need, mine), people=count)


# Sun in the garden

def spots(house, s):
    """Places outdoors to look at, each as a few points: every terrace where it is not built over, and those the owner named."""
    out = {name: [[float(p[0]), float(p[1]), house.site['ground_level'] + .1]] for name, p in s['spots'].items()}
    for f in house.surfaces:
        p = np.array(f['points'], float)
        if f['roof'] or np.ptp(p[:, 2]) > .05 or f['id'] in out:
            continue
        low, high = p[:, :2].min(0), p[:, :2].max(0)
        x, y = (v.ravel() for v in np.meshgrid(*(np.linspace(a, b, max(3, min(13, int(b - a) + 1))) for a, b in zip(low + .3, high - .3))))
        clear = inside(p[:, :2], x, y)
        for r in house.rooms:
            clear &= ~inside(r['outline'], x, y)
        if clear.any():
            out[f['id']] = [[float(a), float(b), float(p[:, 2].max()) + .1] for a, b in zip(x[clear], y[clear])]
    return out


def garden(house, s):
    """Hours of direct sun on a clear day in each place, averaged over it."""
    at = spots(house, s)
    if not at:
        return {}
    hours, out, i = sun_hours(house, [p for v in at.values() for p in v]), {}, 0
    for name, v in at.items():
        out[name] = {day: float(h[i:i + len(v)].mean()) for day, h in hours.items()}
        i += len(v)
    return out

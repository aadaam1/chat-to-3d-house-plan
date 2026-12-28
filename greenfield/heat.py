"""Hourly heat balance of every zone, wall layer by wall layer.

Each surface is a chain of nodes through its layers. Each zone has an air node and a radiant node. Air moves between
zones through doors, and to the outside through windows that open. Every step is implicit and checked for energy in against out.
All cases of a study are solved side by side.
"""
import copy
import math

import numpy as np

from .fabric import CONVECTIVE, GROUND, OUTER, OUTSIDE, RADIANT, SEALED
from .house import House, HouseError
from .scene import rotation

PACE = 4  # steps in an hour. Hourly steps smear out the peaks
STEP = 3600. / PACE
SETTLE = 92 * 24  # hours of the year's end run first, so walls start at a fair temperature
GLOW = 5.67e-8


def is_night(hour, night):
    start, end = night
    return (hour >= start) | (hour < end) if start > end else (hour >= start) & (hour < end)


def nodes(surface, light):
    """Heat capacity of each node J/m2K and resistance between neighbours m2K/W, from face to face."""
    size, gap, half = [0.], [], 0.
    for _, d, k, density, c in surface['layers']:
        if light and density >= 1000:
            c *= .1
        n = max(1, min(8, math.ceil(d / .04))) if density >= 250 else max(1, min(3, math.ceil(d / .1)))
        for _ in range(n):
            gap.append(half + d / n / k / 2)
            half = d / n / k / 2
            size.append(density * c * d / n)
    gap.append(half if surface['layers'] else surface['R'])
    if surface['b'] == GROUND:
        # Half a metre of soil moves with the floor. Below it the ground follows the season.
        gap[-1] += .125 / 1.5
        return [*size, 4.5e5, 4.5e5, 0.], [*gap, .25 / 1.5, .125 / 1.5]
    return size + [0.], gap


class Network:
    """One building, ready to step through time. Surfaces are padded to one length so that they solve together."""

    def __init__(self, house, envelope, light=False):
        self.house, self.zones, self.surfaces = house, envelope['zones'], envelope['surfaces']
        self.links, self.vents = envelope['links'], envelope['vents']
        h, count = house.heat, len(self.zones)
        chains = [nodes(f, light) for f in self.surfaces]
        k, long = len(chains), max(len(size) for size, _ in chains)
        self.store, matrix = np.zeros((k, long)), np.zeros((k, long, long))
        self.area = np.array([f['area'] for f in self.surfaces])
        self.a, self.b = (np.array([f[s] for f in self.surfaces]) for s in 'ab')
        self.conv = np.array([[CONVECTIVE[f['faces'][0]], CONVECTIVE[f['faces'][1]] if f['b'] >= 0 else 0] for f in self.surfaces])
        self.rad = np.array([[RADIANT, RADIANT if f['b'] >= 0 else 0] for f in self.surfaces])
        self.out = np.array([0. if f['b'] >= 0 or f['b'] == SEALED else 200. if f['b'] == GROUND else OUTER for f in self.surfaces])
        for i, (size, gap) in enumerate(chains):
            # The last node of a chain always sits in the last place. Unused places in between stay alone.
            place = [*range(len(size) - 1), long - 1]
            self.store[i, place] = size
            for p, q, r in zip(place, place[1:], gap):
                matrix[i, [p, q], [p, q]] += 1 / r
                matrix[i, [p, q], [q, p]] -= 1 / r
            unused = np.arange(len(size) - 1, long - 1)
            matrix[i, unused, unused] = 1
        d = np.arange(long)
        matrix[:, d, d] += self.store / STEP
        matrix[:, 0, 0] += self.conv[:, 0] + self.rad[:, 0]
        matrix[:, -1, -1] += self.conv[:, 1] + self.rad[:, 1] + self.out
        self.solve = np.linalg.inv(matrix)

        # Fold all surfaces into one small system of zone air and radiant temperatures.
        self.face = np.zeros((2 * count, 2 * k))
        system = np.zeros((2 * count, 2 * count))
        for i in range(k):
            sides = [(0, self.a[i], 0)] + ([(1, self.b[i], -1)] if self.b[i] >= 0 else [])
            for s, z, p in sides:
                for m, link in ((z, self.conv[i, s]), (z + count, self.rad[i, s])):
                    self.face[m, i + s * k] += self.area[i] * link
                    system[m, m] += self.area[i] * link
                    for t, y, q in sides:
                        system[m, y] -= self.area[i] * link * self.solve[i, p, q] * self.conv[i, t]
                        system[m, y + count] -= self.area[i] * link * self.solve[i, p, q] * self.rad[i, t]
        rr = np.linalg.inv(system[count:, count:])
        self.fold = system[:count, count:] @ rr
        self.radiant, self.radiant_air = rr, -rr @ system[count:, :count]
        self.system = system[:count, :count] - self.fold @ system[count:, :count]

        volume, floor = (np.array([z[key] for z in self.zones]) for key in ('volume_m3', 'floor_m2'))
        warm = np.array([z['heated'] for z in self.zones])
        air = 1.2 * 1006 * math.exp(-house.site['elevation'] / 8300)  # J per m3 and K, thinner with height
        self.air = air
        self.contents = (volume * air + floor * h['furniture_Wh_m2K'] * 3600) / STEP
        flow = volume * air / 3600
        self.leak = flow * h['leakage']
        self.fresh = flow * h['air_changes'] * warm
        self.night = flow * h['night_air_changes'] * warm
        envelope_m2 = np.zeros(count)
        for f in self.surfaces:
            if f['b'] in (OUTSIDE, GROUND) and f['part'] != 'window':
                envelope_m2[f['a']] += f['area']
        self.bridges = envelope_m2 * h['thermal_bridges']
        self.people = floor * warm
        cooled = floor * [z['cooled'] for z in self.zones]
        self.cooling = 1000 * h['cooling_kW'] * cooled / max(1e-9, cooled.sum())
        self.heat_day = np.array([-1e6 if not z['heated'] else h['heat_to'] if z['heat_to'] is None else z['heat_to'] for z in self.zones], float)
        self.heat_night = self.heat_day if h['heat_to_night'] is None else np.minimum(self.heat_day, h['heat_to_night'])

        # Where sun ends up, per m2 of each face: most strikes the floor first, the rest spreads over every face. Some goes back out through glass.
        dark = 1 - house.reflectance['floor']
        self.sun = np.zeros((k, 2, count))
        self.sun_air = np.full(count, h['sun_on_furniture'], float)
        for z in range(count):
            faces = [(i, s) for i in range(k) for s in (0, 1) if (self.a, self.b)[s][i] == z]
            floors = [(i, s) for i, s in faces if self.surfaces[i]['faces'][s] == 'up']
            first = .7 * dark if floors else 0
            for i, s in floors:
                self.sun[i, s, z] += first / sum(self.area[j] for j, _ in floors)
            total = sum(self.area[j] for j, _ in faces)
            gone = sum(self.area[j] * house.glazing[self.surfaces[j]['name']]['g'] for j, _ in faces if self.surfaces[j]['part'] == 'window' and self.b[j] < 0) / total
            solid = [(i, s) for i, s in faces if self.surfaces[i]['part'] != 'window']
            for i, s in solid:
                self.sun[i, s, z] += (1 - first) * (1 - gone) / sum(self.area[j] for j, _ in solid)
            self.sun[:, :, z] *= 1 - self.sun_air[z]


def openings(vents, wind, wind_from, turn, count):
    """Air through windows, in m3/s: what the wind drives across a room, and factors for warmth and gusts."""
    hours = len(wind)
    across, rise, single = np.zeros((hours, count)), np.zeros(count), [[] for _ in range(count)]
    # Typical wind pressure on a low house with some shelter, by angle from the wind.
    angles, pressure = [0, 45, 90, 135, 180], [.4, .1, -.3, -.35, -.2]

    def settle(p, area):
        """Pressure inside at which as much air enters as leaves, then the flow."""
        lo, hi = p.min(-1), p.max(-1)
        for _ in range(40):
            mid = (lo + hi) / 2
            d = p - mid[..., None]
            more = (area * np.sign(d) * np.sqrt(np.abs(d))).sum(-1) > 0
            lo, hi = np.where(more, mid, lo), np.where(more, hi, mid)
        d = p - ((lo + hi) / 2)[..., None]
        return .6 * (area * np.sqrt(np.maximum(0, d))).sum(-1)
    for z, own in enumerate(vents):
        if not own:
            continue
        area = np.array([v['area'] for v in own])
        out = np.array([turn @ v['normal'] for v in own])
        faces = np.degrees(np.arctan2(out[:, 0], out[:, 1]))
        off = np.abs((wind_from[:, None] - faces + 180) % 360 - 180)
        across[:, z] = settle(np.interp(off, angles, pressure), area) * wind
        # Openings at two heights draw by warmth. This is the flow per root of the temperature difference.
        rise[z] = settle(-2 * 9.81 / 293 * np.array([v['middle'] for v in own]), area)
        single[z] = [(v['area'], v['height']) for v in own]
    return across, rise, single


def simulate(networks, w, cases, outer):
    """Step every case through the year.

    A case names its network and may change the weather or use: air (hourly temperature), sun (W per zone and hour),
    cooling, windows (whether they open), fan (hours of forced night air). outer holds sun on outside faces by direction.
    Returns hourly results per case and zone.
    """
    nets = [networks[c.get('network', 'design')] for c in cases]
    first = nets[0]
    house, count, k = first.house, len(first.zones), len(first.surfaces)
    # Cases with other constructions may need longer chains. Pad them all alike, keeping the outer face last.
    long = max(n.store.shape[1] for n in nets)

    def padded(m, axes):
        short = long - m.shape[-1]
        if not short:
            return m
        for axis in axes:
            m = np.insert(m, [m.shape[axis] - 1] * short, 0, axis=axis)
        return m
    solve = np.stack([padded(n.solve, (1, 2)) for n in nets])
    store = np.stack([padded(n.store, (1,)) for n in nets]) / STEP

    def stack(name):
        return np.stack([getattr(n, name) for n in nets])
    system, fold, radiant, radiant_air, face, sun_share = (stack(n) for n in ('system', 'fold', 'radiant', 'radiant_air', 'face', 'sun'))
    contents, leak, fresh, night_air, bridges, people = (stack(n) for n in ('contents', 'leak', 'fresh', 'night', 'bridges', 'people'))
    heat_day, heat_night, sun_air = (stack(n) for n in ('heat_day', 'heat_night', 'sun_air'))
    cooling = stack('cooling') * np.array([[c.get('cooling', True)] for c in cases])
    heats = [n.house.heat for n in nets]

    def setting(name):
        return np.array([[h[name]] for h in heats], float)
    recovery, open_above, cool_to, radiant_part = (setting(n) for n in ('heat_recovery', 'open_above', 'cool_to', 'radiant_share'))
    may_open = np.array([[c.get('windows', True)] for c in cases])
    hours = len(w.air)
    air = np.stack([c.get('air', w.air) for c in cases], 1)
    sun = np.stack([c['sun'] for c in cases], 1)
    dark = np.stack([is_night(w.hour, h['night']) for h in heats], 1)
    fan = np.stack([c.get('fan', np.zeros(hours, bool)) for c in cases], 1)
    gains = np.where(dark[:, :, None], setting('night_W_m2'), setting('day_W_m2')) * people
    inner = first.b >= 0
    a, b = first.a, np.maximum(0, first.b)
    conv, rad, area = first.conv, first.rad, first.area
    out = first.out

    # Outside each surface: air warmed by sun on the wall and cooled by the open sky. The ground follows the season, late and damped.
    beyond = np.zeros((hours, len(cases), k))
    day = np.arange(hours) / 24
    chill = GLOW * ((w.sky_C + 273.15) ** 4 - (w.air + 273.15) ** 4) * .9
    for i, f in enumerate(first.surfaces):
        if f['b'] == OUTSIDE:
            beyond[:, :, i] = air
            if f['sky']:
                view = (1 + (f['normal'][2] if f['normal'] is not None else 0)) / 2
                warmth = view ** 1.5 * chill[:, None] * np.ones(len(cases))
                if f['layers']:
                    warmth = warmth + outer[tuple(np.round(f['normal'], 4))][:, None] * np.array([n.surfaces[i]['absorptance'] for n in nets])
                beyond[:, :, i] += warmth / OUTER
        elif f['b'] == GROUND:
            for s, h in enumerate(heats):
                if h['ground_C'] is not None:
                    beyond[:, s, i] = h['ground_C']
                    continue
                mean = air[:, s].mean()
                turn = 2 / hours * (air[:, s] * np.exp(2j * np.pi * day / 365)).sum()
                beyond[:, s, i] = mean + .32 * (turn * np.exp(-2j * np.pi * (day - 65) / 365)).real
    across, rise, single = openings(first.vents, w.wind * house.site['wind'], w.wind_from, rotation(house.site['bearing']), count)
    slots = max([len(s) for s in single] + [1])
    size, tall = np.zeros((count, slots)), np.zeros((count, slots))
    for z, own in enumerate(single):
        for j, (m2, high) in enumerate(own):
            size[z, j], tall[z, j] = m2, high
    gusts = .01 + .001 * (w.wind * house.site['wind']) ** 2
    links = [(l['a'], l['b'], .6 / 3 * l['width'] * l['height'] ** 1.5 * math.sqrt(9.81 / 293) * first.air) for l in first.links]
    la, lb, lk = (np.array([l[i] for l in links], t) for i, t in ((0, int), (1, int), (2, float)))

    n = len(cases)
    diag = np.arange(count)
    room, star = np.full((n, count), 20.), np.full((n, count), 20.)
    chain = np.full((n, k, long), 20.)
    result = {name: np.zeros((hours, n, count), np.float32) for name in ('air', 'felt', 'heat', 'cool', 'vent')}
    corner = solve[:, :, 0, 0], solve[:, :, 0, -1], solve[:, :, -1, 0], solve[:, :, -1, -1]
    worst = 0.
    for i, keep in [(i, False) for i in range(hours - SETTLE, hours) for _ in range(PACE)] + [(i, True) for i in range(hours) for _ in range(PACE)]:
        outside = air[i][:, None]
        q = np.einsum('nksz,nz->nks', sun_share, sun[i])
        load = gains[i]
        push = q[:, :, 0]
        pull = q[:, :, 1] + out * beyond[i]
        rest = (solve @ (store * chain)[..., None])[..., 0]
        ends = np.concatenate([rest[:, :, 0] + corner[0] * push + corner[1] * pull, rest[:, :, -1] + corner[2] * push + corner[3] * pull], 1)
        known = (face @ ends[..., None])[..., 0]
        known[:, count:] += load * radiant_part
        base = known[:, :count] - (fold @ known[:, count:, None])[..., 0] + contents * room + load * (1 - radiant_part) + sun_air * sun[i]
        # The air handler skips heat recovery, and extra night air runs, only while cooler air helps.
        helps = (room > open_above) & (outside < room)
        flow = leak + bridges + fresh * np.where(helps, 1, 1 - recovery)
        flow = flow + night_air * (fan[i][:, None] | (dark[i][:, None] & (room > cool_to - 2) & (outside > 14) & (outside < room)))
        matrix = system.copy()
        if len(links):
            swap = lk * np.sqrt(np.maximum(.2, np.abs(room[:, la] - room[:, lb])))
            for j in range(len(links)):
                matrix[:, la[j], la[j]] += swap[:, j]
                matrix[:, lb[j], lb[j]] += swap[:, j]
                matrix[:, la[j], lb[j]] -= swap[:, j]
                matrix[:, lb[j], la[j]] -= swap[:, j]
        still = matrix.copy()
        matrix[:, diag, diag] += contents + flow
        right = base + flow * outside
        t = np.linalg.solve(matrix, right[..., None])[..., 0]
        # Someone opens the windows when it gets warm and the air outside is cooler, just as far as needed.
        want = may_open & (t > open_above) & (outside < t - .5)
        vent = np.zeros((n, count))
        if want.any():
            gap = np.maximum(0, t - outside)
            most = .5 * (size * np.sqrt(gusts[i] + .0035 * tall * gap[..., None])).sum(-1)
            most = np.maximum(most, np.sqrt(across[i] ** 2 + rise ** 2 * gap)) * first.air * want
            trial = matrix.copy()
            trial[:, diag, diag] += most
            opened = np.linalg.solve(trial, (right + most * outside)[..., None])[..., 0]
            over = opened < open_above
            part = (opened - outside) * (t - open_above) / np.maximum(1e-6, (t - opened) * (open_above - outside))
            vent = most * np.where(over & (open_above > outside), np.clip(part, 0, 1), 1)
            flow = flow + vent
            matrix[:, diag, diag] += vent
            right = base + flow * outside
            t = np.linalg.solve(matrix, right[..., None])[..., 0]
        # Hold each zone between its limits: 1 heated, 2 cooled, 3 cooled as hard as possible.
        low = np.where(dark[i][:, None], heat_night, heat_day)
        state = np.where(t < low - 1e-9, 1, np.where((t > cool_to + 1e-9) & (cooling > 0), 2, 0))
        power = np.zeros((n, count))
        for _ in range(12):
            if not state.any():
                break
            held = (state == 1) | (state == 2)
            goal = np.where(state == 1, low, cool_to)
            trial, r = matrix.copy(), right - cooling * (state == 3)
            trial[held] = np.eye(count)[np.nonzero(held)[1]]
            r = np.where(held, goal, r)
            t = np.linalg.solve(trial, r[..., None])[..., 0]
            power = np.where(held, (matrix @ t[..., None])[..., 0] - right, -cooling * (state == 3))
            new = np.where((state == 1) & (power < -1e-6), 0, state)
            new = np.where((state == 2) & (power > 1e-6), 0, new)
            new = np.where((state == 2) & (power < -cooling - 1e-6), 3, new)
            new = np.where((state == 3) & (t < cool_to - 1e-9), 2, new)
            new = np.where((state == 0) & (t < low - 1e-9), 1, new)
            new = np.where((state == 0) & (t > cool_to + 1e-9) & (cooling > 0), 2, new)
            if (new == state).all():
                break
            state = new
        else:
            raise ArithmeticError('Heating and cooling did not settle')
        star = (radiant @ known[:, count:, None])[..., 0] + (radiant_air @ t[..., None])[..., 0]
        near = push + conv[:, 0] * t[:, a] + rad[:, 0] * star[:, a]
        far = pull + np.where(inner, conv[:, 1] * t[:, b] + rad[:, 1] * star[:, b], 0)
        new = rest + solve[:, :, :, 0] * near[..., None] + solve[:, :, :, -1] * far[..., None]
        stored = (area[:, None] * store * (new - chain)).sum((1, 2)) + (contents * (t - room)).sum(1)
        came = (area * out * (beyond[i] - new[:, :, -1])).sum(1) + (flow * (outside - t)).sum(1) + power.sum(1) + load.sum(1)
        came = came + (area * (q[:, :, 0] + q[:, :, 1])).sum(1) + (sun_air * sun[i]).sum(1)
        worst = max(worst, float(np.abs(stored - came).max()))
        room, chain = t, new
        if keep:
            for name, v in (('air', t), ('felt', (t + star) / 2), ('heat', np.maximum(power, 0) / 1000), ('cool', np.maximum(-power, 0) / 1000), ('vent', vent)):
                result[name][i] += v / PACE
    if not all(np.isfinite(v).all() for v in result.values()):
        raise ArithmeticError('Temperatures are not finite')
    if worst > .5:
        raise ArithmeticError(f'Heat balance does not close, off by {worst:.2f} W')
    return [{key: v[:, s] for key, v in result.items()} for s in range(n)]


def screened(gains, screen, months, hour):
    active = np.isin(months, screen['months']) & (hour >= screen['from_hour']) & (hour < screen['to_hour'])
    return [dict(g, kWh=g['kWh'] * (1 - screen['cut'] * active * (g['id'] in screen['openings']))) for g in gains]


def by_zone(house, gains, key='kWh'):
    """Sun through the glass in W for every hour and zone."""
    zones = house.envelope['zones']
    where = {house.rooms[i]['id']: z for z, own in enumerate(zones) for i in own['rooms']}
    out = np.zeros((8760, len(zones)))
    for g in gains:
        out[:, where[g['room']]] += 1000 * g[key]
    return out


def warmer(w, latitude, rise):
    """The same year with a hot summer: the full rise in the three summer months, half of it in the month before and after."""
    month = (w.dates[:, 0] + (6 if latitude < 0 else 0) - 1) % 12 + 1
    return w.air + rise * np.select([np.isin(month, [6, 7, 8]), np.isin(month, [5, 9])], [1, .5], 0)


def scenarios(house, w, solved):
    """The design, then the same year with one thing changed at a time."""
    gains, h = solved['gains'], house.heat
    networks = {'design': Network(house, house.envelope), 'light': Network(house, house.envelope, light=True)}
    sun = by_zone(house, gains)
    cooled = h['cooling_kW'] > 0
    off = dict(cooling=False)
    base = 'Cooling off' if cooled else 'Design'
    cases = {'Design': dict(sun=sun)}
    if cooled:
        cases[base] = dict(sun=sun, **off)
    if h['hot_summer']:
        hot = warmer(w, house.site['latitude'], h['hot_summer'])
        cases['Hot summer'] = dict(sun=sun, air=hot)
        if cooled:
            cases['Hot summer, cooling off'] = dict(sun=sun, air=hot, **off)
        if any(house.envelope['vents']):
            cases['Hot summer, ' + ('cooling off, ' if cooled else '') + 'windows stay shut'] = dict(sun=sun, air=hot, windows=False, **off)
    if any(house.envelope['vents']):
        cases[f'{base}, windows stay shut'] = dict(sun=sun, windows=False, **off)
    if any(density >= 1000 for f in house.envelope['surfaces'] for _, _, _, density, _ in f['layers']):
        cases[f'{base}, no heavy materials'] = dict(sun=sun, network='light', **off)
    if house.trees:
        cases[f'{base}, no trees'] = dict(sun=by_zone(house, gains, 'bare_kWh'), **off)
    for s in house.screens:
        cases[f'{base}, {s["name"]}'] = dict(sun=by_zone(house, screened(gains, s, w.dates[:, 0], w.hour)), **off)
    for t in house.trials:
        data = copy.deepcopy(house.data)
        data['constructions'] = data.get('constructions', {}) | t['constructions']
        data['heat'] = data.get('heat', {}) | t['heat']
        data['insulation'] = t['insulation'] or data.get('insulation', 'good')
        try:
            other = House(data, house.folder)
        except HouseError as err:
            raise HouseError(f'trial {t["name"]}: {err}') from None
        networks[t['name']] = Network(other, other.envelope)
        cases[f'{base}, {t["name"]}'] = dict(sun=sun, network=t['name'], **off)
    warm = [z['heated'] for z in house.envelope['zones']]
    return dict(zip(cases, simulate(networks, w, list(cases.values()), solved['outer']))), networks['design'].bridges[warm]

"""The house as it looks: colours, thickness and furniture on top of the shared geometry, for drawings and the 3D view."""
import math
import re
from collections import namedtuple

import numpy as np

from .fabric import OUTSIDE, construction
from .furniture import blocks, front, outward, solid, stairwell
from .house import chord, inside, polygon_area
from .scene import faces, rotation, outside
from .weather import sun_path

COLOURS = dict(
    concrete='#c2c6bd', screed='#cfcfc4', brick='#bc714e', hollow_brick='#cc8d68', sand_lime='#e6e0d1', aerated_concrete='#dcdfd8', stone='#b5ad9c',
    rammed_earth='#b9805a', clay_plaster='#f3e9d8', lime_render='#f4eddf', plasterboard='#f6f2e8', tiles='#c98663', wood='#dcba8c', clt='#e8ca9e',
    wood_fibre='#cfa86a', cellulose='#ddcf9f', mineral_wool='#e8cf7c', framed_insulation='#e3cb8a', eps='#eee3bd', xps='#e9cdb0', pir='#e6d79c',
    foam_glass='#8b948f', straw='#dfc271', soil='#96795a', insulated_brick='#d6a07c', clay_block='#cf8f68', adobe='#bd8a63', cob='#b98f68', compressed_earth='#ab7651',
    hempcrete='#cfcbaa', hemp='#c9c08d', sheep_wool='#ece7d6', cork='#a9794f', phenolic='#e3b7a4', foam_glass_gravel='#9aa39f', gravel='#b9b5aa', gypsum_fibre='#e9e6dc',
    gypsum_plaster='#f4f1e8', clay_board='#e0c5a3', cement_render='#dcdad2', fibre_cement='#aeb4b0', osb='#d5b27b', plywood='#dfc093', hardwood='#a9764a', slate='#5b676c', linoleum='#a8a78f',
    plaster='#f6f0e3', ceiling='#fbf8f0', floor='#e3c79c', paving='#e3dacb', building='#e4e5de', roof='#4a625b', door='#7f9b88', rafters='#f0e8d8', glass='#d4e5e5', ground='#afbb92', leaves='#8fa57a')
Shape = namedtuple('Shape', 'kind owner colour points')


def colour(house, name):
    return house.colours.get(name) or COLOURS.get(name, '#c9c6bd')


def shade(hexed, k):
    """A colour made lighter (k above 1) or darker."""
    rgb = [int(hexed[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{min(255, max(0, round(v * k))):02x}' for v in rgb)


def make_up(house, w):
    """Layers of a wall as (material, share of its thickness) from inside out, and the side that faces outdoors, 1 for left, -1 for right, 0 for an inner wall."""
    left = sum(a for (l, _), a in w.faces.items() if l < 0)
    right = sum(a for (_, r), a in w.faces.items() if r < 0)
    both = sum(a for pair, a in w.faces.items() if min(pair) >= 0)
    out = 0 if both >= .25 * max(left, right) else 1 if left > right else -1
    made = construction(house, w.construction or ('wall' if out else 'inner wall'), 'wall' if out else 'inner wall', w.thickness)
    total = sum(d for _, d, *_ in made['layers'])
    layers = [(m, d / total) for m, d, *_ in made['layers']] if total else [(w.material, 1.)]
    return layers, out


def roof_layers(house, s):
    """Roof layers with an outer covering, as (material, height taken up measured straight up), and whether they insulate.

    Over a flat ceiling the insulation lies on the ceiling, so the roof itself is only rafters and covering.
    """
    lean = abs(s['normal'][2])
    p = s['points'][:, :2]
    x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a, b, 24)[1:-1] for a, b in zip(p.min(0), p.max(0)))))
    keep = inside(p, x, y)
    under = house.room_at(x[keep], y[keep], house.roof_height(x[keep], y[keep]) - .1)
    open_rooms = [house.rooms[i] for i in np.unique(under) if i >= 0 and house.rooms[i]['open_to_roof']]
    if not open_rooms:
        return [('rafters', .18 / lean), ('roof', .04 / lean)]
    largest = max(open_rooms, key=lambda r: r['area'])
    made = construction(house, largest['roof_construction'] or 'roof', 'roof')['layers']
    return [(m, d / lean) for m, d, *_ in made or [('wood', .25)]] + [('roof', .04 / lean)]


def joints(house):
    """Wedges that fill the outside of a corner where two walls meet end to end at an angle."""
    for i, v in enumerate(house.walls):
        for w in house.walls[:i]:
            for p, d, a in ((v.a, -v.along, 0), (v.b, v.along, v.length)):
                for q, e, b in ((w.a, -w.along, 0), (w.b, w.along, w.length)):
                    turn = d[0] * e[1] - d[1] * e[0]
                    if np.linalg.norm(p - q) > .02 or abs(turn) < .05:
                        continue
                    n, m = np.array([-d[1], d[0]]) * np.sign(turn) * v.thickness / 2, np.array([e[1], -e[0]]) * np.sign(turn) * w.thickness / 2
                    # Both faces on the outside of the bend, carried on until they meet.
                    n, m = -n, -m
                    t = np.linalg.solve(np.array([d, -e]).T, (q + m) - (p + n))[0]
                    if 0 < t < 2:
                        yield v, w, [tuple(p), tuple(p + n), tuple(p + n + d * t), tuple(q + m)], v.base, float(min(v.height(a), w.height(b)))


FINISH = dict(wood='#e3c79c', tiles='#d5ddd6', stone='#d8cfbf')


def finish(house, r):
    """Wood, tiles or stone, from the file or from what the room holds."""
    if r['finish'] is None:
        wet = {'bath', 'shower', 'toilet', 'washer', 'tank'}
        holds = {b['kind'] for b in house.boxes if b['kind'] and r['floor'] - .3 < b['min'][2] < r['floor'] + 1.5 and inside(r['outline'], *(np.add(b['min'][:2], b['max'][:2]) / 2))}
        return 'tiles' if holds & wet or re.search(r'\b(bath|wc|toilet|shower|laundry|utility|plant|pantry)', r['id'], re.I) else 'stone' if re.search(r'\b(entry|entrance|porch|boot)', r['id'], re.I) else 'wood'
    return r['finish']


def minus(outline, hole):
    """A flat outline without an upright rectangle, as up to four pieces. The rectangle is west, south, east, north."""
    def cut(points, axis, at, keep):
        out = []
        for a, b in zip(points, points[1:] + points[:1]):
            s, t = keep * (a[axis] - at), keep * (b[axis] - at)
            if s >= 0:
                out.append(a)
            if s * t < 0:
                k = s / (s - t)
                out.append(tuple(p + (q - p) * k for p, q in zip(a, b)))
        return out
    x, y, X, Y = hole
    points = [tuple(map(float, p)) for p in outline]
    middle = cut(cut(points, 0, x, 1), 0, X, -1)
    pieces = cut(points, 0, x, -1), cut(points, 0, X, 1), cut(middle, 1, y, -1) if middle else [], cut(middle, 1, Y, 1) if middle else []
    return [p for p in pieces if len(p) > 2 and abs(polygon_area([q[:2] for q in p])) > .001]


def bar(w, u, v, low, high, near, far):
    """The faces of a straight piece fixed to a wall, from u to v along it and from near to far across it."""
    a, b = ([w.point(p, z, d) for p in (u, v) for d in (near, far)] for z in (low, high))
    middle = np.mean(a + b, 0)
    return [outward([np.array(p) for p in f], middle) for f in ([a[0], a[1], a[3], a[2]], [b[0], b[1], b[3], b[2]], [a[0], a[1], b[1], b[0]], [a[2], a[3], b[3], b[2]], [a[0], a[2], b[2], b[0]], [a[1], a[3], b[3], b[1]])]


def trim(house):
    """Door frames, handles and skirting boards. They are only for show."""
    for w in house.walls:
        half = w.thickness / 2
        for side, k in ((1, 0), (-1, 1)):
            rooms = {pair[k] for pair, area in w.faces.items() if pair[k] >= 0 and area > .3}
            for i in rooms:
                r = house.rooms[i]
                z, stops = r['floor'], [(o.left - .05, o.right + .05) for o in w.openings if min(q[1] for q in o.outline) < r['floor'] + .08 < max(q[1] for q in o.outline)]
                t = np.arange(.03, w.length, .06)
                x, y = (w.a[a] + w.along[a] * t + w.left[a] * side * (half + .04) for a in (0, 1))
                on = inside(r['outline'], x, y) & (w.base < z + .05) & ~np.any([(t > a) & (t < b) for a, b in stops] or [np.zeros(len(t), bool)], 0)
                for a, b in runs(on):
                    if b - a > 1:
                        for f in bar(w, t[a] - .03, t[b - 1] + .03, z, z + .07, side * half, side * (half + .012)):
                            yield Shape('trim', w.id, '#f7f3ea', f)
        for o in w.openings:
            if o.kind != 'door' or len(o.outline) != 4:
                continue
            low, high, outer = min(q[1] for q in o.outline), max(q[1] for q in o.outline), o.exterior
            c = colour(house, 'door') if outer else '#f7f3ea'
            for side in (1, -1):
                near, far = side * (half - .002), side * (half + .014)
                for u, v, z, top in ((o.left - .06, o.left, low, high + .06), (o.right, o.right + .06, low, high + .06), (o.left - .06, o.right + .06, high, high + .06)):
                    for f in bar(w, u, v, z, top, near, far):
                        yield Shape('trim', w.id, c, f)
                for u, v, z, top, a, b in ((o.right - .11, o.right - .085, low + 1.0, low + 1.025, .025, .075), (o.right - .21, o.right - .085, low + 1.0, low + 1.022, .062, .078)):
                    for f in bar(w, u, v, z, top, side * a, side * b):
                        yield Shape('trim', w.id, '#5d6663', f)


def runs(flags):
    """Stretches of true values as (first, one past the last)."""
    edge = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(flags, int), [0]])))
    return list(zip(edge[::2], edge[1::2]))


def base(house):
    """The slab and the foot of the outer walls below ground, so that the house is closed from underneath. Depths are only for show."""
    ground, c = house.site['ground_level'], colour(house, 'concrete')
    deep = ground - .5
    low = [r for r in house.rooms if ground - .3 <= r['floor'] <= ground + 1.2]
    for r in low:
        p = [tuple(map(float, q)) for q in r['outline']]
        p = p if polygon_area(p) > 0 else p[::-1]
        z = min(r['floor'] - .04, ground - .02)
        yield Shape('base', '', c, [(x, y, z - .25) for x, y in p[::-1]])
    for w in house.walls:
        if not ground - .3 <= w.base <= ground + 1.2 or not any(abs(r['floor'] - w.base) < 1.2 for r in low):
            continue
        # A little inside the wall face, so that the two never share a plane and flicker.
        half = max(.01, w.thickness / 2 - .02)
        for f in bar(w, 0, w.length, deep if make_up(house, w)[1] else ground - .27, w.base + .001, -half, half):
            yield Shape('base', '', c, f)


def shapes(house):
    """Everything to be drawn, as coloured flat faces in house axes."""
    yield from base(house)
    look = {w.id: make_up(house, w) for w in house.walls}
    ground = house.site['ground_level']

    def side_colour(w, side):
        if w.material != 'plaster':
            return colour(house, w.material)
        layers, out = look[w.id]
        outer = out and side == (1 if out > 0 else -1)
        return colour(house, layers[-1 if outer else 0][0])
    walls = {w.id: w for w in house.walls}
    outer_doors = {o.id for o in house.openings if o.kind == 'door' and o.exterior}
    for f in faces(house):
        if f.kind in ('box', 'surface', 'neighbour'):
            continue
        if f.kind == 'wall':
            w = walls[f.owner]
            c = side_colour(w, {'left': 1, 'right': -1}.get(f.side, look[w.id][1] or 1))
        elif f.kind == 'glass':
            c = '#dde6e4' if house.glazing[f.material]['obscured'] else colour(house, 'glass')
        elif f.kind == 'ceiling':
            r = next(r for r in house.rooms if r['id'] == f.owner)
            made = construction(house, r['roof_construction'] or 'roof', 'roof')['layers']
            c = colour(house, made[0][0] if made and made[0][0] != 'plasterboard' else 'ceiling')
        else:
            c = FINISH[finish(house, next(r for r in house.rooms if r['id'] == f.owner))] if f.kind == 'floor' and 'floor' not in house.colours else colour(house, 'door' if f.kind == 'door' and f.owner in outer_doors else f.material)
        if f.kind in ('floor', 'ceiling'):
            # Floors look up and ceilings look down, and both stay open where stairs pass.
            points = [tuple(map(float, p)) for p in f.points]
            z = points[0][2]
            points = points if (polygon_area([p[:2] for p in points]) > 0) == (f.kind == 'floor') else points[::-1]
            pieces = [points]
            if f.kind == 'floor':
                through = stairwell(house, z, .1)
            else:
                above = {r['floor'] for r in house.rooms if -.05 < r['floor'] - z < .8}
                through = [b for b in house.boxes if b['kind'] == 'stairs' and b['min'][2] < z - 1 and z < b['max'][2] + .1 or any(b is q for v in above for q in stairwell(house, v, .1))]
            for b in through:
                pieces = [q for p in pieces for q in minus(p, (*b['min'][:2], *b['max'][:2]))]
            for p in pieces:
                yield Shape(f.kind, f.owner, c, p)
            continue
        yield Shape(f.kind, f.owner, c, f.points)
    yield from trim(house)
    for v, w, plan, low, high in joints(house):
        c = side_colour(v, look[v.id][1])
        low = min(low, ground)
        for a, b in zip(plan, plan[1:] + plan[:1]):
            yield Shape('wall', v.id, c, [(*a, low), (*b, low), (*b, high), (*a, high)])
        yield Shape('wall', v.id, c, [(*a, high) for a in plan])
    for s in house.surfaces:
        # Wound so that top faces look up, whichever way round the file lists them.
        p = s['points'][::-1] if s['normal'][2] < 0 else s['points']
        if s['roof']:
            layers = roof_layers(house, s)
            up = np.array([0, 0, sum(d for _, d in layers)])
            yield Shape('roof', s['id'], colour(house, layers[0][0]), p[::-1])
            yield Shape('roof', s['id'], colour(house, 'roof'), p + up)
            for a, b in zip(p, np.roll(p, -1, 0)):
                yield Shape('roof', s['id'], shade(colour(house, 'roof'), .9), [a, b, b + up, a + up])
        else:
            c, drop = colour(house, s['material']), np.array([0, 0, .06])
            yield Shape('surface', s['id'], c, p)
            if abs(s['normal'][2]) > .5:
                for a, b in zip(p, np.roll(p, -1, 0)):
                    yield Shape('surface', s['id'], shade(c, .85), [b, a, a - drop, b - drop])
    for b in house.boxes:
        for low, high, c, form in blocks(house, b):
            for points in solid(low, high, form):
                yield Shape('glow' if form == 'glow' else 'box', b['id'], c or colour(house, b['material']), points)
    for n in house.neighbours:
        c = colour(house, 'building')
        for part, points in outside(n):
            yield Shape('neighbour', n['id'], c if part == 'wall' else shade(c, .86), points)
    for t in house.tubes:
        a = np.linspace(0, 2 * math.pi, 17)[:-1]
        (x, y, z), r = t['centre'], t['diameter'] / 2
        yield Shape('tube', t['id'], '#fffdf2', [(x + r * math.cos(v), y + r * math.sin(v), z - .005) for v in a])


def levels(house):
    """Rooms grouped by storey, lowest first, as (floor height, room numbers)."""
    out = []
    for i in sorted(range(len(house.rooms)), key=lambda i: house.rooms[i]['floor']):
        z = house.rooms[i]['floor']
        if out and z - out[-1][0] < 1.5:
            out[-1][1].append(i)
        else:
            out.append((z, [i]))
    return out


def buildings(house):
    """Rooms grouped into separate buildings, as lists of room numbers with the largest heated one first."""
    group = list(range(len(house.rooms)))
    edges = []
    for r in house.rooms:
        p = np.array(r['outline'], float)
        edges.append(np.vstack([a + (b - a) * np.linspace(0, 1, max(2, int(np.linalg.norm(b - a) / .4) + 1))[:, None] for a, b in zip(p, np.roll(p, -1, 0))]))
    for i in range(len(edges)):
        for j in range(i):
            if group[i] != group[j] and np.linalg.norm(edges[i][:, None] - edges[j][None], axis=2).min() < 1:
                old, new = group[i], group[j]
                group = [new if g == old else g for g in group]
    out = {}
    for i, g in enumerate(group):
        out.setdefault(g, []).append(i)
    return sorted(out.values(), key=lambda own: -sum(house.rooms[i]['area'] * (1 if house.rooms[i]['heated'] else .1) for i in own))


def part(house, rooms):
    """One building with what stands close to it, as a house of its own for drawing at a larger scale."""
    from .house import House
    groups = buildings(house)
    if len(groups) < 2:
        return house
    limits = []
    for own in groups:
        p = np.vstack([house.rooms[i]['outline'] for i in own])
        limits.append((p.min(0), p.max(0)))
    mine = next(i for i, own in enumerate(groups) if rooms[0] in own)

    def gap(points, i):
        p = np.asarray(points, float)[:, :2]
        q = np.mean([p.min(0), p.max(0)], 0)
        return float(np.linalg.norm(np.maximum(0, np.maximum(limits[i][0] - q, q - limits[i][1]))))

    def here(points, most=1e9):
        far = [gap(points, i) for i in range(len(groups))]
        return far[mine] <= min(far) + 1e-9 and far[mine] < most
    names = {house.rooms[i]['id'] for i in groups[mine]}
    data = {k: v for k, v in house.data.items() if k not in ('trials', 'views', 'screens')}

    def keep(key, test):
        if data.get(key):
            # Boxes are read from the file itself, since a plain block of building counts as a neighbour by now.
            data[key] = [raw for raw, item in zip(house.data[key], house.data[key] if key == 'boxes' else getattr(house, dict(work_areas='areas', light_tubes='tubes').get(key, key))) if test(item)]
    keep('rooms', lambda r: r['id'] in names)
    keep('walls', lambda w: here([w.a, w.b]))
    keep('surfaces', lambda s: here(s['points']))
    keep('boxes', lambda b: here([b['min'], b['max']], 6))
    keep('neighbours', lambda n: here(n['outline'], 6))
    keep('trees', lambda t: here([t['centre']], 4))
    keep('light_tubes', lambda t: here([t['centre']]))
    data.pop('work_areas', None)
    # A house needs one light grid, though drawings make no use of it.
    largest = max((house.rooms[i] for i in groups[mine]), key=lambda r: r['area'])['id']
    data['rooms'] = [dict(r, grid=r['id'] == largest) for r in data['rooms']]
    low, high = limits[mine]
    keep('sections', lambda c: low['xy'.index(c['across'])] < c['at'] < high['xy'.index(c['across'])])
    out = House(data, house.folder)
    out.us = house.us
    return out


def name_point(house, r):
    """A clear spot for a room's name, away from its walls and its furniture."""
    p = np.array(r['outline'])
    x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a, b, 44)[1:-1] for a, b in zip(p.min(0), p.max(0)))))
    keep = inside(r['outline'], x, y)
    x, y = x[keep], y[keep]
    # Names are wide and low, so sideways room counts for less than half as much.
    room = np.full(len(x), np.inf)
    for a, b in zip(p, np.roll(p, -1, 0)):
        n = max(2, int(np.linalg.norm(b - a) / .1))
        for q in a + (b - a) * np.linspace(0, 1, n)[:, None]:
            room = np.minimum(room, np.hypot((x - q[0]) * .45, y - q[1]))
    well = stairwell(house, r['floor'])
    for b in house.boxes:
        (x0, y0, z0), (x1, y1, _) = b['min'], b['max']
        if b['kind'] != 'rug' and r['floor'] - .1 <= z0 < r['floor'] + 1.2 or any(b is q for q in well):
            gap = np.hypot(np.maximum(0, np.maximum(x0 - x, x - x1)) * .45, np.maximum(0, np.maximum(y0 - y, y - y1)))
            room = np.minimum(room, gap + .02)
    for o in house.openings:
        if o.kind == 'door' and r['id'] in o.rooms:
            # Keep off the leaf and its arc as well.
            c, half = o.wall.point((o.left + o.right) / 2, 0)[:2], (o.right - o.left) / 2
            u, v = (np.abs((x - c[0]) * d[0] + (y - c[1]) * d[1]) for d in (o.wall.along, o.wall.left))
            room = np.minimum(room, np.hypot(np.maximum(0, u - half), np.maximum(0, v - 2 * half - .1)) * .6 + .03)
    middle = np.hypot(*(np.array([x, y]) - p.mean(0)[:, None]))
    best = np.argmax(np.minimum(room, .7) - .02 * middle)
    return float(x[best]), float(y[best])


def losses(house):
    """What the heated rooms lose for each degree of difference, W/K, by part."""
    zones, h, out = house.envelope['zones'], house.heat, {}
    warm = [z['heated'] for z in zones]
    names = dict(wall='Walls', roof='Roof', floor='Floor', window='Windows', door='Doors')
    area = 0
    for f in house.envelope['surfaces']:
        if f['b'] < 0 and f['b'] != -3 and warm[f['a']]:
            out[names[f['part']]] = out.get(names[f['part']], 0) + f['area'] * f['U']
            area += f['area'] * (f['part'] not in ('window', 'door'))
    volume = sum(z['volume_m3'] for z in zones if z['heated'])
    out['Junctions'] = area * h['thermal_bridges']
    out['Fresh air'] = volume * 1207 / 3600 * (h['air_changes'] * (1 - h['heat_recovery']) + h['leakage'])
    return {k: round(v, 1) for k, v in out.items()}


INTEREST = {'sofa': 2, 'bed': 2.5, 'table': 1.6, 'round table': 1.6, 'kitchen': 2, 'island': 1.5, 'stove': 1, 'desk': 1.4, 'bath': 1.5, 'basin': 1.2, 'shower': 1, 'toilet': .5, 'stairs': 1, 'shelves': .8, 'tv': .7, 'armchair': .8,
            'coffee table': .8, 'plant': .4, 'lamp': .4, 'wall units': .3, 'cupboard': .4, 'coats': .8, 'washer': .5}


def inner_view(house, i, own, weights):
    """A spot and a direction that take in most of what is in a room, with a window in the picture when there is one."""
    r = house.rooms[i]
    way = dict(south=(0, -1), north=(0, 1), east=(1, 0), west=(-1, 0))
    marks = [(np.add(b['min'][:2], b['max'][:2]) / 2, weights.get(b['kind'], INTEREST.get(b['kind'], .3)), b['id'], way[front(house, b)]) for b in own]
    marks += [(np.array(o.wall.point((o.left + o.right) / 2, 0)[:2]), min(2., .5 + .35 * o.area) * (.5 if weights else 1), None, (0, 0)) for o in house.windows if r['id'] in o.rooms]
    marks = [m for m in marks if m[1] > 0]
    if not marks:
        return None
    p = np.array(r['outline'])
    x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a + .3, b - .3, 26) for a, b in zip(p.min(0), p.max(0)))))
    keep = inside(r['outline'], x, y)
    for b in house.boxes:
        (x0, y0, z0), (x1, y1, z1) = b['min'], b['max']
        if b['kind'] != 'rug' and z1 > r['floor'] + .3 and z0 < r['floor'] + 1.9:
            pad = .8 if z1 > r['floor'] + 1.2 else .3
            keep &= ~((x > x0 - pad) & (x < x1 + pad) & (y > y0 - pad) & (y < y1 + pad))
    if not keep.any():
        keep = inside(r['outline'], x, y)
    eyes = np.column_stack([x[keep], y[keep]])
    spots, value = np.array([m[0] for m in marks]), np.array([m[1] for m in marks])
    to = spots[None] - eyes[:, None]
    far = np.linalg.norm(to, axis=2)
    worth = value * np.clip(far / 1.8, 0, 1) ** 2 * np.clip(1.4 - far / 9, .3, 1)
    # Things show best from their front, and not at all from behind something tall.
    face = np.array([m[3] for m in marks], float)
    seen = -np.einsum('eik,ik->ei', to / np.maximum(far, 1e-6)[:, :, None], face)
    worth = worth * np.where(np.abs(face).sum(1) > 0, np.clip(.55 + .6 * seen, .15, 1), 1)
    for b in own:
        if b['max'][2] > r['floor'] + 1.35 and b['kind'] not in ('lamp', 'plant'):
            for t in np.linspace(.05, .92, 24):
                p = eyes[:, None] + to * t
                hidden = ((p > np.array(b['min'][:2]) - .05) & (p < np.array(b['max'][:2]) + .05)).all(2)
                worth = worth * np.where(hidden & np.array([m[2] != b['id'] for m in marks]), .15, 1)
    turn = np.radians(np.arange(0, 360, 10))
    ahead = np.column_stack([np.cos(turn), np.sin(turn)])
    angle = np.einsum('eik,tk->eti', to / np.maximum(far, 1e-6)[:, :, None], ahead)
    score = (worth[:, None] * np.clip((angle - math.cos(math.radians(40))) / .12, 0, 1)).sum(2)
    for b in own:
        # Nothing tall right in front of the lens.
        if b['max'][2] > r['floor'] + 1.2:
            q = np.clip(eyes, np.array(b['min'][:2]), np.array(b['max'][:2])) - eyes
            near = np.linalg.norm(q, axis=1)
            score = score - 2.5 * (np.clip(1.7 - near, 0, 1)[:, None] * ((q / np.maximum(near, 1e-6)[:, None]) @ ahead.T > .72))
    # A wall close by should not fill the picture either. Each direction looks along seven lines across the frame.
    outline, wall = np.array(r['outline'], float), np.full((len(eyes), len(ahead)), 99.)
    for a, b in zip(outline, np.roll(outline, -1, 0)):
        side, rest = b - a, a - eyes
        across = ahead[:, 0] * side[1] - ahead[:, 1] * side[0]
        across = np.where(np.abs(across) < 1e-9, 1e-9, across)
        along = (rest[:, :1] * side[1] - rest[:, 1:] * side[0]) / across
        on = (rest[:, :1] * ahead[:, 1] - rest[:, 1:] * ahead[:, 0]) / across
        wall = np.where((along > 0) & (on >= 0) & (on <= 1), np.minimum(wall, along), wall)
    score = score - 2.5 * np.mean([np.clip(1.8 - np.roll(wall, k, 1), 0, 1.5) for k in range(-3, 4)], axis=0)
    e, t = np.unravel_index(score.argmax(), score.shape)
    eye = eyes[e]
    return dict(eye=[*eye, r['floor'] + 1.5], target=[*(eye + ahead[t] * 3), r['floor'] + .95], angle=66, roof=True)


def framed(house, middle, way, height, angle=32, aspect=1.5):
    """The nearest eye and target that keep the main house, roof edges included, inside the picture."""
    near = [s['points'] for s in house.surfaces if s['roof']]
    pts = np.vstack([*near, *([w.a[0], w.a[1], house.site['ground_level']] for w in house.walls)])
    ahead = -np.array([*way, 0.])
    side = np.array([-ahead[1], ahead[0], 0.])
    tall = math.tan(math.radians(angle / 2)) * .9
    far = 4.
    for _ in range(200):
        eye = np.array([*(middle + way * far), height])
        # Turn towards the middle of what is seen, then see whether it fits.
        d = pts - eye
        depth = np.maximum(.1, d @ ahead)
        x, y = d @ side / depth, d[:, 2] / depth
        cx, cy = (x.min() + x.max()) / 2, (y.min() + y.max()) / 2
        if (d @ ahead).min() > 1 and np.ptp(x) / 2 < tall * aspect and np.ptp(y) / 2 < tall:
            break
        far *= 1.03
    target = eye + (ahead + side * cx + np.array([0, 0, cy])) * far
    return dict(eye=eye.tolist(), target=target.tolist())


def views(house):
    """Where to look from: the whole house from two corners, and each larger room with a window from its far side."""
    if house.views:
        return [dict(v) for v in house.views]
    pts = np.vstack([w.point(u, 0)[:2] for w in house.walls for u in (0, w.length)])
    low, high = pts.min(0), pts.max(0)
    middle, size = (low + high) / 2, float(np.linalg.norm(high - low))
    top = max(z for w in house.walls for _, z in w.profile)
    # Start on the side with most glass, which is usually the garden side.
    glass = sum((o.normal[:2] * o.area for o in house.windows), np.zeros(2))
    aims = [middle, *(low + (high - low) * [a, b] for a in (.15, .85) for b in (.15, .85))]
    height = top * .7 + size * .06

    def blocked(eye):
        """How much a neighbouring building or a tree gets in the way."""
        hidden = 0
        for aim in aims:
            way = np.linspace(-.1, .75, 50)
            line, z = eye + (np.array(aim) - eye) * way[:, None], height + (top * .6 - height) * way
            hidden += any((inside(n['outline'], *line.T) & (z < n['base'] + n['height'] + .5)).any() for n in house.neighbours)
            hidden += .4 * any((np.linalg.norm(line - t['centre'][:2], axis=1) < t['radius']).any() for t in house.trees)
        return hidden
    turns = np.radians(np.arange(7.5, 360, 15))
    spots = [np.array([math.sin(t), math.cos(t)]) for t in turns]
    glass = glass / max(1e-9, np.linalg.norm(glass))
    square = [max(abs(d)) for d in spots]
    # A tall picture, such as the cover, is taken from further back, so both places must be clear.
    cover = [max(blocked(middle + d * size * far) for far in (1.2, 1.5, 1.9)) for d in spots]
    first = max(range(len(spots)), key=lambda i: spots[i] @ glass - 1.2 * cover[i] - 1.5 * max(0, square[i] - .9) * 10)
    far = [i for i in range(len(spots)) if spots[i] @ spots[first] < -.4]
    second = max(far, key=lambda i: -spots[i] @ spots[first] - 1.2 * cover[i] - 1.5 * max(0, square[i] - .9) * 10)
    out = []
    for name, i in (('Garden side', first), ('Other side', second)):
        out.append(dict(name=name, **framed(house, middle, spots[i], height), angle=32, roof=True))
    out.append(dict(name='Roof off', eye=[middle[0] - .15 * size * 0, middle[1] - size * .55, size * 1.25], target=[*middle, 0], angle=36, roof=False))
    order = sorted(range(len(house.rooms)), key=lambda i: (not house.rooms[i]['heated'], -house.rooms[i]['area']))
    for i in [i for i in order if house.rooms[i]['area'] >= 4][:8]:
        r = house.rooms[i]
        own = [b for b in house.boxes if b['kind'] and b['kind'] != 'rug' and r['floor'] - .3 < b['min'][2] < r['floor'] + 1.6 and inside(r['outline'], *(np.add(b['min'][:2], b['max'][:2]) / 2))]
        kinds = {b['kind'] for b in own}
        if not own and (r['area'] < 9 or any(b['kind'] for b in house.boxes) or not any(r['id'] in o.rooms for o in house.windows)):
            continue
        looks = [(r['id'], {})]
        if 'kitchen' in kinds and kinds & {'sofa', 'bed'}:
            looks = [(r['id'], {'kitchen': .2, 'wall units': 0, 'fridge': 0, 'table': .7}), (f'{r["id"]}, kitchen', {'sofa': 0, 'armchair': 0, 'kitchen': 3, 'table': 1, 'shelves': 0, 'tv': 0, 'coffee table': 0})]
        for name, weights in looks:
            v = inner_view(house, i, own, weights)
            if v:
                out.append(dict(v, name=name))
    return out


def sun_table(house):
    """Direction to the sun every half hour on the 21st of each month, in house axes and by sun time.

    The latitude is rounded to a degree and the longitude left out, so a shared view does not give the site away.
    """
    turn = rotation(5 * round(house.site['bearing'] / 5))
    days = np.cumsum([0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30]) + 20
    out = []
    for half in range(48):
        sun = sun_path(round(house.site['latitude']), 0, 0, np.full(8760, half / 2))[days * 24]
        out.append(np.round(sun @ turn, 4).tolist())
    return [[out[h][m] for h in range(48)] for m in range(12)]


def model(house):
    """All that the 3D view and the editor need. It holds no coordinates, weather or file names."""
    groups = {}
    for s in shapes(house):
        groups.setdefault((s.kind, s.owner, s.colour), []).append([[round(float(v), 3) for v in p] for p in s.points])
    pts = np.vstack([w.point(u, 0)[:2] for w in house.walls for u in (0, w.length)])
    zones = house.envelope['zones']
    zone_of = {i: z for z in zones for i in z['rooms']}
    walls = []
    for w in house.walls:
        layers, out = make_up(house, w)
        part = 'wall' if out else 'inner wall'
        name = w.construction or part
        made = construction(house, name, part, w.thickness)
        kind = house.constructions.get(name, name)
        if isinstance(kind, dict):
            kind = kind.get('type', name)
        walls.append(dict(id=w.id, a=w.a.tolist(), b=w.b.tolist(), thickness=w.thickness, outside=out, construction=name, made=kind if isinstance(kind, str) else name,
                          layers=[[m.replace('_', ' '), round(1000 * d), colour(house, m)] for m, d, *_ in made['layers']], U=round(1 / (made['R'] + .17), 2)))
    average = {}
    for part in ('window', 'roof', 'door'):
        own = [f for f in house.envelope['surfaces'] if f['part'] == part and f['b'] < 0]
        average[dict(window='glassU').get(part, part + 'U')] = sum(f['area'] * f['U'] for f in own) / max(1e-9, sum(f['area'] for f in own)) if own else None
    return dict(
        us=house.us, name=house.name, bearing=5 * round(house.site['bearing'] / 5), ground=house.site['ground_level'], ground_colour=colour(house, 'ground'), leaf_colour=colour(house, 'leaves'),
        bounds=[pts.min(0).tolist(), pts.max(0).tolist()], top=max(z for w in house.walls for _, z in w.profile),
        groups=[dict(kind=k, id=o, colour=c, faces=f) for (k, o, c), f in groups.items()],
        rooms=[dict(id=r['id'], finish=finish(house, r), area=round(r['area'], 1), floor=r['floor'], heated=r['heated'], volume=round(r['area'] * r['height']) if r['height'] else None,
                    outline=[list(p) for p in r['outline']], shares=[house.rooms[j]['id'] for j in zone_of[i]['rooms'] if j != i]) for i, r in enumerate(house.rooms)],
        walls=walls, trees=[dict(centre=t['centre'], radius=t['radius'], months=t['leaf_months']) for t in house.trees],
        openings=[dict(id=o.id, wall=o.wall.id, kind=o.kind, left=o.left, right=o.right, area=round(o.area, 2), rooms=o.rooms) for o in house.openings],
        sun=sun_table(house), views=[dict(v, eye=[round(float(x), 2) for x in v['eye']], target=[round(float(x), 2) for x in v['target']]) for v in views(house)],
        levels=[z for z, _ in levels(house)],
        facts=dict(floor_m2=round(sum(r['area'] for r in house.rooms if r['heated']), 1), rooms=len(house.rooms),
                   glass_m2=round(sum(o.area for o in house.windows), 1), losses=losses(house)),
        notes=house.envelope['notes'], wood=colour(house, 'wood'), **average)

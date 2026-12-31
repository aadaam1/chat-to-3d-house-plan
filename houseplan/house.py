"""Read, check and measure a house file.

Metres throughout. X runs east and Y runs north before the site bearing is
applied, Z is up. The site bearing is the compass direction of the Y axis.
"""
import copy
import json
import math
import re
from pathlib import Path

import numpy as np

from .furniture import KINDS

FORMAT = 2
REQUIRED = object()


class HouseError(ValueError):
    """The house file needs a correction. The message says where."""


# Every accepted key and its default. Anything else in the file is an error,
# so a misspelt key cannot be silently ignored.
SITE = dict(latitude=REQUIRED, longitude=REQUIRED, weather=None, elevation=0,
            bearing=0, ground_level=0, ground_reflectance=.2, wind=.6)
ROOM = dict(id=REQUIRED, outline=REQUIRED, floor=0, height=None, open_to_roof=False,
            heated=True, cooled=True, heat_to=None, zone=None, floor_construction=None, roof_construction=None, finish=None, goal_lx=300, grid=True, grid_height=.85, margin=.32, spacing=.4)
WALL = {'id': REQUIRED, 'from': REQUIRED, 'to': REQUIRED, 'thickness': REQUIRED, 'top': REQUIRED,
        'base': 0, 'material': 'plaster', 'construction': None, 'party': False, 'openings': []}
OPENING = dict(id=REQUIRED, kind='window', at=None, width=None, sill=0, head=None, outline=None,
               glazing='clear', panes=1, mullions=None, mullion=.132, frame=.09, frame_depth=.078, material='wood', opens=None)
SURFACE = dict(id=REQUIRED, points=REQUIRED, material='wood', roof=False)
BOX = dict(id=REQUIRED, min=REQUIRED, max=REQUIRED, material='wood', kind=None, faces=None, hinge=None, sink=None, steps=None)
# A building nearby. Its height is to the top, and with eaves given it has a pitched roof along its longer side.
NEIGHBOUR = dict(id=REQUIRED, outline=REQUIRED, height=REQUIRED, eaves=None, base=None, low=None, high=None, how='')
TREE = dict(centre=REQUIRED, radius=REQUIRED, leaf_months=[], in_leaf=.15, bare=.75)
TUBE = dict(id=REQUIRED, centre=REQUIRED, diameter=.35, efficiency=.38)
AREA = dict(id=REQUIRED, rect=REQUIRED, height=.85, margin=.05, spacing=.4, goal_lx=300, skip=[])
GLAZING = dict(vt=REQUIRED, g=REQUIRED, u=REQUIRED, layers=None, obscured=False)
HEAT = dict(heat_to=20, heat_to_night=None, cool_to=25, cooling_kW=0, ground_C=None, air_changes=.4, heat_recovery=0, leakage=.05,
            night_air_changes=0, night=[22, 7], open_above=24, day_W_m2=3, night_W_m2=1.5, radiant_share=.5,
            furniture_Wh_m2K=20, sun_on_furniture=.1, thermal_bridges=.05, hot_summer=3)
SCREEN = dict(name=REQUIRED, openings=REQUIRED, months=REQUIRED, from_hour=0, to_hour=24, cut=REQUIRED)
VIEW = dict(name=REQUIRED, eye=REQUIRED, target=REQUIRED, angle=60, roof=True)
SECTION = dict(at=REQUIRED, across='x', look=1)
TRIAL = dict(name=REQUIRED, constructions={}, insulation=None, heat={})
LISTS = dict(rooms=ROOM, walls=WALL, surfaces=SURFACE, boxes=BOX, neighbours=NEIGHBOUR, trees=TREE, light_tubes=TUBE,
             work_areas=AREA, screens=SCREEN, trials=TRIAL, views=VIEW, sections=SECTION)
# Keys that change how the house is shown and not how it behaves.
LOOKS = ('notes', 'colours', 'views', 'sections')

REFLECTANCE = dict(plaster=.7, ceiling=.8, floor=.3, wood=.34, paving=.36, building=.23)
# Whole windows, frame included for u. Clear is a good triple-glazed one.
GLASS = {'clear': dict(vt=.70, g=.50, u=.85), 'obscured': dict(vt=.55, g=.50, u=.85, obscured=True), 'double': dict(vt=.80, g=.62, u=1.3),
         'sun control': dict(vt=.60, g=.32, u=1.0), 'old double': dict(vt=.79, g=.74, u=2.8), 'single': dict(vt=.88, g=.85, u=5.0)}


def fill(item, spec, where):
    if not isinstance(item, dict):
        raise HouseError(f'{where}: expected an object')
    unknown = [k for k in item if k not in spec]
    if unknown:
        raise HouseError(f'{where}: unknown {", ".join(unknown)}. Accepted: {", ".join(spec)}')
    out = {}
    for key, default in spec.items():
        if key not in item and default is REQUIRED:
            raise HouseError(f'{where}: {key} is required')
        out[key] = item[key] if key in item else copy.deepcopy(default)
        # A number stays a number. Text or true/false in its place is a mistake.
        if isinstance(default, (int, float)) and not isinstance(default, bool):
            number(out[key], f'{where} {key}')
    return out


def number(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise HouseError(f'{where}: expected a number, found {value!r}')
    return value


def numbers(value, size, where):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        raise HouseError(f'{where}: expected {size} numbers')
    for v in value:
        number(v, where)
    return value


def crosses(points):
    """Whether two sides of an outline that do not meet at a corner cross."""
    p, n = [np.array(q, float) for q in points], len(points)

    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    for i in range(n):
        for j in range(i + 2, n - (i == 0)):
            a, b, c, d = p[i], p[(i + 1) % n], p[j], p[(j + 1) % n]
            if side(a, b, c) * side(a, b, d) < -1e-12 and side(c, d, a) * side(c, d, b) < -1e-12:
                return True
    return False


def polygon_area(points):
    p = np.asarray(points, float)
    q = np.roll(p, -1, 0)
    return .5 * float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum())


def inside(outline, x, y):
    """Vectorised even-odd test for points in a plan outline."""
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    hit = np.zeros(x.shape, bool)
    for (ax, ay), (bx, by) in zip(outline, np.roll(outline, -1, 0)):
        if ay == by:
            continue
        hit ^= ((ay > y) != (by > y)) & (x < (bx - ax) * (y - ay) / (by - ay) + ax)
    return hit


def edge_distance(outline, x, y):
    best = np.full(np.shape(x), np.inf)
    for a, b in zip(np.asarray(outline, float), np.roll(np.asarray(outline, float), -1, 0)):
        d = b - a
        t = np.clip(((x - a[0]) * d[0] + (y - a[1]) * d[1]) / max(1e-12, d @ d), 0, 1)
        best = np.minimum(best, np.hypot(x - a[0] - t * d[0], y - a[1] - t * d[1]))
    return best


def chord(outline, u):
    """Lowest and highest point of a convex outline on the vertical line at u."""
    z = []
    for (a, p), (b, q) in zip(outline, outline[1:] + outline[:1]):
        if min(a, b) <= u <= max(a, b) and a != b:
            z.append(p + (q - p) * (u - a) / (b - a))
    if not z:
        raise HouseError('opening outline has no height')
    return min(z), max(z)


def inset(outline, width):
    """Move every edge of a convex, anticlockwise outline inwards."""
    if not width:
        return list(outline)
    lines = []
    for a, b in zip(np.asarray(outline, float), np.roll(np.asarray(outline, float), -1, 0)):
        d = (b - a) / np.linalg.norm(b - a)
        lines.append((a + width * np.array([-d[1], d[0]]), d))
    out = []
    for (p, d), (q, e) in zip([lines[-1]] + lines[:-1], lines):
        t = np.linalg.solve(np.array([d, -e]).T, q - p)[0]
        out.append(tuple(p + t * d))
    if polygon_area(out) <= 0 or any((np.array(b) - a) @ d <= 0 for a, b, (_, d) in zip(out, out[1:] + out[:1], lines)):
        raise HouseError('frame is wider than the opening')
    return out


class Opening:
    def __init__(self, raw, wall, where):
        o = fill(raw, OPENING, where)
        self.id, self.kind, self.wall = o['id'], o['kind'], wall
        if self.kind not in ('window', 'door', 'open'):
            raise HouseError(f'{where}: kind is window, door or open')
        if o['outline']:
            if any(o[k] is not None for k in ('at', 'width', 'head')):
                raise HouseError(f'{where}: give either an outline or at, width, sill and head')
            pts = [tuple(numbers(p, 2, where)) for p in o['outline']]
            if len(pts) < 3 or abs(polygon_area(pts)) < 1e-6:
                raise HouseError(f'{where}: outline has no area')
            if polygon_area(pts) < 0:
                pts.reverse()
            corners = [np.subtract(b, a) for a, b in zip(pts, pts[1:] + pts[:1])]
            if any(a[0] * b[1] - a[1] * b[0] <= 0 for a, b in zip(corners, corners[1:] + corners[:1])):
                raise HouseError(f'{where}: outline must be convex')
        else:
            at, w, s, h = (number(o[k], f'{where} {k}') for k in ('at', 'width', 'sill', 'head'))
            if w <= 0 or h <= s:
                raise HouseError(f'{where}: width and height must be positive')
            pts = [(at - w / 2, s), (at + w / 2, s), (at + w / 2, h), (at - w / 2, h)]
        self.outline = pts
        self.left, self.right = min(p[0] for p in pts), max(p[0] for p in pts)
        self.area = polygon_area(pts)
        self.material, self.glazing, self.frame, self.mullion = o['material'], o['glazing'], o['frame'], o['mullion']
        self.frame_depth, self.opens = o['frame_depth'], o['opens']
        if self.opens is not None and not 0 <= number(self.opens, f'{where} opens') <= 1:
            raise HouseError(f'{where}: opens is the share that can open, from 0 to 1')
        self.inner, self.panes, self.bars = pts, [], []
        if self.kind == 'window':
            try:
                self.inner = inset(pts, self.frame)
            except HouseError as err:
                raise HouseError(f'{where}: {err}') from None
            if o['mullions'] is not None:
                cuts = sorted(self.left + number(v, where) for v in o['mullions'])
            else:
                if o['panes'] != int(o['panes']) or o['panes'] < 1:
                    raise HouseError(f'{where}: panes is a whole number from 1')
                cuts = [self.left + (self.right - self.left) * i / o['panes'] for i in range(1, int(o['panes']))]
            edges = [min(p[0] for p in self.inner)]
            for c in cuts:
                edges += [c - self.mullion / 2, c + self.mullion / 2]
            edges.append(max(p[0] for p in self.inner))
            if any(b - a <= 0 for a, b in zip(edges, edges[1:])):
                raise HouseError(f'{where}: panes are too narrow for the frame')
            self.panes = list(zip(edges[::2], edges[1::2]))
            self.bars = list(zip(edges[1::2], edges[2::2]))

    def samples(self, across=4, up=5):
        """Points on the glass as (along, z, area). The areas add up to the clear glass."""
        out = []
        for a, b in self.panes:
            for i in range(across):
                u = a + (b - a) * (i + .5) / across
                lo, hi = chord(self.inner, u)
                out += [(u, lo + (hi - lo) * (j + .5) / up, (b - a) * (hi - lo) / across / up) for j in range(up)]
        return np.array(out)


class Wall:
    def __init__(self, raw, where):
        w = fill(raw, WALL, where)
        self.id, self.material, self.construction, self.party = w['id'], w['material'], w['construction'], w['party']
        self.a = np.array(numbers(w['from'], 2, where + ' from'), float)
        self.b = np.array(numbers(w['to'], 2, where + ' to'), float)
        self.length = float(np.linalg.norm(self.b - self.a))
        self.thickness, self.base, self.top = number(w['thickness'], where), w['base'], w['top']
        if self.length < .01 or self.thickness <= 0:
            raise HouseError(f'{where}: length and thickness must be positive')
        self.along = (self.b - self.a) / self.length
        self.left = np.array([-self.along[1], self.along[0]])
        self.openings = [Opening(o, self, f'{where}, opening {o.get("id", i + 1) if isinstance(o, dict) else i + 1}')
                         for i, o in enumerate(w['openings'])]

    def point(self, u, z, across=0):
        """Position in the house of a point on the wall centreline, offset to the left of its direction."""
        p = self.a + self.along * u + self.left * across
        return (float(p[0]), float(p[1]), float(z))

    def height(self, u):
        return np.interp(u, [p[0] for p in self.profile], [p[1] for p in self.profile])


class House:
    def __init__(self, data, folder='.'):
        self.data = data
        self.folder = Path(folder)
        self.us = False  # Whether readers see feet. It changes no result.
        top = dict.fromkeys(LISTS, []) | dict(format=REQUIRED, name=REQUIRED, site=REQUIRED, notes='', glazing={},
                                              reflectance={}, materials={}, colours={}, constructions={}, insulation='good', heat={}, day=[8, 18])
        data = fill(data, top, 'House file')
        if data['format'] != FORMAT:
            raise HouseError(f'House file: format {data["format"]} is not supported, expected {FORMAT}')
        self.name, self.notes = data['name'], data['notes']
        self.site = fill(data['site'], SITE, 'site')
        for key, limit in (('latitude', 90), ('longitude', 180)):
            if abs(number(self.site[key], f'site {key}')) > limit:
                raise HouseError(f'site {key}: outside ±{limit}')
        self.heat = fill(data['heat'], HEAT, 'heat')
        numbers(self.heat['night'], 2, 'heat night')
        for key in ('heat_recovery', 'radiant_share', 'sun_on_furniture'):
            if not 0 <= self.heat[key] <= 1:
                raise HouseError(f'heat {key}: from 0 to 1')
        if self.heat['cool_to'] <= self.heat['heat_to']:
            raise HouseError('heat: cool_to must be above heat_to')
        self.day = numbers(data['day'], 2, 'day')
        if not 0 <= self.day[0] < self.day[1] <= 24:
            raise HouseError('day: give start and end hours, such as [8, 18]')
        self.reflectance = REFLECTANCE | data['reflectance']
        self.materials, self.constructions, self.insulation = data['materials'], data['constructions'], data['insulation']
        fabric.check(self)
        self.glazing = {k: fill(v, GLAZING, f'glazing {k}') for k, v in (GLASS | data['glazing']).items()}
        for name, g in self.glazing.items():
            if not (0 < g['vt'] <= 1 and 0 < g['g'] <= 1 and g['u'] > 0):
                raise HouseError(f'glazing {name}: check vt, g and u')
            # Panes of glass, from the U-value when not given. They set how much light is lost at a slant.
            g['layers'] = g['layers'] or (3 if g['u'] < 1 else 2 if g['u'] < 3.6 else 1)
        for name, v in self.reflectance.items():
            if not 0 <= number(v, f'reflectance {name}') < 1:
                raise HouseError(f'reflectance {name}: must be from 0 to below 1')

        def items(key):
            return [(r, f'{key} {r.get("id") or r.get("name") or i + 1}' if isinstance(r, dict) else f'{key} {i + 1}')
                    for i, r in enumerate(data[key])]
        self.rooms, self.surfaces, self.boxes, self.neighbours, self.trees, self.tubes, self.areas, self.screens, self.trials, self.views, self.sections = (
            [fill(r, LISTS[key], where) for r, where in items(key)]
            for key in ('rooms', 'surfaces', 'boxes', 'neighbours', 'trees', 'light_tubes', 'work_areas', 'screens', 'trials', 'views', 'sections'))
        # Plain blocks of building material are neighbours too, the short way to write one.
        plain = [b for b in self.boxes if b['material'] == 'building' and b['kind'] is None]
        self.boxes = [b for b in self.boxes if not any(b is p for p in plain)]
        for b in plain:
            (x, y, z), (X, Y, Z) = (numbers(b[k], 3, f'box {b["id"]}') for k in ('min', 'max'))
            if X <= x or Y <= y or Z <= z:
                raise HouseError(f'box {b["id"]}: max must be above min on every axis')
            self.neighbours.append(dict(NEIGHBOUR, id=b['id'], outline=[(x, y), (X, y), (X, Y), (x, Y)], height=Z - z, base=z))
        self.colours = data['colours']
        self.walls = [Wall(r, where) for r, where in items('walls')]
        self.openings = [o for w in self.walls for o in w.openings]
        self._check()
        for w in self.walls:
            self._profile(w)
        self._sides()
        self.sensors = self._sensors()
        self.envelope = fabric.envelope(self)

    # Checks

    def _check(self):
        if not self.rooms or not self.walls:
            raise HouseError('House file: at least one room and one wall are needed')
        for name, ids in (('rooms and work areas', [r['id'] for r in self.rooms + self.areas]), ('walls', [w.id for w in self.walls]),
                          ('openings', [o.id for o in self.openings])):
            twice = sorted({str(i) for i in ids if ids.count(i) > 1})
            if twice:
                raise HouseError(f'{name}: {", ".join(twice)} appears more than once')
        materials = [(w.id, w.material) for w in self.walls] + [(o.id, o.material) for o in self.openings]
        materials += [(s['id'], s['material']) for s in self.surfaces + self.boxes]
        for owner, m in materials:
            if m not in self.reflectance:
                raise HouseError(f'{owner}: no reflectance for {m}. Known: {", ".join(self.reflectance)}')
        for o in self.openings:
            if o.kind == 'window' and o.glazing not in self.glazing:
                raise HouseError(f'opening {o.id}: no glazing called {o.glazing}')
        for r in self.rooms:
            where = f'room {r["id"]}'
            r['outline'] = [tuple(numbers(p, 2, where)) for p in r['outline']]
            if crosses(r['outline']):
                raise HouseError(f'{where}: its outline crosses itself. List the corners in order around the room')
            if len(r['outline']) < 3 or abs(polygon_area(r['outline'])) < .01:
                raise HouseError(f'{where}: outline has no area')
            if r['open_to_roof'] == (r['height'] is not None):
                raise HouseError(f'{where}: give a height, or set open_to_roof to true')
            if r['height'] is not None and number(r['height'], where) <= 0:
                raise HouseError(f'{where}: height must be positive')
            r['area'] = abs(polygon_area(r['outline']))
            if r['finish'] not in (None, 'wood', 'tiles', 'stone'):
                raise HouseError(f'{where}: finish is wood, tiles or stone')
            if r['heat_to'] is not None:
                number(r['heat_to'], f'{where} heat_to')
        for r in self.rooms:
            if r['floor'] < self.site['ground_level'] - 1:
                raise HouseError(f'room {r["id"]}: its floor is {self.site["ground_level"] - r["floor"]:.1f} m below the ground. Basements are not covered yet, so leave the room out')
        for s in self.surfaces:
            where = f'surface {s["id"]}'
            pts = np.array([numbers(p, 3, where) for p in s['points']], float)
            if len(pts) < 3:
                raise HouseError(f'{where}: at least three points')
            normal = np.cross(pts, np.roll(pts, -1, 0)).sum(0)
            size = np.linalg.norm(normal)
            if size < 1e-9:
                raise HouseError(f'{where}: points have no area')
            s['normal'] = normal / size
            if np.abs((pts - pts[0]) @ s['normal']).max() > .005:
                raise HouseError(f'{where}: points are not on one plane')
            if s['roof'] and abs(s['normal'][2]) < .05:
                raise HouseError(f'{where}: a roof cannot be vertical')
            s['points'] = pts
        for b in self.boxes:
            lo, hi = (numbers(b[k], 3, f'box {b["id"]}') for k in ('min', 'max'))
            if any(h <= l for l, h in zip(lo, hi)):
                raise HouseError(f'box {b["id"]}: max must be above min on every axis')
            if b['kind'] is not None and b['kind'] not in KINDS:
                raise HouseError(f'box {b["id"]}: no furniture called {b["kind"]}. Known: {", ".join(KINDS)}')
            if b['faces'] not in (None, 'north', 'east', 'south', 'west'):
                raise HouseError(f'box {b["id"]}: faces north, east, south or west, with north along the Y axis')
            if b['hinge'] not in (None, 'left', 'right') or b['hinge'] and b['kind'] != 'fridge':
                raise HouseError(f'box {b["id"]}: hinge is left or right, as seen from in front, and only a fridge has one')
            if b['sink'] not in (None, 'left', 'right') or b['sink'] and b['kind'] != 'kitchen':
                raise HouseError(f'box {b["id"]}: sink is left or right, as seen from in front, and only a kitchen has one')
            if b['steps'] is not None and (b['kind'] != 'stairs' or not isinstance(b['steps'], int) or isinstance(b['steps'], bool) or not 2 <= b['steps'] <= 60):
                raise HouseError(f'box {b["id"]}: steps is how many times stairs go up, 2 or more, and only stairs have it')
        for n in self.neighbours:
            where = f'neighbour {n["id"]}'
            n['outline'] = [tuple(numbers(p, 2, where)) for p in n['outline']]
            if len(n['outline']) < 3 or crosses(n['outline']) or abs(polygon_area(n['outline'])) < .5:
                raise HouseError(f'{where}: list its corners in order around it, in metres')
            if polygon_area(n['outline']) < 0:
                n['outline'] = n['outline'][::-1]
            n['base'] = self.site['ground_level'] if n['base'] is None else number(n['base'], f'{where} base')
            if not 0 < number(n['height'], f'{where} height') < 400:
                raise HouseError(f'{where}: height is from its base to its top, in metres')
            if n['eaves'] is not None and (not 0 < number(n['eaves'], f'{where} eaves') <= n['height'] or len(n['outline']) != 4):
                raise HouseError(f'{where}: eaves are for a pitched roof over four corners, and lie below its height')
            for key in ('low', 'high'):
                n[key] = n['height'] if n[key] is None else number(n[key], f'{where} {key}')
            if not 0 < n['low'] <= n['height'] <= n['high']:
                raise HouseError(f'{where}: height lies between low and high')
        for name, c in self.colours.items():
            if not isinstance(c, str) or not re.fullmatch('#[0-9a-fA-F]{6}', c):
                raise HouseError(f'colours {name}: give a colour such as "#a0522d"')
        for v in self.views:
            for key in ('eye', 'target'):
                numbers(v[key], 3, f'view {v["name"]} {key}')
        for c in self.sections:
            if c['across'] not in ('x', 'y') or c['look'] not in (1, -1):
                raise HouseError('sections: across is x or y, look is 1 or -1')
            number(c['at'], 'sections at')
        for t in self.trees:
            numbers(t['centre'], 3, 'tree')
        for t in self.tubes:
            numbers(t['centre'], 3, f'light tube {t["id"]}')
        for a in self.areas:
            x, y, X, Y = numbers(a['rect'], 4, f'work area {a["id"]}')
            if X <= x or Y <= y:
                raise HouseError(f'work area {a["id"]}: rect is [west, south, east, north]')
        ids = {o.id for o in self.openings if o.kind == 'window'}
        for s in self.screens:
            missing = set(s['openings']) - ids
            if missing or not 0 <= number(s['cut'], f'screen {s["name"]}') <= 1:
                raise HouseError(f'screen {s["name"]}: check cut and window names {", ".join(sorted(missing))}')

    # Geometry worked out from the file

    def roof_over(self, x, y, above=-np.inf):
        """Height and index of the lowest roof over each plan point. Infinite and -1 where there is none."""
        best, which = np.full(np.shape(x), np.inf), np.full(np.shape(x), -1)
        for i, s in enumerate(self.surfaces):
            if not s['roof']:
                continue
            p, n = s['points'][0], s['normal']
            z = p[2] - ((x - p[0]) * n[0] + (y - p[1]) * n[1]) / n[2]
            lower = inside(s['points'][:, :2], x, y) & (z > above) & (z < best)
            best, which = np.where(lower, z, best), np.where(lower, i, which)
        return best, which

    def roof_height(self, x, y, above=-np.inf):
        return self.roof_over(x, y, above)[0]

    def _profile(self, w):
        """Top edge of a wall as (along, z), following the roof when asked."""
        where = f'wall {w.id}'
        if w.top == 'roof':
            marks = {0., w.length}
            for s in self.surfaces:
                if not s['roof']:
                    continue
                for a, b in zip(s['points'][:, :2], np.roll(s['points'][:, :2], -1, 0)):
                    m = np.array([w.along, a - b]).T
                    if abs(np.linalg.det(m)) > 1e-9:
                        t, k = np.linalg.solve(m, a - w.a)
                        if 0 < t < w.length and -1e-9 <= k <= 1 + 1e-9:
                            marks.add(float(t))
            marks = sorted(marks)
            marks = [m for i, m in enumerate(marks) if not i or m - marks[i - 1] > 1e-6]
            w.profile = []
            for a, b in zip(marks, marks[1:]):
                u = np.array([a + (b - a) * .25, a + (b - a) * .75])
                z = self.roof_height(w.a[0] + w.along[0] * u, w.a[1] + w.along[1] * u, w.base)
                if not np.isfinite(z).all():
                    raise HouseError(f'{where}: no roof above it between {a:.2f} and {b:.2f} m along')
                step = (z[1] - z[0]) / 2
                # Run slightly past the underside so that no light slips through the joint.
                w.profile += [(a, z[0] - step + .02), (b, z[1] + step + .02)]
        elif isinstance(w.top, (int, float)) and not isinstance(w.top, bool):
            w.profile = [(0., w.top), (w.length, w.top)]
        elif isinstance(w.top, list):
            w.profile = [tuple(numbers(p, 2, where + ' top')) for p in w.top]
            if any(b[0] < a[0] for a, b in zip(w.profile, w.profile[1:])) or abs(w.profile[0][0]) > .001 or abs(w.profile[-1][0] - w.length) > .001:
                raise HouseError(f'{where}: top must run from 0 to {w.length:.3f} m along the wall')
        else:
            raise HouseError(f'{where}: top is a height, a list of [along, height] or "roof"')
        if min(z for _, z in w.profile) < w.base:
            raise HouseError(f'{where}: top is below its base')
        for o in w.openings:
            if o.left < -1e-6 or o.right > w.length + 1e-6:
                raise HouseError(f'opening {o.id}: extends past the end of wall {w.id} ({w.length:.2f} m long)')
        w.solids = self._solids(w)

    def _solids(self, w):
        """Split a wall into solid pieces around its openings. Each is a quadrilateral in (along, z)."""
        ground = self.site['ground_level']
        base = ground - .02 if ground <= w.base <= ground + .5 else w.base
        marks = {u for u, _ in w.profile} | {u for o in w.openings for u, _ in o.outline} | {0., w.length}
        marks = sorted(min(w.length, max(0, m)) for m in marks)
        out = []
        for a, b in zip(marks, marks[1:]):
            if b - a < 1e-6:
                continue
            q, r = a + (b - a) * .25, a + (b - a) * .75

            def line(f):
                p, s = f(q), f(r)
                return p - (s - p) / 2, s + (s - p) / 2
            gaps = sorted((line(lambda u: chord(o.outline, u)[0]), line(lambda u: chord(o.outline, u)[1]), o.id)
                          for o in w.openings if o.left < q and o.right > r)
            low = (base, base)
            for bottom, top, name in gaps + [(line(w.height), None, 'top')]:
                if min(bottom[0] - low[0], bottom[1] - low[1]) < -1e-6:
                    if name == 'top':
                        raise HouseError(f'wall {w.id}: an opening rises above the wall near {a:.2f} m')
                    raise HouseError(f'opening {name}: overlaps another opening or the foot of wall {w.id}')
                if max(bottom[0] - low[0], bottom[1] - low[1]) > 1e-6:
                    out.append([(a, low[0]), (b, low[1]), (b, bottom[1]), (a, bottom[0])])
                low = top
        return out

    def room_at(self, x, y, z):
        """Index of the room at each point, or -1 outdoors."""
        x, y, z = np.broadcast_arrays(x, y, z)
        out = np.full(x.shape, -1)
        if not x.size:
            return out
        west, east, south, north = x.min(), x.max(), y.min(), y.max()
        for i, r in enumerate(self.rooms):
            xs, ys = zip(*r['outline'])
            if east < min(xs) or west > max(xs) or north < min(ys) or south > max(ys):
                continue
            top = self.roof_height(x, y, r['floor']) if r['open_to_roof'] else r['floor'] + r['height']
            out[inside(r['outline'], x, y) & (z >= r['floor']) & (z < top)] = i
        return out

    def _neighbours(self, w, u, z):
        """Rooms on the left and right of a wall, looking a little past each face."""
        found = []
        for side in (1, -1):
            room = np.full(np.shape(u), -1)
            for gap in (.02, .1, .2, .3):
                d = side * (w.thickness / 2 + gap)
                r = self.room_at(w.a[0] + w.along[0] * u + w.left[0] * d, w.a[1] + w.along[1] * u + w.left[1] * d, z)
                room = np.where(room < 0, r, room)
            found.append(room)
        return found

    def _sides(self):
        """Find which rooms each stretch of wall and each opening touches."""
        for w in self.walls:
            high = max(z for _, z in w.profile)
            n, m = math.ceil(w.length / .05), math.ceil((high - w.base) / .05)
            u, z = np.meshgrid((np.arange(n) + .5) * w.length / n, w.base + (np.arange(m) + .5) * (high - w.base) / m)
            cell = w.length / n * (high - w.base) / m
            solid = z < w.height(u)
            for o in w.openings:
                solid &= ~inside(o.outline, u, z)
            left, right = (i[solid] for i in self._neighbours(w, u, z))
            pairs, count = np.unique(np.c_[left, right], axis=0, return_counts=True)
            w.faces = {(int(a), int(b)): float(c * cell) for (a, b), c in zip(pairs, count) if max(a, b) >= 0}
            for o in w.openings:
                uc, zc = np.mean(o.outline, 0)
                a, b = (int(i[0]) for i in self._neighbours(w, np.array([uc]), np.array([zc])))
                o.sides = (a, b)
                o.rooms = [self.rooms[i]['id'] for i in (a, b) if i >= 0]
                o.exterior = (a < 0) != (b < 0)
                # The normal points out of the room.
                o.normal = np.append(-w.left if a >= 0 and b < 0 else w.left, 0.)
                if o.kind == 'window' and not o.rooms:
                    x, y, _ = w.point(uc, 0)
                    low = [r for r in self.rooms if r['height'] is not None and r['floor'] < zc and r['floor'] + r['height'] <= zc and edge_distance(np.array(r['outline'], float), np.array([x]), np.array([y]))[0] < w.thickness / 2 + .3]
                    if low:
                        raise HouseError(f'opening {o.id}: its middle is above the ceiling of {low[0]["id"]}, which is {low[0]["height"]:g} m high. Lower the opening or raise the ceiling')
                    raise HouseError(f'opening {o.id}: no room next to it. Check the room outlines and wall {w.id}')

    def _sensors(self):
        out = []

        def spread(lo, hi, margin, spacing):
            lo, hi = lo + margin, hi - margin
            return np.linspace(lo, hi, max(2, math.ceil((hi - lo) / spacing - 1e-9) + 1))
        for r in self.rooms:
            if not r['grid']:
                continue
            p = np.array(r['outline'])
            x, y = np.meshgrid(spread(p[:, 0].min(), p[:, 0].max(), r['margin'], r['spacing']),
                               spread(p[:, 1].min(), p[:, 1].max(), r['margin'], r['spacing']), indexing='ij')
            z = r['floor'] + r['grid_height']
            keep = inside(p, x, y) & (edge_distance(p, x, y) > r['margin'] - 1e-6)
            for b in self.boxes:
                (x0, y0, z0), (x1, y1, z1) = b['min'], b['max']
                keep &= ~((x > x0) & (x < x1) & (y > y0) & (y < y1) & (z > z0) & (z < z1))
            if not keep.any():
                raise HouseError(f'room {r["id"]}: too small or full for a light grid. Reduce margin or set grid to false')
            out += [(r['id'], float(a), float(b), z) for a, b in zip(x[keep], y[keep])]
        for a in self.areas:
            x0, y0, x1, y1 = a['rect']
            for x in spread(x0, x1, a['margin'], a['spacing']):
                for y in spread(y0, y1, a['margin'], a['spacing']):
                    if not any(l < x < r and b < y < t for l, b, r, t in a['skip']):
                        out.append((a['id'], float(x), float(y), a['height']))
        if not out:
            raise HouseError('House file: no light grids. Leave grid on for a room or add a work area')
        return out

    @property
    def goals(self):
        return {r['id']: r['goal_lx'] for r in self.rooms + self.areas}

    @property
    def windows(self):
        """Windows that let in sun."""
        return [o for o in self.openings if o.kind == 'window' and o.exterior]


from . import fabric  # noqa: E402  It builds on the names above.


def load(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as err:
        raise HouseError(f'{path.name}: not valid JSON at line {err.lineno}, {err.msg}') from None
    return House(data, path.parent)

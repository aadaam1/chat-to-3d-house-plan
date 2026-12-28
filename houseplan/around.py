"""What stands around the house: neighbours and trees, traced on a picture from above or given in metres.

Someone, usually an AI that can see the picture, writes down corners in pixels and clues about height. The code turns those
into metres, works out each height with a low and a high end, and says how much sun the neighbours take. Nothing is looked up
online, so the place never leaves the computer.
"""
import base64
import copy
import datetime
import html
import json
import math
import struct

import numpy as np

from .house import HouseError, crosses, inside, polygon_area
from .local import middle
from .scene import rotation
from .shade import DAYS, sun_hours

STOREY, PLINTH = (2.5, 2.9, 3.3), (0, .3, .6)  # floor to floor, and the step up from the ground, m
PITCH = (25, 35, 45)  # a pitched roof nobody has measured, degrees
LEAVES = [4, 5, 6, 7, 8, 9, 10]

START = dict(format=1, picture='', north=0, date=None, scale=None, known=None, house=None, plot=[], heights=[], buildings=[], trees=[], written=[])
SCALE = {'from': None, 'to': None, 'metres': None, 'what': ''}
KNOWN = {'from': None, 'to': None, 'height': None, 'what': ''}
HOUSE = dict(at=None, point=None)
BUILDING = dict(id=None, corners=None, outline=None, storeys=None, roof='flat', shadow=None, photo=None, height=None, how='', base=None)
PHOTO = dict(top=None, px=None, metres=None, what='')
LEVEL = dict(m=None, at=None, line=None)
TREE = dict(id='', at=None, point=None, across=None, height=None, how='', evergreen=False)


def around_file(path):
    return path.with_name(f'{path.stem} around.json')


def bad(text):
    raise HouseError(f'Around file: {text}')


def take(item, spec, where):
    if not isinstance(item, dict):
        bad(f'{where} should be an object')
    unknown = [k for k in item if k not in spec]
    if unknown:
        bad(f'{where} has unknown {", ".join(unknown)}. Accepted: {", ".join(spec)}')
    return {**copy.deepcopy(spec), **item}


def amounts(v, count, where):
    if not isinstance(v, (list, tuple)) or len(v) != count or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v):
        bad(f'{where} needs {count} numbers')
    return np.array(v, float)


def positive(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1e5:
        bad(f'{where} needs a number above 0')
    return float(v)


def line(v, where):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        bad(f'{where} is two points, [[x, y], [x, y]]')
    return amounts(v[0], 2, where), amounts(v[1], 2, where)


def read_around(path):
    file = around_file(path)
    try:
        data = take(json.loads(file.read_text(encoding='utf-8')), START, 'the file')
    except FileNotFoundError:
        raise HouseError(f'{file.name} does not exist yet. Start it with: houseplan around "{path}" --template') from None
    except json.JSONDecodeError as err:
        raise HouseError(f'{file.name}: not valid JSON at line {err.lineno}, {err.msg}') from None
    if data['format'] != 1:
        bad(f'format {data["format"]} is not known')
    return data


class Picture:
    """Turns pixels into metres on the ground, in house axes. Pixels count from the top left corner."""

    def __init__(self, data, house):
        s = take(data['scale'] or {}, SCALE, 'scale')
        if s['from'] is None:
            bad('scale is missing. Give two points of a known distance: {"from": [x, y], "to": [x, y], "metres": 20, "what": "the scale bar"}')
        long = float(np.linalg.norm(amounts(s['to'], 2, 'scale to') - amounts(s['from'], 2, 'scale from')))
        if long < 5:
            bad('scale: the two points are too close together to measure from')
        self.metre, self.doubt = positive(s['metres'], 'scale metres') / long, 2 / long
        a = math.radians(positive(data['north'], 'north') if data['north'] else 0)
        # Pixels run down the page. This turns them so that up means north.
        self.turn = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        self.back = rotation(house.site['bearing'])[:2, :2]
        self.zero, self.origin = np.zeros(2), np.zeros(2)
        h, plot = take(data['house'] or {}, HOUSE, 'house'), data['plot']
        self.placed = h['at'] is not None or bool(plot)
        if h['at'] is not None:
            self.zero = amounts(h['at'], 2, 'house at')
            self.origin = middle(house) if h['point'] is None else amounts(h['point'], 2, 'house point')
        elif plot:
            p = np.array([amounts(q, 2, 'plot') for q in plot])
            self.zero, self.origin = (p.min(0) + p.max(0)) / 2, middle(house)
        elif any(b.get('corners') for b in data['buildings']) or any(t.get('at') for t in data['trees']):
            bad('say where the house stands: "house": {"at": [x, y]} is the pixel in the middle of the house, or trace the plot')

    def compass(self, v):
        """A step in pixels as metres east and north."""
        return (np.asarray(v, float) * [1, -1] * self.metre) @ self.turn.T

    def place(self, p):
        return self.compass(np.asarray(p, float) - self.zero) @ self.back + self.origin

    def pixel(self, p):
        """From house axes back to the picture."""
        return ((np.asarray(p, float) - self.origin) @ self.back.T @ self.turn) / self.metre * [1, -1] + self.zero


def sun_height(latitude, date, bearing, slack=5.):
    """How high the sun stands when it shines from a compass bearing on a date, as (low, middle, high) in degrees. None when it never does."""
    lat, found = math.radians(latitude), []
    angle = np.radians(np.arange(-180, 180, .25))
    for shift in (0, -8, 8):
        n = date.timetuple().tm_yday + shift
        tilt = math.radians(-23.44) * math.cos(2 * math.pi * (n + 10) / 365)
        up = np.degrees(np.arcsin(np.clip(math.sin(lat) * math.sin(tilt) + math.cos(lat) * math.cos(tilt) * np.cos(angle), -1, 1)))
        way = np.degrees(np.arctan2(-math.cos(tilt) * np.sin(angle), math.cos(lat) * math.sin(tilt) - math.sin(lat) * math.cos(tilt) * np.cos(angle)))
        off = np.abs((way - bearing + 180) % 360 - 180)
        keep = (off < slack) & (up > 5)
        if keep.any():
            found.append((up[keep].min(), up[keep][off[keep].argmin()], up[keep].max()))
    return None if not found else (min(f[0] for f in found), found[0][1], max(f[2] for f in found))


def tall(b, p, data, picture, house):
    """Every clue about how tall a building is, as (low, best, high, how, rank) from the ground to its top."""
    where, clues = f'building {b["id"]}', []
    short = min(np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[3] - p[2]), np.linalg.norm(p[2] - p[1]) + np.linalg.norm(p[0] - p[3])) / 2 if len(p) == 4 else 0
    rise = [short / 2 * math.tan(math.radians(v)) for v in PITCH] if b['roof'] == 'gable' else [0, .3, .6]
    if b['height'] is not None:
        how = b['how'] or 'given'
        if isinstance(b['height'], (list, tuple)):
            lo, hi = sorted(amounts(b['height'], 2, f'{where} height'))
            clues.append((positive(float(lo), where), (lo + hi) / 2, hi, how, 0))
        else:
            v = positive(b['height'], f'{where} height')
            clues.append((v, v, v, how, 0))
    if b['shadow'] is not None:
        a, tip = line(b['shadow'], f'{where} shadow')
        if picture is None:
            bad(f'{where}: a shadow is measured on the picture, so give the scale too')
        long = float(np.linalg.norm(picture.compass(tip - a)))
        slack = max(2 * picture.metre, .04 * long)
        if data['known']:
            k = take(data['known'], KNOWN, 'known')
            other = float(np.linalg.norm(picture.compass(amounts(k['to'], 2, 'known to') - amounts(k['from'], 2, 'known from'))))
            if other <= 0:
                bad('known: its shadow has no length')
            each, off = positive(k['height'], 'known height') / other, min(.5, 2 * picture.metre / other + .03)
            clues.append(((long - slack) * each * (1 - off), long * each, (long + slack) * each * (1 + off), f'its shadow beside that of {k["what"] or "something of known height"}', 1))
        elif data['date']:
            try:
                date = datetime.date.fromisoformat(str(data['date']))
            except ValueError:
                bad('date is written as 2024-06-21')
            east, north = picture.compass(a - tip)
            sun = sun_height(house.site['latitude'], date, math.degrees(math.atan2(east, north)))
            if sun is None:
                bad(f'{where}: on {date} the sun never shines from where this shadow says. Check north, the date and which end is the tip')
            t = [math.tan(math.radians(v)) for v in sun]
            clues.append(((long - slack) * t[0], long * t[1], (long + slack) * t[2], f'its shadow on {date.day} {date:%B %Y}', 1))
        else:
            bad(f'{where}: a shadow needs the date of the picture, or the shadow of something of known height in it')
    if b['photo'] is not None:
        f = take(b['photo'], PHOTO, f'{where} photo')
        v = positive(f['top'], f'{where} photo top') / positive(f['px'], f'{where} photo px') * positive(f['metres'], f'{where} photo metres')
        clues.append((.87 * v, v, 1.15 * v, f'a photo, against {f["what"] or "something of known size"}', 1))
    if b['storeys'] is not None:
        n = positive(b['storeys'], f'{where} storeys')
        clues.append((*(q + n * s + r for q, s, r in zip(PLINTH, STOREY, rise)), f'{n:g} {"storey" if n == 1 else "storeys"}{" and a pitched roof" if b["roof"] == "gable" else ""}', 2))
    if not clues:
        bad(f'{where}: nothing says how tall it is. Give storeys, shadow, photo or height')
    return clues, rise[1]


def settle(clues):
    """The height as given, else the tighter of shadow and photo, else counted in storeys. Also a remark when another clue does not fit."""
    best = next((c for c in clues if c[4] == 0), None) or min(clues, key=lambda c: (c[4], (c[2] - c[0]) / c[1]))
    lo, v, hi, how, _ = best
    apart = [c for c in clues if c is not best and (c[0] > hi or c[2] < lo)]
    return max(.5, lo), max(.5, v), hi, how, '; '.join(f'{c[3]} would make it {c[0]:.1f} to {c[2]:.1f} m' for c in apart)


def trace(house, data):
    """Neighbours, trees and the plot in house axes, the notes to pass on, and the picture's scale."""
    named = [b for b in data['buildings'] if isinstance(b, dict)]
    pixels = any(b.get('corners') or b.get('shadow') for b in named) or any(isinstance(t, dict) and t.get('at') for t in data['trees']) or bool(data['plot'])
    picture = Picture(data, house) if pixels else None
    near, trees, notes, seen = [], [], [], set()
    for i, raw in enumerate(data['buildings']):
        b = take(raw, BUILDING, f'building {i + 1}')
        b['id'] = str(b['id'] or f'Neighbour {i + 1}')
        where = f'building {b["id"]}'
        if b['id'] in seen:
            bad(f'{where} appears twice')
        seen.add(b['id'])
        given = b['corners'] or b['outline']
        if not isinstance(given, list) or len(given) < 3:
            bad(f'{where}: give its corners in order, in pixels as corners or in metres from the house as outline')
        p = np.array([amounts(q, 2, where) for q in given])
        if b['corners']:
            p = picture.place(p)
        if crosses([tuple(q) for q in p]) or abs(polygon_area(p)) < 2:
            bad(f'{where}: its corners cross each other or have no area. List them in order around it')
        if b['roof'] not in ('flat', 'gable'):
            bad(f'{where}: roof is flat or gable')
        if b['roof'] == 'gable' and len(p) != 4:
            bad(f'{where}: a gable roof needs four corners. Trace an L as two buildings')
        if any(inside(p, *np.mean(r['outline'], 0)) for r in house.rooms):
            bad(f'{where} stands where the house is. Check "house" and the scale')
        clues, rise = tall(b, p, data, picture, house)
        low, height, high, how, apart = settle(clues)
        n = dict(id=b['id'], outline=[[round(float(v), 2) for v in q] for q in p], height=round(height, 1), low=round(min(low, height), 1), high=round(max(high, height), 1), how=how)
        if b['roof'] == 'gable':
            n['eaves'] = round(max(height * .45, min(height - rise, height * .9)), 1)
        if b['base'] is not None:
            n['base'] = float(amounts([b['base']], 1, f'{where} base')[0])
        if apart:
            notes.append(f'{b["id"]}: its clues disagree. From {how} it is {height:.1f} m, but {apart}. Check them')
        near.append(n)
    for i, raw in enumerate(data['trees']):
        t = take(raw, TREE, f'tree {i + 1}')
        if t['at'] is None and t['point'] is None:
            bad(f'tree {i + 1}: give at in pixels, or point in metres from the house')
        x, y = picture.place(amounts(t['at'], 2, f'tree {i + 1}')) if t['at'] is not None else amounts(t['point'], 2, f'tree {i + 1}')
        r = positive(t['across'], f'tree {i + 1} across') / 2 * (picture.metre if t['at'] is not None else 1)
        # A crown is drawn as a ball. Without a height it is taken to be a little taller than it is wide.
        height = positive(t['height'], f'tree {i + 1} height') if t['height'] is not None else max(3., 2.6 * r)
        trees.append(dict(centre=[round(float(x), 2), round(float(y), 2), round(house.site['ground_level'] + max(height - r, r), 2)], radius=round(r, 2), leaf_months=list(range(1, 13)) if t['evergreen'] else LEAVES))
        if t['height'] is None:
            notes.append(f'{t["id"] or f"Tree {i + 1}"}: no height given, so {height:.0f} m is assumed from its width')
    plot = [[round(float(v), 2) for v in picture.place(amounts(q, 2, 'plot'))] for q in data['plot']] if data['plot'] else []
    return near, trees, plot, notes, picture


def terrain(house, data):
    """Heights of the ground read off a map: single points, and contour lines with a point wherever they were traced."""
    if not data['heights']:
        return None
    picture, out = Picture(data, house), []
    if not picture.placed:
        bad('say where the house stands before you read heights: "house": {"at": [x, y]}, or trace the plot')
    for i, raw in enumerate(data['heights']):
        h = take(raw, LEVEL, f'height {i + 1}')
        if (h['at'] is None) == (h['line'] is None):
            bad(f'height {i + 1}: give at for a point, or line for a contour, in pixels')
        if h['line'] is not None and not isinstance(h['line'], list):
            bad(f'height {i + 1}: line is a list of points')
        z = float(amounts([h['m']], 1, f'height {i + 1} m')[0])
        out += [[*(round(float(v), 2) for v in picture.place(amounts(q, 2, f'height {i + 1}'))), z] for q in (h['line'] if h['at'] is None else [h['at']])]
    return dict(points=out, how=f'read off {data["picture"] or "a map"}')


def merged(house, data, near, trees):
    """The house file with these surroundings in it. What an earlier run wrote is replaced and everything else stays."""
    out = copy.deepcopy(house.data)
    names = {n['id'] for n in near}
    old = [w for w in data['written'] if isinstance(w, str)]
    was = [w for w in data['written'] if isinstance(w, list)]
    out['neighbours'] = [n for n in out.get('neighbours', []) if n['id'] not in names and n['id'] not in old] + near
    kept = [t for t in out.get('trees', []) if [*t['centre'], t['radius']] not in was]
    out['trees'] = kept + trees
    for k in ('neighbours', 'trees'):
        if not out[k]:
            out.pop(k)
    return out, [*(n['id'] for n in near), *([*t['centre'], t['radius']] for t in trees)]


def places(house):
    """Points that want sun: the middle of each larger window, just outside the glass, grouped by room, and the terraces."""
    out = {}
    for o in house.windows:
        if o.area > .6 and o.rooms:
            w = o.wall
            n = np.array(o.normal, float)
            p = np.array(w.point((o.left + o.right) / 2, sum(q[1] for q in o.outline) / len(o.outline)), float) + n * (w.thickness / 2 + .05)
            out.setdefault(o.rooms[0], []).append((p, o.area))
    for s in house.surfaces:
        p = np.asarray(s['points'], float)
        if not s['roof'] and np.ptp(p[:, 2]) < .05 and abs(s['normal'][2]) > .9:
            c = p[:, :2].mean(0)
            spots = [q for f in (0, .6) for q in (c + f * (p[:, :2] - c) if f else [c])]
            out.setdefault(s['id'], []).extend(((*q, p[0, 2] + .5), 1.) for q in spots if inside(p[:, :2], *q))
    return {k: v for k, v in out.items() if v}


def shadow_cost(house, more=True):
    """Hours of direct sun in each place on three clear days: without the neighbours, and with them at their low, likely and high heights."""
    at = places(house)
    if not at or not house.neighbours:
        return {}
    points = [p for v in at.values() for p, _ in v]

    def hours(near):
        h = copy.copy(house)
        h.neighbours = near
        found, out, i = sun_hours(h, points), {}, 0
        for name, v in at.items():
            w = np.array([a for _, a in v])
            out[name] = {day: float((found[day][i:i + len(v)] * w).sum() / w.sum()) for day in DAYS}
            i += len(v)
        return out

    def sized(n, key):
        k = n[key] / n['height']
        return dict(n, height=n[key], eaves=None if n['eaves'] is None else n['eaves'] * k)
    cases = dict(none=hours([]), likely=hours(house.neighbours))
    if any(n['low'] < n['high'] for n in house.neighbours):
        cases |= dict(low=hours([sized(n, 'low') for n in house.neighbours]), high=hours([sized(n, 'high') for n in house.neighbours]))
    out = {name: {day: {c: v[name][day] for c, v in cases.items()} for day in DAYS} for name in at}
    if more:
        # Which one is worth measuring: the hours that hang on its height alone.
        for n in house.neighbours:
            if n['low'] < n['high']:
                rest = [m for m in house.neighbours if m is not n]
                a, b = hours([*rest, sized(n, 'low')]), hours([*rest, sized(n, 'high')])
                n['matters'] = max(a[name][day] - b[name][day] for name in at for day in DAYS)
    return out


def tell(house, notes=()):
    """The result as text."""
    out = []
    for n in house.neighbours:
        far = min(float(np.linalg.norm(np.array(p) - q)) for r in house.rooms for p in r['outline'] for q in edge_points(n['outline']))
        spread = f' ({n["low"]:.1f} to {n["high"]:.1f})' if n['low'] < n['high'] else ''
        out.append(f'  {n["id"]}: {n["height"]:.1f} m tall{spread}, {far:.1f} m from the rooms' + (f', from {n["how"]}' if n['how'] else ''))
    cost = shadow_cost(house)
    if cost:
        out += ['', 'Direct sun on a clear day, hours without the neighbours > with them']
        for name, days in cost.items():
            parts = []
            for day, c in days.items():
                few, many = sorted((c.get('high', c['likely']), c.get('low', c['likely'])))
                parts.append(f'{day} {c["none"]:.1f} > {c["likely"]:.1f}' + (f' ({few:.1f} to {many:.1f})' if many - few > .15 else ''))
            out.append(f'  {name}: ' + ', '.join(parts))
        unsure = [n for n in house.neighbours if n.get('matters', 0) > .5]
        if any(n['low'] < n['high'] for n in house.neighbours):
            out += [''] + ([f'Worth a better height: {n["id"]}. Up to {n["matters"]:.1f} hours of sun in a day hang on it.' for n in sorted(unsure, key=lambda n: -n['matters'])] or ['The heights are good enough for this. No place gains or loses more than half an hour between low and high.'])
    out += [f'Note: {n}' for n in notes]
    out.append('Taken as flat ground. A slope, a hill or a far-off tower is not in it.')
    return '\n'.join(out)


def edge_points(outline):
    p = np.array(outline, float)
    return [a + (b - a) * t for a, b in zip(p, np.roll(p, -1, 0)) for t in np.linspace(0, 1, 9)]


def size_of(raw):
    """Width and height of a PNG or JPEG."""
    if raw[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png', *struct.unpack('>II', raw[16:24])
    if raw[:2] == b'\xff\xd8':
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xff:
                break
            mark, size = raw[i + 1], struct.unpack('>H', raw[i + 2:i + 4])[0]
            if 0xc0 <= mark <= 0xcf and mark not in (0xc4, 0xc8, 0xcc):
                high, wide = struct.unpack('>HH', raw[i + 5:i + 9])
                return 'jpeg', wide, high
            i += 2 + size
    raise HouseError('The picture has to be a PNG or a JPEG')


def overlay(house, data, near, trees, picture, folder):
    """What was traced, drawn over the picture again, so that a mistake in scale, direction or place can be seen."""
    e = html.escape
    file = folder / data['picture']
    if not data['picture'] or not file.is_file():
        return None
    raw = file.read_bytes()
    kind, wide, high = size_of(raw)
    u = max(wide, high) / 900

    def shape(points, stroke, fill='none', dash=''):
        q = [picture.pixel(p) for p in points]
        return f'<path d="M{"L".join(f"{x:.1f} {y:.1f}" for x, y in q)}Z" fill="{fill}" stroke="{stroke}" stroke-width="{2 * u:.1f}"{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>'

    def words(p, text, colour='#fff', size=13):
        return f'<text x="{p[0]:.1f}" y="{p[1]:.1f}" font-size="{size * u:.1f}" font-weight="700" fill="{colour}" stroke="#1c2a28" stroke-width="{3 * u:.1f}" paint-order="stroke" text-anchor="middle">{e(text)}</text>'
    out = [f'<image href="data:image/{kind};base64,{base64.b64encode(raw).decode()}" width="{wide}" height="{high}"/>']
    for r in house.rooms:
        out.append(shape(r['outline'], '#2f8f6b', '#2f8f6b88'))
    out.append(words(picture.pixel(middle(house)), 'the new house'))
    if data['plot']:
        out.append(f'<path d="M{"L".join(f"{x:.1f} {y:.1f}" for x, y in data["plot"])}Z" fill="none" stroke="#e4572e" stroke-width="{2 * u:.1f}" stroke-dasharray="{9 * u:.0f} {5 * u:.0f}"/>')
    for n, b in zip(near, data['buildings']):
        out.append(shape(n['outline'], '#ffb703', '#ffb70333'))
        if b.get('shadow'):
            (x, y), (X, Y) = b['shadow']
            out.append(f'<path d="M{x} {y}L{X} {Y}" stroke="#4cc9f0" stroke-width="{2.4 * u:.1f}"/><circle cx="{X}" cy="{Y}" r="{4 * u:.1f}" fill="#4cc9f0"/>')
        at = picture.pixel(np.mean(n['outline'], 0))
        out += [words(at, n['id']), words(at + [0, 15 * u], f'{n["height"]:.1f} m ({n["low"]:.1f} to {n["high"]:.1f})' if n['low'] < n['high'] else f'{n["height"]:.1f} m', size=11)]
    for t in trees:
        x, y = picture.pixel(t['centre'][:2])
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{t["radius"] / picture.metre:.1f}" fill="none" stroke="#b5e48c" stroke-width="{2 * u:.1f}"/>')
    s = data['scale']
    out.append(f'<path d="M{s["from"][0]} {s["from"][1]}L{s["to"][0]} {s["to"][1]}" stroke="#fff" stroke-width="{3 * u:.1f}"/>' + words((np.array(s['from'], float) + s['to']) / 2 - [0, 7 * u], f'{s["metres"]:g} m'))
    up = picture.turn.T @ np.array([0, 1.]) * [1, -1]
    a = np.array([wide - 46 * u, 50 * u])
    b = a + up * 30 * u
    out.append(f'<path d="M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" stroke="#fff" stroke-width="{3 * u:.1f}"/><circle cx="{b[0]:.1f}" cy="{b[1]:.1f}" r="{4 * u:.1f}" fill="#fff"/>' + words(a + [0, 20 * u], 'N'))
    return wide, high, f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide} {high}" width="{wide}" height="{high}" font-family="Arial,sans-serif">{"".join(out)}</svg>'

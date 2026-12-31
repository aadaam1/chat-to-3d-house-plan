"""The place a house is for: its plot, local rules and units, kept in a file of its own next to the house file.

Nothing here is needed to design. Leave it out, or skip it, and the house is judged by comfort alone.
"""
import datetime
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

from .ground import check_terrain, told as told_ground
from .house import HouseError, edge_distance, inside, polygon_area
from .rooms import use, width, within
from .scene import rotation
from .walk import walk
from .standards import READ, RULES, SETS, find
from .units import other

KINDS = ('law', 'guidance', 'rule of thumb')
SERVICE = 'https://re.jrc.ec.europa.eu/api/v5_3/tmy'
LIVED = ('living', 'bedroom', 'study', 'kitchen')


def blank():
    return dict(format=1, country='', region='', units='metric', skipped=False, based_on='', plot=None, terrain=None, rules={})


def bad(text):
    raise HouseError(f'Local file: {text}')


def check_local(local):
    """Raise a plain message when a local file cannot be used. Missing rules are fine."""
    if not isinstance(local, dict) or local.get('format') != 1:
        bad('expected format 1')
    unknown = [k for k in local if k not in blank() and k != 'notes']
    if unknown:
        bad(f'unknown {", ".join(unknown)}. Accepted: {", ".join(blank())}, notes')
    out = blank() | local
    if out['units'] not in ('metric', 'us'):
        bad('units is metric or us')
    for key in ('country', 'region', 'based_on'):
        if not isinstance(out[key], str):
            bad(f'{key} is text')
    if not isinstance(out['rules'], dict):
        bad('rules is a list of names with values')
    for key, r in out['rules'].items():
        if key not in RULES:
            bad(f'no rule called {key}. Known: {", ".join(RULES)}')
        if not isinstance(r, dict) or not isinstance(r.get('source', {}), dict):
            bad(f'{key}: give a value, a kind and a source')
        v = r.get('value')
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0):
            bad(f'{key}: value is a number above 0 in {RULES[key][1]}, or null when it is not known')
        if r.get('kind', 'law') not in KINDS:
            bad(f'{key}: kind is {", ".join(KINDS)}')
        url = r.get('source', {}).get('url') or ''
        if url and not re.match(r'https?://', str(url)):
            bad(f'{key}: a source link starts with https://')
    if out['plot'] is not None:
        p = out['plot'].get('outline') if isinstance(out['plot'], dict) else None
        if not isinstance(p, list) or len(p) < 3 or any(not isinstance(q, (list, tuple)) or len(q) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in q) for q in p):
            bad('plot outline is a list of three or more [x, y] corners in metres, on the same axes as the house')
        if abs(polygon_area(p)) < 1:
            bad('the plot outline has no area')
    if out['terrain'] is not None:
        check_terrain(out['terrain'])
    return out


def local_file(path):
    return path.with_name(f'{path.stem} local.json')


def read_local(path):
    """What is known about the place of a house file, or an empty start."""
    file = local_file(path)
    if not file.is_file():
        return blank()
    try:
        return check_local(json.loads(file.read_text(encoding='utf-8')))
    except json.JSONDecodeError as err:
        raise HouseError(f'{file.name} is not valid JSON at line {err.lineno}') from None


def write_local(path, local):
    check_local(local)
    local_file(path).write_text(json.dumps(local, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def apply_set(local, name):
    """Fill in a published set. Rules that were found or changed by hand stay."""
    if name not in SETS:
        raise HouseError(f'no set of rules called {name}. Known: {", ".join(SETS)}')
    own = {k: r for k, r in local['rules'].items() if not r.get('from_set')}
    local['rules'] = {k: dict(r, checked=READ, from_set=name) for k, r in SETS[name]['rules'].items()} | own
    local['based_on'], local['units'], local['skipped'] = name, SETS[name]['units'], False
    return local


def degrees(text, what='place'):
    """Latitude and longitude from text such as "52.1, -1.3"."""
    m = re.fullmatch(r'\s*(-?\d+(?:\.\d+)?)\s*°?\s*([NSns]?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*°?\s*([EWew]?)\s*', text)
    if not m:
        raise HouseError(f'{what}: write decimal degrees, latitude first, such as "52.1, -1.3"')
    lat, lon = float(m[1]) * (-1 if m[2] in ('S', 's') else 1), float(m[3]) * (-1 if m[4] in ('W', 'w') else 1)
    if abs(lat) > 90 or abs(lon) > 180:
        raise HouseError(f'{what}: latitude is within ±90 and longitude within ±180')
    return lat, lon


def middle(house):
    p = np.vstack([r['outline'] for r in house.rooms])
    return (p.min(0) + p.max(0)) / 2


def plot_from_corners(house, corners):
    """Plot corners in degrees as metres around the house, which is put in the middle. Returns the outline and the middle in degrees.

    Only the shape is kept in the local file, so the corners themselves are not stored.
    """
    p = np.array(corners, float)
    if len(p) < 3:
        raise HouseError('corners: give at least three')
    lat, lon = (p.min(0) + p.max(0)) / 2
    flat = np.c_[(p[:, 1] - lon) * 111320 * math.cos(math.radians(lat)), (p[:, 0] - lat) * 110574]
    if np.ptp(flat, 0).max() > 5000:
        raise HouseError('corners: they lie more than 5 km apart. Check for a typing mistake')
    turned = flat @ rotation(house.site['bearing'])[:2, :2] + middle(house)
    return [[round(float(v), 2) for v in q] for q in turned], (float(lat), float(lon))


def plot_from_size(house, text):
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*', text)
    if not m or min(float(m[1]), float(m[2])) <= 0:
        raise HouseError('plot: write width by depth in metres, such as 30x45')
    (x, y), w, d = middle(house), float(m[1]) / 2, float(m[2]) / 2
    return [[round(float(a), 2), round(float(b), 2)] for a, b in ((x - w, y - d), (x + w, y - d), (x + w, y + d), (x - w, y + d))]


def fetch_weather(house, out):
    """A typical year for the place from the European Commission's PVGIS service. Sends the position rounded to a tenth of a degree and nothing else."""
    ask = dict(lat=f'{house.site["latitude"]:.1f}', lon=f'{house.site["longitude"]:.1f}', outputformat='epw')
    call = urllib.request.Request(os.environ.get('HOUSEPLAN_PVGIS', SERVICE) + '?' + urllib.parse.urlencode(ask), headers={'User-Agent': 'houseplan-study'})
    try:
        with urllib.request.urlopen(call, timeout=60) as reply:
            text = reply.read(20_000_000)
    except urllib.error.HTTPError as err:
        said = err.read(600).decode('utf-8', 'replace')
        try:
            said = json.loads(said).get('message', said)
        except (ValueError, AttributeError):
            pass
        raise HouseError(f'The weather service said no ({err.code}): {said.strip()[:200]}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise HouseError(f'The weather service could not be reached: {getattr(err, "reason", err)}') from None
    if not text.startswith(b'LOCATION'):
        raise HouseError('The weather service sent something other than a weather file')
    out.write_bytes(text)
    return out


# Comparing the house with the rules

def heights(house, r):
    """Clear height over a grid of points in a room."""
    p = np.array(r['outline'], float)
    x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a, b, 42)[1:-1] for a, b in zip(p.min(0), p.max(0)))))
    keep = inside(r['outline'], x, y)
    if not r['open_to_roof']:
        return np.full(max(1, keep.sum()), float(r['height']))
    h = house.roof_height(x[keep], y[keep], r['floor']) - r['floor']
    return h[np.isfinite(h)]


def shown(v, unit, us=False):
    if unit == 'W/m²K':
        v, unit, digits = other(v, unit, us, 2)
        return f'{v:.{digits}f} {unit}'
    if unit == 'm':
        # Steps are set to the millimetre.
        return f'{v:.3f} m' if v < .5 and abs(v * 100 - round(v * 100)) > .05 else f'{v:.2f} m'
    return f'{v:.{2 if v < 2 else 1}f} m²' if unit == 'm²' else f'{v:.0f}{unit}' if abs(v - round(v)) < .05 else f'{v:.1f}{unit}'


def clear_opening(o):
    """Width, height and sill of the largest sash of a window, with its frame taken off."""
    z = [q[1] for q in o.inner]
    return max(b - a for a, b in o.panes) - .06, max(z) - min(z) - .06, min(z)


def compare(house, local):
    """Each rule with what was measured and where. Says nothing about whether a permit would be given."""
    rules = {k: r for k, r in local['rules'].items() if r.get('value') is not None}
    value = {k: r['value'] for k, r in rules.items()}
    found, uses = {}, [use(house, r) for r in house.rooms]

    def add(key, amount, where):
        found.setdefault(key, []).append((float(amount), where))
    ignore, share = value.get('slope_ignore', 0), value.get('slope_share', 50)
    lowest = min(r['floor'] for r in house.rooms)
    for r, kind in zip(house.rooms, uses):
        if not r['heated'] or kind == 'service' or min(np.ptp(np.array(r['outline']), 0)) < .7:
            continue
        h = heights(house, r)
        if len(h):
            counted = h[h >= ignore - 1e-6]
            # The height reached over the share of the floor that has to have it.
            tall = float(np.percentile(counted, 100 - share)) if len(counted) else float(h.max())
            sloping = np.ptp(h) > .05
            key = 'ceiling_other' if kind not in LIVED else 'ceiling_attic' if sloping and r['floor'] > lowest + 1.5 and 'ceiling_attic' in value else 'ceiling_living'
            add(key, tall, r['id'])
        # A desk nook that is open to the next room is part of that room.
        nook = kind == 'study' and (r['area'] < 6 or any(o.kind == 'open' and r['id'] in o.rooms for o in house.openings))
        if kind in ('living', 'bedroom', 'study') and not nook:
            counted = r['area'] * (float((h >= ignore - 1e-6).mean()) if len(h) else 1)
            add('room_area', counted, r['id'])
            if local['based_on'] != 'england' or kind == 'bedroom':
                add('room_width', width(r['outline']), r['id'])
            if kind == 'bedroom':
                beds = [b for b in house.boxes if b['kind'] == 'bed' and within(r, b)]
                double = any(min(b['max'][i] - b['min'][i] for i in (0, 1)) >= 1.3 for b in beds)
                add('double_bedroom' if double else 'single_bedroom', counted, r['id'])
        windows = [o for o in house.windows if r['id'] in o.rooms and o.exterior]
        if kind in LIVED:
            # Rooms that share their air also share their light.
            group = next(z['rooms'] for z in house.envelope['zones'] if house.rooms.index(r) in z['rooms'])
            names, floor = {house.rooms[i]['id'] for i in group}, sum(house.rooms[i]['area'] for i in group)
            add('window_share', 100 * sum(o.area for o in house.windows if o.exterior and names & set(o.rooms)) / floor, r['id'])
        if kind == 'bedroom' and any(k.startswith('escape') for k in value):
            sizes = [clear_opening(o) for o in windows if len(o.outline) == 4]
            fits = lambda s: s[0] >= value.get('escape_width', 0) - .005 and s[1] >= value.get('escape_height', 0) - .005 and s[2] - r['floor'] <= value.get('escape_sill', 9) + .005
            best = max(sizes, key=lambda s: (fits(s), s[0] * s[1]), default=(0, 0, r['floor']))
            for key, v in (('escape_area', best[0] * best[1]), ('escape_width', best[0]), ('escape_height', best[1]), ('escape_sill', best[2] - r['floor'])):
                add(key, v, r['id'])
        if kind == 'hall':
            add('hall_width', width(r['outline']), r['id'])
    o = walk(house)['entrance']
    if o and o.kind == 'door':
        add('entrance_door', o.right - o.left - .1, f'{o.id}, less 0.10 m for its frame')
    for b in house.boxes:
        if b['kind'] == 'stairs':
            x, y, z = (b['max'][i] - b['min'][i] for i in range(3))
            steps = b['steps'] or max(2, math.ceil(z / value.get('stair_rise', .19) - 1e-6))
            going = max(x, y) / (steps - 1)
            for key, v in (('stair_width', min(x, y)), ('stair_rise', z / steps), ('stair_going', going), ('stair_pitch', math.degrees(math.atan2(z / steps, going)))):
                add(key, v, f'{b["id"]}, as a straight flight of {steps} steps')
    plot = local['plot'] and np.array(local['plot']['outline'], float)
    if plot is not None and len(plot):
        for w in house.walls:
            if not any(min(pair) < 0 for pair in w.faces) or w.base > house.site['ground_level'] + 1.5:
                continue
            u = np.linspace(0, w.length, max(2, int(w.length / .25)))
            p = np.vstack([[w.point(a, 0, s * w.thickness / 2)[:2] for a in u] for s in (1, -1)])
            far = edge_distance(plot, p[:, 0], p[:, 1]) * np.where(inside(plot, p[:, 0], p[:, 1]), 1, -1)
            add('boundary', far.min(), w.id)
            add('boundary_windows' if any(o.exterior and o.kind != 'open' for o in w.openings) else 'boundary_blank', far.min(), w.id)
        ground = [r for r in house.rooms if r['floor'] < lowest + 1.5]
        built = sum(r['area'] for r in ground) + sum(w.length * w.thickness for w in house.walls if w.base < lowest + 1.5)
        add('built_share', 100 * built / abs(polygon_area(plot)), 'All buildings drawn')
    names = dict(wall='the outside walls', roof='the roof', floor='the ground floor', window='the windows', door='the outside doors')
    for f in house.envelope['surfaces']:
        if f['b'] in (-1, -2) and house.envelope['zones'][f['a']]['heated']:
            add(f'u_{f["part"]}', f['U'], names[f['part']] + (f', {f["name"]}' if f['name'] != f['part'] else ''))
    from .drawing import roof_top
    add('top', roof_top(house) - house.site['ground_level'], 'The highest roof')
    out = []
    for key, r in rules.items():
        if key in ('slope_share', 'slope_ignore'):
            continue
        label, unit, way, comfort = RULES[key]
        seen, v, sign, us = found.get(key, []), r['value'], 1 if way == 'least' else -1, getattr(house, 'us', False)
        row = dict(key=key, label=label, need=f'{"at least" if sign > 0 else "at most"} {shown(v, unit, us)}', comfort=shown(comfort, unit) if comfort else '', kind=r.get('kind', 'law'),
                   section=r.get('section', ''), notes=r.get('notes', ''), source=r.get('source', {}), checked=r.get('checked', ''))
        if not seen:
            why = 'No plot is drawn' if key.startswith(('boundary', 'built')) and plot is None else 'Nothing of this kind is drawn'
            out.append(dict(row, mark='note', found='', where=why, below=[]))
            continue
        slack = .005 if unit in ('m', 'W/m²K') else .05
        below = [(a, w) for a, w in seen if sign * (a - v) < -slack]
        worst = min(seen, key=lambda s: sign * s[0])
        # A part made one way is one thing to change, however many faces it has.
        others = len({w for _, w in below}) - 1
        out.append(dict(row, mark='poor' if below else 'good', found=shown(worst[0], unit, us), where=worst[1] + (f' and {others} more' if others > 0 else ''), below=[f'{w} {shown(a, unit, us)}' for a, w in below]))
    order = dict(poor=0, good=1, note=2)
    return sorted(out, key=lambda r: order[r['mark']])


def old(local, today=None):
    """Rules whose source was last looked at more than a year ago, or never."""
    today = today or datetime.date.today()
    out = []
    for key, r in local['rules'].items():
        try:
            if (today - datetime.date.fromisoformat(r.get('checked') or '1900-01-01')).days > 365:
                out.append(key)
        except ValueError:
            out.append(key)
    return out


def open_questions(house, local, prices):
    """What is still unknown about the place, as questions for whoever is designing. Empty when they chose to skip."""
    if local['skipped']:
        return []
    out = []
    if not local['country']:
        out.append(('country', 'Which country or region is the house for? A region is enough. It leads to rules, prices and money.'))
    if house.site['latitude'] == round(house.site['latitude']) and house.site['longitude'] == round(house.site['longitude']):
        out.append(('at', 'Where is the plot, in decimal degrees? One decimal is enough for sun and weather. It stays on this computer.'))
    if not local['plot']:
        out.append(('plot', 'How large is the plot? Width by depth, or its corners.'))
    if not local['rules']:
        out.append(('rules', 'Which building rules apply? Give a document or a link, choose a starting set, or do without.'))
    elif local['based_on'] in ('europe', 'us'):
        out.append(('rules', f'The rules are {SETS[local["based_on"]]["name"]}. Do you have the text for your own town or region?'))
    if not house.site['weather']:
        out.append(('weather', 'There is no weather file, so a year cannot be simulated yet.'))
    if not prices:
        out.append(('prices', 'There are no local prices yet.'))
    return out


def show(house, local, prices):
    """The place and the comparison as text for the terminal."""
    place = ', '.join(v for v in (local['region'], local['country']) if v)
    out = [f'{house.name}' + (f', for {place}' if place else ', no place given')]
    if local['plot']:
        out.append(f'Plot {abs(polygon_area(local["plot"]["outline"])):,.0f} m²')
    if local['terrain']:
        out += told_ground(house, local['terrain'], local['plot'] and local['plot']['outline'])
    if local['skipped']:
        out.append('Local rules are skipped, so rooms are judged by comfort alone.')
    rows = compare(house, local) if local['rules'] else []
    if rows:
        name = SETS[local['based_on']]['name'] if local['based_on'] in SETS else 'your own rules'
        out += ['', f'Compared with {name}']
        for r in rows:
            sign = dict(good='ok   ', poor='BELOW' if 'least' in r['need'] else 'ABOVE', note='open ')[r['mark']]
            out.append(f'  {sign} {r["label"]}: {r["need"]}' + (f', here {r["found"]} ({r["where"]})' if r['found'] else f'. {r["where"]}.'))
            if r['mark'] == 'poor':
                out.append(f'        {r["source"].get("name", "")}, {r["section"]}'.rstrip(', ') + (f'. {r["notes"]}' if r['notes'] else ''))
        if local['based_on'] in SETS:
            out.append(f'  {SETS[local["based_on"]]["note"]}')
        out.append('  This compares sizes only. It is not a permit check. Ask the local building office.')
    ask = open_questions(house, local, prices)
    if ask:
        out += ['', 'Still open. Answer any of these, or use --skip to design without them.'] + [f'  {text}' for _, text in ask] + ['Slope, local style, energy rules, connections and more are in "houseplan checklist".']
    return '\n'.join(out)

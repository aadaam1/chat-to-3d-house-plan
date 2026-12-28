"""What an architect counts before anything is priced or built: areas, volumes, the shape of the envelope, windows and doors, and rooms.

Everything here is read off the house file. Nothing is simulated.
"""
import csv
import math

import numpy as np

from .drawing import compass, tags
from .fabric import SEALED, construction
from .house import inside
from .model import buildings, finish, levels, make_up, roof_layers

CELL = .02  # m, the grid that outside areas are counted on


def footprint(house, z):
    """The area inside the outer faces of the walls just above a height, as x, y and a mask on a fine grid."""
    main = set(buildings(house)[0])
    rooms = [house.rooms[i] for i in main if house.rooms[i]['floor'] - .01 <= z < house.rooms[i]['floor'] + (house.rooms[i]['height'] or 2.2)]
    if not rooms:
        return None
    walls = [w for w in house.walls if w.base <= z + .3 and max(h for _, h in w.profile) > z + .3 and any(house.rooms[i] in rooms for pair in w.faces for i in pair if i >= 0)]
    boxes = [np.array([w.point(u, 0, s * w.thickness / 2)[:2] for u, s in ((0, -1), (w.length, -1), (w.length, 1), (0, 1))]) for w in walls]
    pts = np.vstack([*boxes, *(np.array(r['outline'], float) for r in rooms)])
    low, high = pts.min(0), pts.max(0)
    x, y = np.meshgrid(*(np.arange(a + CELL / 2, b, CELL) for a, b in zip(low, high)), indexing='ij')
    hit = np.zeros(x.shape, bool)
    from .model import joints
    corners = [np.array(p, float) for v, w, p, base, top in joints(house) if base <= z + .3 < top and v in walls and w in walls]
    for p in [*boxes, *corners, *(np.array(r['outline'], float) for r in rooms)]:
        # Only the cells near a shape are tested.
        a, b = np.maximum(0, ((p.min(0) - low) / CELL).astype(int) - 1), ((p.max(0) - low) / CELL).astype(int) + 2
        part = np.s_[a[0]:b[0], a[1]:b[1]]
        hit[part] |= inside(p, x[part], y[part])
    return x, y, hit


def areas(house):
    """Floor areas, volumes and the shape of the heated envelope."""
    main = set(buildings(house)[0])
    net = sum(house.rooms[i]['area'] for i in main)
    storeys = [(z, footprint(house, z + .7)) for z, own in levels(house) if any(i in main for i in own)]
    storeys = [(z, f) for z, f in storeys if f]
    gross = sum(f[2].sum() * CELL ** 2 for _, f in storeys)
    # From the underside of the lowest floor to the top of the roof, over the outline of each storey.
    built = 0.
    for k, (z, (x, y, hit)) in enumerate(storeys):
        x, y = x[hit][::4], y[hit][::4]
        r = next(house.rooms[i] for i in main if abs(house.rooms[i]['floor'] - z) < .4)
        low = z - (sum(d for _, d, *_ in construction(house, r['floor_construction'] or 'floor', 'floor')['layers']) if not k else 0)
        under, which = house.roof_over(x, y, z)
        thick = np.array([sum(d for _, d in roof_layers(house, s)) / abs(s['normal'][2]) if s['roof'] else 0 for s in house.surfaces] + [0.])[which]
        top = np.where(np.isfinite(under), under + thick, z + max((q['height'] or 2.5) for i, q in enumerate(house.rooms) if i in main))
        if k + 1 < len(storeys):
            # Under the next storey this one stops at its floor.
            nx, ny, nhit = storeys[k + 1][1]
            i, j = ((x - nx[0, 0]) / CELL).round().astype(int), ((y - ny[0, 0]) / CELL).round().astype(int)
            ok = (i >= 0) & (j >= 0) & (i < nhit.shape[0]) & (j < nhit.shape[1])
            above = np.zeros(len(x), bool)
            above[ok] = nhit[i[ok], j[ok]]
            top = np.where(above, storeys[k + 1][0], top)
        built += float((top - low).sum()) * CELL ** 2 * 4
    zones = house.envelope['zones']
    outer = [s for s in house.envelope['surfaces'] if s['b'] < 0 and s['b'] != SEALED and zones[s['a']]['heated']]
    skin = sum(s['area'] for s in outer)
    glass = sum(s['area'] for s in outer if s['part'] == 'window')
    upright = sum(s['area'] for s in outer if s['part'] in ('wall', 'window', 'door'))
    air = sum(z['volume_m3'] for z in zones if z['heated'])
    warm = sum(z['floor_m2'] for z in zones if z['heated'])
    return dict(net=net, gross=gross, footprint=storeys[0][1][2].sum() * CELL ** 2 if storeys else 0., walls=gross - net, built=built, air=air, skin=skin, glass=glass,
                compact=skin / air if air else 0., mean_U=sum(s['area'] * s['U'] for s in outer) / skin if skin else 0., glazed=glass / upright if upright else 0.,
                window_floor=glass / warm if warm else 0., use=net / gross if gross else 0.)


def openings(house, gains=None):
    """Every window and door with its number, size and place, in the order of their numbers."""
    names, out = tags(house), []
    for o in sorted((o for o in house.openings if o.id in names), key=lambda o: (names[o.id][0] != 'W', int(names[o.id][1:]))):
        z = [q[1] for q in o.outline]
        floor = min((house.rooms[i]['floor'] for i in o.sides if i >= 0), key=lambda f: abs(f - min(z)))
        glass = float(sum(a for *_, a in o.samples())) if o.kind == 'window' else 0.
        out.append(dict(tag=names[o.id], id=o.id, kind=o.kind, rooms=list(o.rooms), exterior=o.exterior, faces=compass(house, o.normal[:2]) if o.exterior else '', width=o.right - o.left, height=max(z) - min(z),
                        sill=min(z) - floor, head=max(z) - floor, area=o.area, glass=glass, panes=len(o.panes), opens=o.opens, glazing=o.glazing if o.kind == 'window' else '',
                        U=house.glazing[o.glazing]['u'] if o.kind == 'window' else next((s['U'] for s in house.envelope['surfaces'] if s['part'] == 'door' and s['b'] < 0), None) if o.exterior else None,
                        wall=o.wall.id, sun=(gains or {}).get(o.id), opening=o))
    return out


def picture(house, q, scale=50):
    """One window or door seen from outside, to scale."""
    from .drawing import BLUE, EDGE, INK, MID, OAK, Paper
    o, k = q['opening'], 1000 / scale
    # Seen from outside, a wall runs the other way when its outer face is on its left.
    side = make_up(house, o.wall)[1] or 1
    turn = -1 if side > 0 else 1
    ring = [((u - (o.left + o.right) / 2) * turn, z) for u, z in o.outline]
    low = q['opening'].outline
    floor = min(z for _, z in low) - q['sill']
    paper = Paper((-q['width'] / 2 - 2 / k, floor - 1.5 / k), (q['width'] / 2 + 2 / k, max(z for _, z in ring) + 2 / k), scale)
    paper.line((-q['width'] / 2 - 2 / k, floor), (q['width'] / 2 + 2 / k, floor), MID, .18)
    flip = lambda pts: [((u - (o.left + o.right) / 2) * turn, z) for u, z in pts]
    if o.kind == 'window':
        paper.area(ring, OAK, INK, .3)
        paper.area(flip(o.inner), '#d4e5e5', BLUE, .15)
        for a, b in o.bars:
            zs = [z for _, z in o.inner]
            paper.area(flip([(a, min(zs)), (b, min(zs)), (b, max(zs)), (a, max(zs))]), OAK, EDGE, .12)
    else:
        paper.area(ring, '#7f9c88' if o.exterior else '#f3ecdf', INK, .3)
        u, z = q['width'] / 2 - .1, floor + 1.05
        paper.line((u - .1, z), (u, z), INK, .5)
    return paper.svg(f'{q["tag"]}, {q["id"]}')


def rooms(house):
    """Every room with its size, finish and glass."""
    out = []
    for i, r in enumerate(house.rooms):
        p = np.array(r['outline'], float)
        size = np.ptp(p, 0)
        plain = len(p) == 4 and abs(size[0] * size[1] - r['area']) < .01
        own = [o for o in house.windows if r['id'] in o.rooms]
        glass = sum(o.area for o in own)
        around = float(np.linalg.norm(np.roll(p, -1, 0) - p, axis=1).sum())
        out.append(dict(id=r['id'], floor=r['floor'], area=r['area'], width=float(size[0]) if plain else None, depth=float(size[1]) if plain else None, around=around,
                        height=None if r['open_to_roof'] else r['height'], finish=finish(house, r), glass=glass, share=glass / r['area'], heated=r['heated']))
    return out


def spans(house, count=6):
    """The clear widths a structural engineer will ask about first: between bearing lines, and over openings. Measured, not checked."""
    from .rooms import width
    out = [(width(r['outline']), f'Roof or floor over {r["id"]}, the shorter way') for r in house.rooms]
    for o in house.openings:
        out.append((o.right - o.left, f'Opening {o.id} in {o.wall.id}'))
    return sorted(out, reverse=True)[:count]


def tables(house, gains=None):
    """The schedules as {name: rows}, for spreadsheets."""
    n = lambda v, d=2: '' if v is None else round(float(v), d)
    a = areas(house)
    return {
        'windows and doors': [['Number', 'Name', 'Kind', 'Rooms', 'Faces', 'Width m', 'Height m', 'Sill above floor m', 'Head above floor m', 'Opening m²', 'Glass m²', 'Panes', 'Part that opens %', 'Glazing', 'U W/m²K', 'Wall', *(['Sun kWh a year'] if gains else [])]]
        + [[q['tag'], q['id'], q['kind'], ', '.join(q['rooms']), q['faces'], n(q['width']), n(q['height']), n(q['sill']), n(q['head']), n(q['area']), n(q['glass']) if q['kind'] == 'window' else '', q['panes'] or '',
            '' if q['opens'] is None else round(100 * q['opens']), q['glazing'], n(q['U']), q['wall'], *([n(q['sun'], 0)] if gains else [])] for q in openings(house, gains)],
        'rooms': [['Room', 'Floor level m', 'Area m²', 'Width m', 'Depth m', 'Walls around m', 'Ceiling m', 'Floor finish', 'Windows m²', 'Windows as share of floor %', 'Heated']]
        + [[r['id'], n(r['floor']), n(r['area']), n(r['width']), n(r['depth']), n(r['around']), 'to the roof' if r['height'] is None else n(r['height']), r['finish'], n(r['glass']), round(100 * r['share']), 'yes' if r['heated'] else 'no'] for r in rooms(house)],
        'areas': [['What', 'Value', 'Unit', 'How it is counted'], *([label, n(a[k] * (100 if unit == '%' else 1), d), unit, how] for k, label, unit, d, how in AREAS)]}


AREAS = [
    ('net', 'Floor inside the walls', 'm²', 0, 'All rooms of the main building, wall to wall'),
    ('gross', 'Floor with walls', 'm²', 0, 'To the outer faces of the outside walls, all storeys'),
    ('footprint', 'Ground covered by the house', 'm²', 0, 'The lowest storey to the outer faces of its walls, without eaves and terraces'),
    ('walls', 'Taken by walls', 'm²', 0, 'The difference between the first two'),
    ('use', 'Floor you can use, of the floor with walls', '%', 0, 'Thick walls and many small rooms lower it'),
    ('built', 'Built volume', 'm³', 0, 'From the underside of the ground floor to the top of the roof'),
    ('air', 'Heated air', 'm³', 0, 'Inside faces, heated rooms only'),
    ('skin', 'Outer surface of the heated part', 'm²', 0, 'Inside faces of walls, roof, floor, windows and doors'),
    ('compact', 'Outer surface against heated air', 'm²/m³', 2, 'Lower is more compact. It loses less heat and costs less to build'),
    ('mean_U', 'Mean U-value of that surface', 'W/m²K', 2, 'Weighted by area, without junctions'),
    ('glazed', 'Windows, of the outside walls', '%', 0, 'Whole openings, frames included'),
    ('window_floor', 'Windows, of the heated floor', '%', 0, 'Whole openings, frames included')]


def write_tables(house, folder, gains=None):
    made = []
    for name, rows in tables(house, gains).items():
        path = folder / f'{name}.csv'
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            csv.writer(f).writerows(rows)
        made.append(path)
    return made


def step_free(house, walked):
    """How far the plan already works without steps and with a wheelchair or a pram, as checks. Rules of thumb, not a standard."""
    from .rooms import GOOD, SO, m, use
    out = []
    say = lambda mark, text: out.append(dict(mark=mark, text=text, topic='Step-free'))
    entry, floors = walked['entrance'], walked['floors']
    if entry is None or not floors:
        return out
    inner = next((house.rooms[i]['floor'] for i in entry.sides if i >= 0), 0.)
    rise = max(inner, min(z for _, z in entry.outline)) - house.site['ground_level']
    say(GOOD if rise <= .021 else SO, 'The front door is level with the ground.' if rise <= .021 else f'{entry.id} is {m(rise)} above the ground. A ramp at 1 in 20 would be {rise * 20:.1f} m long, or raise the path to meet the door.')
    ground = {house.rooms[i]['id'] for i in floors[0].members}
    doors = [o for o in house.openings if o.kind == 'door' and set(o.rooms) & ground]
    if doors:
        least = min(doors, key=lambda o: o.right - o.left)
        size = least.right - least.left
        say(GOOD if size >= .9 - 1e-6 else SO, f'The narrowest door is {least.id}, an opening of {m(size)}.' + ('' if size >= .9 - 1e-6 else ' Frames and the open leaf take about 0.10 m, and a wheelchair needs 0.80 m clear.'))
    # The widest circle of free floor in each room that has to work for someone in a wheelchair.
    uses = {i: use(house, house.rooms[i]) for i in floors[0].members}
    turn = {}
    for i, kind in uses.items():
        if kind in ('hall', 'bath', 'toilet', 'bedroom', 'living', 'kitchen') and house.rooms[i]['heated']:
            own = np.where(floors[0].room == i, floors[0].clear, 0)
            turn[i] = 2 * float(own.max())
    roomy, small = ([i for i, v in turn.items() if (v >= 1.48) is ok] for ok in (True, False))
    if roomy:
        say(GOOD, f'A wheelchair can turn, with a circle of 1.50 m, in {listed([house.rooms[i]["id"] for i in roomy])}.')
    if small:
        say(SO, 'Turning a wheelchair takes a free circle of 1.50 m, or 1.20 m for a small one. Less than 1.50 m: ' + ', '.join(f'{house.rooms[i]["id"]} {round(turn[i] * 20) / 20:.2f} m' for i in small) + '.')
    kinds = set(uses.values())
    missing = [t for k, t in ((('bedroom',), 'a bedroom'), (('bath',), 'a bathroom')) if not kinds & set(k)]
    if len(floors) > 1:
        say(SO if missing else GOOD, f'The ground floor has no {" and no ".join(t[2:] for t in missing)}, so living on one floor would not work.' if missing else 'The ground floor has a bedroom and a bathroom, so one can live on it alone.')
    return out


def listed(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]

"""Changes to a house file. Each keeps the parts that belong together joined, and each returns a new file."""
import copy
import json
import math

import numpy as np

from .fabric import construction
from .furniture import HANGS, KINDS, front
from .house import House, HouseError, inside, polygon_area

NEAR = .06


def number_from(value, what):
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise HouseError(f'{what}: enter a number') from None
    if not math.isfinite(out):
        raise HouseError(f'{what}: enter a number')
    return out


def tidy(v):
    """Millimetres are fine enough, and keep the file readable."""
    v = round(float(v), 3)
    return int(v) if v == int(v) else v


KEPT = {}


def house_of(data):
    """The house of a file, kept for a while because a drag asks for the same one many times."""
    key = json.dumps(data, sort_keys=True)
    if key not in KEPT:
        house = House(copy.deepcopy(data))
        while len(KEPT) > 7:
            KEPT.pop(next(iter(KEPT)), None)
        KEPT[key] = house
    return KEPT.get(key) or House(data)


def find(data, kind, name):
    pools = dict(room=data.get('rooms', []), wall=data.get('walls', []), box=data.get('boxes', []), opening=[o for w in data.get('walls', []) for o in w.get('openings', [])])
    for item in pools[kind]:
        if item['id'] == name:
            return item
    raise HouseError(f'There is no {kind} called {name}')


def fresh_name(data, base):
    used = {i['id'] for k in ('rooms', 'walls', 'boxes', 'work_areas') for i in data.get(k, [])} | {o['id'] for w in data['walls'] for o in w.get('openings', [])}
    if base not in used:
        return base
    n = 2
    while f'{base} {n}' in used:
        n += 1
    return f'{base} {n}'


def crosses(outline):
    """Whether an outline runs over itself."""
    p = [np.array(q, float) for q in outline]
    n = len(p)

    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            a, b, c, d = p[i], p[(i + 1) % n], p[j], p[(j + 1) % n]
            if side(a, b, c) * side(a, b, d) < -1e-9 and side(c, d, a) * side(c, d, b) < -1e-9:
                return True
    return False


def clean(points):
    """Drop repeated points and points along a straight run."""
    p = [np.array(q, float) for q in points]
    changed = True
    while changed and len(p) > 3:
        changed = False
        for i in range(len(p)):
            a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]
            if np.linalg.norm(b - a) < 1e-4 or abs((b - a)[0] * (c - b)[1] - (b - a)[1] * (c - b)[0]) < 1e-6 and (b - a) @ (c - b) >= 0:
                del p[i]
                changed = True
                break
    return p


def push_edges(outline, move, shift):
    """Move the chosen edges of an outline by a vector and stretch their neighbours to match. move says yes or no for each edge."""
    p, n, out = [np.array(q, float)[:2] for q in outline], len(outline), []
    for i in range(n):
        before, after = move[i - 1], move[i]
        d, e = p[i] - p[i - 1], p[(i + 1) % n] - p[i]
        if not before and not after:
            out.append(p[i])
        elif abs(d[0] * e[1] - d[1] * e[0]) < 1e-3 * np.linalg.norm(d) * np.linalg.norm(e):
            # Two stretches of one straight side. When only one moves, a step appears between them.
            out += [p[i] + shift] if before and after else [p[i] + shift, p[i]] if before else [p[i], p[i] + shift]
        else:
            a, b = p[i - 1] + (shift if before else 0), p[i] + (shift if after else 0)
            t = np.linalg.solve(np.array([d, -e]).T, b - a)[0]
            out.append(a + d * t)
    return out


def split_edges(outline, marks):
    """Add points where the edges of an outline cross the given (origin, direction) cut lines."""
    out = []
    p = [np.array(q, float) for q in outline]
    for a, b in zip(p, p[1:] + p[:1]):
        out.append(a)
        length = np.linalg.norm((b - a)[:2])
        cuts = []
        for origin, along in marks:
            s, t = (a[:2] - origin) @ along, (b[:2] - origin) @ along
            if (s > 0) != (t > 0) and abs(s) > .3 and abs(t) > .3 and length > 0:
                cuts.append(s / (s - t))
        out += [a + (b - a) * c for c in sorted(cuts)]
    return out


def move_wall(data, name, distance):
    """Move a wall sideways, to the left of its direction. Rooms, the walls it meets, paving, roof edges and furniture against it follow."""
    house = house_of(data)
    data = copy.deepcopy(data)
    w = next((w for w in house.walls if w.id == name), None)
    if w is None:
        raise HouseError(f'There is no wall called {name}')
    d = number_from(distance, 'Distance')
    if abs(d) < 5e-4:
        return data
    shift, half = w.left * d, w.thickness / 2
    outer = sum(a for (l, r), a in w.faces.items() if min(l, r) < 0) > sum(a for (l, r), a in w.faces.items() if min(l, r) >= 0)
    outward = 0
    if outer:
        outward = 1 if sum(a for (l, _), a in w.faces.items() if l < 0) > sum(a for (_, r), a in w.faces.items() if r < 0) else -1

    def local(p):
        q = np.asarray(p, float)[:2] - w.a
        return float(q @ w.along), float(q @ w.left)

    wall_low, wall_high = w.base, max(z for _, z in w.profile)

    def beside(low, high):
        """Whether something between these heights stands on the same storey as part of the wall."""
        return min(high, wall_high) - max(low, wall_low) > .5

    # A room side longer than the wall gets a step at the wall's end, on the face of the wall it meets there.
    marks = {}
    for grows in (False, True):
        marks[grows] = []
        for u, sign in ((0., 1), (w.length, -1)):
            meets = [v.thickness / 2 for v in house.walls if v is not w and beside(v.base, max(z for _, z in v.profile)) and abs(v.along @ w.along) < .3
                     and abs((w.a + w.along * u - v.a) @ v.left) < v.thickness / 2 + NEAR and -NEAR - half < (w.a + w.along * u - v.a) @ v.along < v.length + half + NEAR]
            marks[grows].append((w.a + w.along * (u + sign * (max(meets, default=0) if grows else -max(meets, default=0))), w.along))

    for r, raw in zip(house.rooms, data['rooms']):
        if not beside(r['floor'], r['floor'] + (r['height'] or 9)):
            continue
        p = np.array(r['outline'], float)
        turn = np.sign(polygon_area(p))
        side = 0
        for a, b in zip(p, np.roll(p, -1, 0)):
            (ua, sa), (ub, sb) = local(a), local(b)
            over = min(max(ua, ub), w.length) - max(min(ua, ub), 0)
            if over > .05 and abs(sa - sb) < .01 and abs(abs(sa) - half) < NEAR:
                side = 1 if sa > 0 else -1
        if not side:
            continue
        # The room lies to one side of the wall. It grows when the wall moves away from it.
        points = split_edges(p, marks[side * d < 0])
        move = []
        for a, b in zip(points, points[1:] + points[:1]):
            (ua, sa), (ub, sb) = local(a), local(b)
            middle = (ua + ub) / 2
            move.append(abs(sa - sb) < .01 and abs(sa - side * half) < NEAR and -half - .35 < middle < w.length + half + .35 and abs(ua - ub) > 1e-3)
        out = clean(push_edges(points, move, shift))
        if np.sign(polygon_area(out)) != turn or abs(polygon_area(out)) < .5 or crosses(out):
            raise HouseError(f'That leaves no space for {r["id"]}')
        raw['outline'] = [[tidy(v) for v in q] for q in out]

    for v, raw in zip(house.walls, data['walls']):
        ends = [v.a.copy(), v.b.copy()]
        if v is w:
            for i, u in ((0, 0.), (1, w.length)):
                # Slide along a slanted wall that this one meets, or straight across otherwise.
                step = shift
                for o in house.walls:
                    if o is w or abs(o.along @ w.left) < .2:
                        continue
                    q = ends[i] - o.a
                    if abs(q @ o.left) < o.thickness / 2 + NEAR and -half - NEAR < q @ o.along < o.length + half + NEAR:
                        step = o.along * d / (o.along @ w.left)
                ends[i] = ends[i] + step
        elif abs(v.along @ w.left) > .2 and beside(v.base, max(z for _, z in v.profile)):
            for i in (0, 1):
                u, s = local(ends[i])
                if abs(s) <= half + NEAR and -v.thickness / 2 - half - NEAR < u < w.length + v.thickness / 2 + half + NEAR:
                    ends[i] = ends[i] + v.along * d / (v.along @ w.left)
        if (ends[1] - ends[0]) @ v.along < .1:
            raise HouseError(f'That leaves no length for wall {v.id}')
        start = float((ends[0] - v.a) @ v.along)
        length = float(np.linalg.norm(ends[1] - ends[0]))
        raw['from'], raw['to'] = [tidy(x) for x in ends[0]], [tidy(x) for x in ends[1]]
        for o in raw.get('openings', []):
            if o.get('outline'):
                o['outline'] = [[tidy(u - start), z] for u, z in o['outline']]
            else:
                # In a shorter wall an opening slides along, and shrinks when it must.
                o['width'] = tidy(min(o['width'], max(.3, length - .2)))
                o['at'] = tidy(min(max(o['at'] - start, o['width'] / 2 + .05), length - o['width'] / 2 - .05) if length < v.length else o['at'] - start)
        if isinstance(raw['top'], list):
            raw['top'] = [[tidy(min(length, max(0, u - start))), z] for u, z in raw['top']]
            raw['top'][0][0], raw['top'][-1][0] = 0, tidy(length)

    for s, raw in zip(house.surfaces, data.get('surfaces', [])):
        if not outward or not (s['roof'] or abs(s['normal'][2]) > .9):
            continue
        reach, points = 2. if s['roof'] else half + .3, s['points']
        move = []
        for a, b in zip(points, np.roll(points, -1, 0)):
            (ua, sa), (ub, sb) = local(a), local(b)
            over = min(max(ua, ub), w.length) - max(min(ua, ub), 0)
            move.append(over > .5 and abs(sa - sb) < .02 and -half < sa * outward < reach)
        if any(move):
            out = push_edges(points, move, shift)
            n, p = s['normal'], points[0]
            if crosses(out) or np.sign(polygon_area(out)) != np.sign(polygon_area(points[:, :2])):
                raise HouseError(f'That leaves no space for {s["id"]}')
            raw['points'] = [[tidy(x), tidy(y), tidy(p[2] - ((x - p[0]) * n[0] + (y - p[1]) * n[1]) / n[2])] for x, y in out]

    if max(abs(w.along)) > .999:
        axis = int(abs(w.along[0]) > .5)

        def against(low, high):
            """Whether a box stands against either face of the wall."""
            c = w.a[axis]
            lo, hi = sorted((local(low)[0], local(high)[0]))
            return min(hi, w.length) - max(lo, 0) > .05 and min(abs(low[axis] - c - half), abs(high[axis] - c + half)) < NEAR
        for raw in data.get('boxes', []):
            if raw.get('material') == 'building' and not raw.get('kind') or not beside(raw['min'][2], raw['max'][2] + .5):
                continue
            push, (lo, hi) = 0, sorted((local(raw['min'])[0], local(raw['max'])[0]))
            if against(raw['min'], raw['max']):
                push = shift[axis]
            elif min(hi, w.length) - max(lo, 0) > .05:
                # Furniture in the way is pushed just far enough.
                face, way = w.a[axis] + math.copysign(half, shift[axis]), math.copysign(1, shift[axis])
                near, far = (raw['min'], raw['max'])[::int(way)]
                if (far[axis] - face) * way > .05 and (near[axis] - face - shift[axis]) * way < 0 and (near[axis] - face) * way > -.02:
                    push = face + shift[axis] - near[axis]
            for k in ('min', 'max'):
                raw[k][axis] = tidy(raw[k][axis] + push)
        for raw in data.get('work_areas', []):
            x, y, X, Y = raw['rect']
            if against((x, y), (X, Y)):
                raw['rect'][axis], raw['rect'][axis + 2] = tidy(raw['rect'][axis] + shift[axis]), tidy(raw['rect'][axis + 2] + shift[axis])
    return data


def split_room(data, name, across, at, door=True):
    """Divide a room with a new wall. across is x for a wall running north to south at that x, or y for one running west to east."""
    house, data = house_of(data), copy.deepcopy(data)
    i = next((i for i, r in enumerate(house.rooms) if r['id'] == name), None)
    if i is None:
        raise HouseError(f'There is no room called {name}')
    r, axis, at, half = house.rooms[i], 'xy'.index(across), number_from(at, 'Position'), .05
    p = [np.array(q, float) for q in r['outline']]
    hits = []
    for a, b in zip(p, p[1:] + p[:1]):
        s, t = a[axis] - at, b[axis] - at
        if (s > 0) != (t > 0):
            hits.append(float((a + (b - a) * s / (s - t))[1 - axis]))
    if len(hits) != 2:
        raise HouseError('Split the room where one straight wall can cross it' if hits else f'That line is outside {name}')

    def part(keep):
        out = []
        for a, b in zip(p, p[1:] + p[:1]):
            s, t = keep * (a[axis] - at) - half, keep * (b[axis] - at) - half
            if s >= 0:
                out.append(a)
            if (s > 0) != (t > 0) and s * t:
                out.append(a + (b - a) * s / (s - t))
        return clean(out) if len(out) > 2 else []
    parts = sorted((part(-1), part(1)), key=lambda q: -abs(polygon_area(q)) if q else 0)
    if not all(parts) or min(np.ptp(np.array(q), 0).min() for q in parts) < .6:
        raise HouseError('That leaves a strip too narrow to be a room. Split nearer the middle')
    lo, hi = sorted(hits)
    ends = [(at, lo - half), (at, hi + half)] if axis == 0 else [(lo - half, at), (hi + half, at)]
    second = fresh_name(data, 'New room')
    raw = data['rooms'][i]
    other = copy.deepcopy(raw)
    raw['outline'], other['outline'] = ([[tidy(v) for v in q] for q in k] for k in parts)
    other['id'] = second
    data['rooms'].insert(i + 1, other)
    for q in (raw, other):
        size = np.ptp(np.array(q['outline'], float), 0).min()
        if size < 1.1:
            q['margin'] = tidy(max(.05, size / 4))
    wall = {'id': fresh_name(data, 'Partition'), 'from': [tidy(v) for v in ends[0]], 'to': [tidy(v) for v in ends[1]], 'thickness': .1,
            'top': 'roof' if r['open_to_roof'] else tidy(r['floor'] + r['height'])}
    if r['floor']:
        wall['base'] = r['floor']
    if door and hi - lo > 1.2:
        wall['openings'] = [dict(id=fresh_name(data, f'{second} door'), kind='door', at=tidy((hi - lo) / 2 + half), width=.9, sill=tidy(r['floor']), head=tidy(r['floor'] + 2.1))]
    data['walls'].append(wall)
    return data


def add_opening(data, wall, kind='window', at=None, floor=None):
    """Put a window, door or plain opening into the free stretch of wall nearest to a point along it."""
    house, data = house_of(data), copy.deepcopy(data)
    w = next((w for w in house.walls if w.id == wall), None)
    if w is None:
        raise HouseError(f'There is no wall called {wall}')
    at = w.length / 2 if at is None else number_from(at, 'Position')
    want, least = (1.5, .5) if kind == 'window' else (.9, .7) if kind == 'door' else (1.2, .6)
    # Walls that run into this one take up room too.
    floors = sorted({house.rooms[i]['floor'] for pair in w.faces for i in pair if i >= 0}) or [0]
    base = min(floors, key=lambda z: abs(z - (floors[0] if floor is None else number_from(floor, 'Floor'))))
    taken = [(o.left, o.right) for o in w.openings if min(z for _, z in o.outline) < base + 2.5 and max(z for _, z in o.outline) > base]
    for v in house.walls:
        if v.base > base + 1.5 or max(z for _, z in v.profile) < base + 1:
            continue
        for p in (v.a, v.b):
            u, s = (p - w.a) @ w.along, (p - w.a) @ w.left
            if v is not w and abs(s) < w.thickness / 2 + NEAR and -.5 < u < w.length + .5:
                taken.append((u - v.thickness / 2, u + v.thickness / 2))
    edges = sorted({0., w.length} | {float(e) for t in taken for e in t})
    free = [(a + .1, b - .1) for a, b in zip(edges, edges[1:]) if b - a > least + .2 and not any(l < (a + b) / 2 < r for l, r in taken)]
    if not free:
        raise HouseError(f'{wall} has no room left for it')
    a, b = min(free, key=lambda f: max(f[0] - at, at - f[1], 0))
    width = min(want, b - a)
    at = min(max(at, a + width / 2), b - width / 2)
    limit = float(min(w.height(at - width / 2), w.height(at + width / 2))) - .1
    sill = base + (.9 if kind == 'window' else 0)
    head = min(base + (common_head(w, base) - base if kind == 'window' or outside(w) else 2.1), limit)
    if kind == 'window':
        sill = min(sill, head - .4)
    name = fresh_name(data, dict(window='Window', door='Door', open='Opening')[kind])
    new = dict(id=name, kind=kind, at=tidy(at), width=tidy(width), sill=tidy(sill), head=tidy(head))
    if kind == 'window':
        del new['kind']
        if width > 1.2:
            new['panes'] = 2
    find(data, 'wall', wall).setdefault('openings', []).append(new)
    return data


def outside(w):
    both = sum(a for pair, a in w.faces.items() if min(pair) >= 0)
    return both < .25 * max(sum(a for pair, a in w.faces.items() if pair[i] < 0) for i in (0, 1))


def upright(o):
    return len(o.outline) == 4 and len({round(u, 4) for u, _ in o.outline}) == 2 and len({round(z, 4) for _, z in o.outline}) == 2


def common_head(w, base=0.):
    """The height most of a wall's openings on one storey reach, by width."""
    tops = {}
    for o in w.openings:
        if upright(o) and o.kind != 'open':
            z = round(o.outline[2][1], 3)
            if not base + 1.2 < z < base + 2.9:
                continue
            tops[z] = tops.get(z, 0) + o.right - o.left
    return max(tops, key=tops.get) if tops else base + 2.3


def storeys_of(house):
    from .model import levels
    return [z for z, _ in levels(house)]


def uneven(house):
    """Outside walls whose windows and doors stop at different heights on one storey, as (wall, tops)."""
    out = []
    for w in house.walls:
        for base in storeys_of(house) if outside(w) else ():
            tops = sorted({round(o.outline[2][1], 2) for o in w.openings if upright(o) and o.kind != 'open' and base + 1.2 < o.outline[2][1] < min(base + 2.9, *(z for _, z in w.profile))})
            if tops and .02 < tops[-1] - tops[0] < .8:
                out.append((w.id, tops))
    return out


def line_up(data, wall=None):
    """Give the windows and doors along each outside wall one top line per storey, and bring sills that nearly match to one height."""
    house, data = house_of(data), copy.deepcopy(data)
    walls = [w for w in house.walls if outside(w) and (wall is None or w.id == wall)]
    if not any(upright(o) for w in walls for o in w.openings):
        raise HouseError('There are no windows to line up')
    for base in storeys_of(house):
        def own(w):
            return [o for o in w.openings if upright(o) and o.kind != 'open' and base + 1.2 < o.outline[2][1] < base + 2.9]
        # One line for the whole storey, unless a wall is too low for it.
        votes = {}
        for w in walls:
            if own(w):
                z = common_head(w, base)
                votes[z] = votes.get(z, 0) + sum(o.right - o.left for o in own(w))
        if not votes:
            continue
        line = max(votes, key=votes.get)
        for w in walls:
            top, sills = min(line, min(z for _, z in w.profile) - .1), []
            for o in own(w):
                raw, (low, high) = find(data, 'opening', o.id), (o.outline[0][1], o.outline[2][1])
                if raw.get('outline'):
                    continue
                raw['head'] = tidy(top)
                if o.kind == 'window' and low > base + .3:
                    raw['sill'] = tidy(low + top - high)
                    sills.append(raw)
            for raw in sills:
                near = [r['sill'] for r in sills if abs(r['sill'] - raw['sill']) < .16]
                raw['sill'] = max(near, key=lambda v: (sum(r['width'] for r in sills if r['sill'] == v), v))
    return data


def move_opening(data, name, distance, snap=False):
    house, data = house_of(data), copy.deepcopy(data)
    o, d = find(data, 'opening', name), number_from(distance, 'Distance')
    w = next(w for w in data['walls'] if o in w.get('openings', []))
    seen = next(q for q in house.openings if q.id == name)
    if snap:
        # Settle on the middle of the room, or straight across from an opening in a facing wall.
        v, middle = seen.wall, (seen.left + seen.right) / 2 + d
        marks = []
        for i in seen.sides:
            if i >= 0:
                u = [(np.array(q) - v.a) @ v.along for q in house.rooms[i]['outline']]
                marks.append((min(u) + max(u)) / 2)
        for q in house.openings:
            if q.wall is not v and abs(q.wall.along @ v.along) > .999 and set(q.sides) & set(seen.sides) - {-1}:
                marks.append((np.array(q.wall.point((q.left + q.right) / 2, 0)[:2]) - v.a) @ v.along)
        near = min(marks, key=lambda m: abs(m - middle), default=None)
        if near is not None and abs(near - middle) < .12:
            d += float(near - middle)
    length = math.dist(w['from'], w['to'])
    if o.get('outline'):
        us = [u for u, _ in o['outline']]
        d = min(max(d, -min(us)), length - max(us))
        o['outline'] = [[tidy(u + d), z] for u, z in o['outline']]
    else:
        o['at'] = tidy(min(max(o['at'] + d, o['width'] / 2), length - o['width'] / 2))
    return data


def add_box(data, kind, at):
    """Add furniture around a point, or against the nearest wall when it is the kind that stands against one."""
    if kind not in KINDS:
        raise HouseError(f'There is no furniture called {kind}')
    house, data = house_of(data), copy.deepcopy(data)
    w, d, h = KINDS[kind][1]
    x, y = (number_from(v, 'Position') for v in at)
    i = next((i for i, r in enumerate(house.rooms) if inside(r['outline'], x, y)), None)
    z = (house.rooms[i]['floor'] if i is not None else 0) + HANGS.get(kind, 0)
    new = dict(id=fresh_name(data, kind.capitalize()), kind=kind, min=[x - w / 2, y - d / 2, z], max=[x + w / 2, y + d / 2, z + h])
    if i is not None:
        p = np.array(house.rooms[i]['outline'])
        lo, hi = p.min(0), p.max(0)
        gaps = dict(north=y - lo[1], south=hi[1] - y, east=x - lo[0], west=hi[0] - x)
        if kind not in ('table', 'round table', 'coffee table', 'rug', 'plant', 'lamp', 'island'):
            # Named by the way the piece then looks, into the room.
            way = min(gaps, key=gaps.get)
            half = np.array([w, d] if way in ('north', 'south') else [d, w]) / 2
            c = np.array([x, y])
            c = np.maximum(lo + half, np.minimum(hi - half, c)) if (hi - lo > 2 * half).all() else c
            if way in ('north', 'south'):
                c[1] = lo[1] + half[1] if way == 'north' else hi[1] - half[1]
            else:
                c[0] = lo[0] + half[0] if way == 'east' else hi[0] - half[0]
            new.update(faces=way, min=[*(c - half), z], max=[*(c + half), z + h])
    new['min'], new['max'] = [tidy(v) for v in new['min']], [tidy(v) for v in new['max']]
    data.setdefault('boxes', []).append(new)
    return data


def move_box(data, name, dx, dy):
    data = copy.deepcopy(data)
    b = find(data, 'box', name)
    for k in ('min', 'max'):
        b[k][0], b[k][1] = tidy(b[k][0] + number_from(dx, 'Distance')), tidy(b[k][1] + number_from(dy, 'Distance'))
    for a in data.get('work_areas', []):
        # A work area drawn on top of this box goes with it.
        x, y, X, Y = a['rect']
        if b['min'][0] - dx - .01 <= x and X <= b['max'][0] - dx + .01 and b['min'][1] - dy - .01 <= y and Y <= b['max'][1] - dy + .01 and abs(a.get('height', .85) - b['max'][2]) < .1:
            a['rect'] = [tidy(v) for v in (x + dx, y + dy, X + dx, Y + dy)]
    return data


def turn_box(data, name):
    """Quarter turn about the middle, to the right as seen on the plan."""
    house, data = house_of(data), copy.deepcopy(data)
    b, seen = find(data, 'box', name), next(b for b in house.boxes if b['id'] == name)
    cx, cy = ((b['min'][i] + b['max'][i]) / 2 for i in (0, 1))
    hx, hy = ((b['max'][i] - b['min'][i]) / 2 for i in (0, 1))
    b['min'][:2], b['max'][:2] = [tidy(cx - hy), tidy(cy - hx)], [tidy(cx + hy), tidy(cy + hx)]
    if b.get('kind'):
        b['faces'] = dict(north='east', east='south', south='west', west='north')[front(house, seen)]
    return data


def remove(data, kind, name):
    house, data = house_of(data), copy.deepcopy(data)
    item = find(data, kind, name)
    if kind == 'room':
        raise HouseError('Remove a wall to join two rooms')
    if kind == 'box':
        data['boxes'].remove(item)
    elif kind == 'opening':
        for w in data['walls']:
            if item in w.get('openings', []):
                w['openings'].remove(item)
        for s in list(data.get('screens', [])):
            s['openings'] = [o for o in s['openings'] if o != name]
            if not s['openings']:
                data['screens'].remove(s)
    else:
        w = next(w for w in house.walls if w.id == name)
        if any(min(pair) < 0 and a > .5 for pair, a in w.faces.items()):
            raise HouseError('An outside wall keeps the weather out. Drag it to change the size of the house')
        half = w.thickness / 2
        for r, raw in zip(house.rooms, data['rooms']):
            # Close the strip the wall stood on by moving each room's side to its centre line.
            p = [np.array(q, float) for q in r['outline']]
            marks = [(w.a, w.along), (w.b, w.along)]
            points = split_edges(p, marks)
            for side in (1, -1):
                move = []
                for a, b in zip(points, points[1:] + points[:1]):
                    (ua, sa), (ub, sb) = ((float((q - w.a) @ w.along), float((q - w.a) @ w.left)) for q in (a, b))
                    move.append(abs(sa - sb) < .01 and abs(sa - side * half) < .02 and -.3 < (ua + ub) / 2 < w.length + .3 and abs(ua - ub) > .02)
                if any(move):
                    points = push_edges(points, move, -side * half * w.left)
            raw['outline'] = [[tidy(v) for v in q] for q in clean(points)]
        data['walls'].remove(item)
        if any(o.id in s['openings'] for o in w.openings for s in data.get('screens', [])):
            raise HouseError('A shading trial uses a window in that wall')
    return data


FIELDS = dict(
    room=dict(id=str, height=float, open_to_roof=bool, heated=bool, goal_lx=float, heat_to=float, floor_construction=str, roof_construction=str),
    wall=dict(thickness=float, construction=str, party=bool),
    opening=dict(id=str, kind=str, at=float, width=float, sill=float, head=float, panes=int, glazing=str, opens=float),
    box=dict(hinge=str, sink=str, id=str, kind=str, width=float, depth=float, height=float))


def change(data, kind, name, key, value):
    """Set one property. An empty value goes back to the default."""
    house, data = house_of(data), copy.deepcopy(data)
    item = find(data, kind, name)
    if key not in FIELDS[kind]:
        raise HouseError(f'{key} cannot be changed here')
    make = FIELDS[kind][key]
    if value is None or value == '':
        if key == 'id':
            raise HouseError('Give it a name')
        item.pop(key, None)
        return data
    value = bool(value) if make is bool else str(value).strip() if make is str else number_from(value, key.replace('_', ' ').capitalize())
    if make in (int, float):
        value = tidy(value)
    if key == 'id':
        if value != name and fresh_name(data, value) != value:
            raise HouseError(f'{value} is already in use')
        if kind == 'opening':
            for s in data.get('screens', []):
                s['openings'] = [value if o == name else o for o in s['openings']]
        item['id'] = value
    elif kind == 'room' and key == 'open_to_roof':
        item.pop('height', None)
        item.pop('open_to_roof', None)
        item.update(dict(open_to_roof=True) if value else dict(height=2.6))
    elif kind == 'room' and key == 'height':
        old = next(r for r in house.rooms if r['id'] == name)
        item.pop('open_to_roof', None)
        item['height'] = value
        if old['height']:
            # Inner walls that stop at the ceiling keep reaching it.
            for w, raw in zip(house.walls, data['walls']):
                if raw['top'] == old['floor'] + old['height'] and any(house.rooms[i]['id'] == name for pair in w.faces for i in pair if i >= 0):
                    raw['top'] = tidy(max(value + old['floor'], *(house.rooms[i]['floor'] + (house.rooms[i]['height'] or 0) for pair in w.faces for i in pair if i >= 0 and house.rooms[i]['id'] != name), 0))
    elif kind == 'wall' and key == 'thickness':
        # Outer walls grow outwards, so rooms keep their size. Inner walls grow both ways.
        w = next(w for w in house.walls if w.id == name)
        if not .05 <= value <= 1.2:
            raise HouseError('A wall is between 0.05 and 1.2 m thick')
        left, right = (sum(a for pair, a in w.faces.items() if pair[i] < 0) for i in (0, 1))
        both = sum(a for pair, a in w.faces.items() if min(pair) >= 0)
        step = (value - w.thickness) / 2
        item['thickness'] = value
        if max(left, right) > both:
            way = w.left * step * (1 if left > right else -1)
            item['from'], item['to'] = ([tidy(v) for v in p + way] for p in (w.a, w.b))
        else:
            for r, raw in zip(house.rooms, data['rooms']):
                points = split_edges(r['outline'], [(w.a, w.along), (w.b, w.along)])
                for side in (1, -1):
                    move = []
                    for a, b in zip(points, points[1:] + points[:1]):
                        (ua, sa), (ub, sb) = ((float((np.array(q) - w.a) @ w.along), float((np.array(q) - w.a) @ w.left)) for q in (a, b))
                        move.append(abs(sa - sb) < .01 and abs(sa - side * w.thickness / 2) < .02 and -.3 < (ua + ub) / 2 < w.length + .3 and abs(ua - ub) > .02)
                    if any(move):
                        points = push_edges(points, move, side * step * w.left)
                raw['outline'] = [[tidy(v) for v in q] for q in clean(points)]
    elif kind == 'box' and key in ('width', 'depth', 'height'):
        if value < .05:
            raise HouseError('Too small')
        seen = next(b for b in house.boxes if b['id'] == name)
        turned = bool(seen['kind']) and front(house, seen) in ('east', 'west')
        axis = 2 if key == 'height' else int((key == 'depth') != turned)
        item['max'][axis] = tidy(item['min'][axis] + value)
    elif kind == 'opening' and key in ('sill', 'head') and not item.get('outline'):
        # A height close to a neighbour's becomes the same.
        w = next(w for w in house.walls if any(o.id == name for o in w.openings))
        for o in w.openings:
            other = o.outline[0 if key == 'sill' else 2][1]
            if o.id != name and upright(o) and 0 < abs(other - value) < .05:
                value = tidy(other)
        item[key] = value
    elif kind == 'opening' and key == 'kind':
        item['kind'] = value
        base = 0
        if value != 'window':
            for k in ('panes', 'glazing', 'mullions'):
                item.pop(k, None)
            if not item.get('outline'):
                item['sill'], item['head'] = base, max(item['head'], base + 2.1)
    else:
        item[key] = value
    return data


def loose_walls(house):
    """Outside walls drawn thicker or thinner than their layers, as {name: thickness of the layers}."""
    out = {}
    for w in house.walls:
        if outside(w):
            made = construction(house, w.construction or 'wall', 'wall', w.thickness)
            thick = sum(d for _, d, *_ in made['layers'])
            if thick and abs(thick - w.thickness) > .03:
                out[w.id] = tidy(math.ceil(thick * 100 - .01) / 100)
    return out


def fit_walls(data):
    """Make outside walls as thick as their layers. Rooms keep their size, so the outside moves."""
    house = house_of(data)
    want = loose_walls(house)
    if not want:
        raise HouseError('The walls already match their layers')
    out = copy.deepcopy(data)
    new = {}
    for w in house.walls:
        if outside(w):
            thick = want.get(w.id, w.thickness)
            left, right = (sum(a for pair, a in w.faces.items() if pair[i] < 0) for i in (0, 1))
            new[w.id] = (w, w.a + w.left * (thick - w.thickness) / 2 * (1 if left > right else -1), thick)
    for w, origin, thick in new.values():
        ends = []
        for p in (w.a, w.b):
            q = p + origin - w.a
            for v, base, wide in new.values():
                # An end that met the middle or a face of another wall meets the same line again.
                off, along, lean = (p - v.a) @ v.left, (p - v.a) @ v.along, w.along @ v.left
                if v is not w and abs(lean) > .2 and abs(off) < v.thickness / 2 + .02 and -.6 < along < v.length + .6:
                    q = origin + w.along * ((base + v.left * off / v.thickness * wide - origin) @ v.left) / lean
                    break
            ends.append(q)
        raw = find(out, 'wall', w.id)
        slip = float((ends[0] - origin) @ w.along)
        raw['from'], raw['to'], raw['thickness'] = [tidy(v) for v in ends[0]], [tidy(v) for v in ends[1]], thick
        for o in raw.get('openings', []):
            if o.get('outline'):
                o['outline'] = [[tidy(u - slip), z] for u, z in o['outline']]
            else:
                o['at'] = tidy(o['at'] - slip)
    return out


def change_house(data, key, value):
    data = copy.deepcopy(data)
    if key == 'name':
        data['name'] = str(value).strip() or data['name']
    elif key == 'insulation':
        data['insulation'] = value
    elif key.startswith('construction '):
        part = key.split(' ', 1)[1]
        if value:
            data.setdefault('constructions', {})[part] = value
        else:
            data.get('constructions', {}).pop(part, None)
    elif key in ('air_changes', 'heat_recovery', 'heat_to'):
        data.setdefault('heat', {})[key] = tidy(number_from(value, key.replace('_', ' ')))
    elif key == 'bearing':
        data['site']['bearing'] = tidy(number_from(value, 'Bearing'))
    else:
        raise HouseError(f'{key} cannot be changed here')
    return data


# Roofs over a simple outline

def footprint(house):
    """Corners of the outer walls' centre lines, anticlockwise, when they form one closed ring of straight walls. Otherwise None."""
    from .model import make_up
    walls = [w for w in house.walls if make_up(house, w)[1] and w.base <= house.site['ground_level'] + .6]
    if not 4 <= len(walls) <= 6 or any(max(abs(w.along)) < .999 for w in walls):
        return None

    def corners(w):
        out = []
        for v in walls:
            if v is not w and abs(v.along @ w.along) < .01:
                p = w.a + w.along * ((v.a - w.a) @ w.along)
                reach = (v.thickness + w.thickness) / 2 + NEAR
                if min(np.linalg.norm(p - w.a), np.linalg.norm(p - w.b)) < reach and min(np.linalg.norm(p - v.a), np.linalg.norm(p - v.b)) < reach:
                    out.append((v, tuple(np.round(p, 4))))
        return out
    ring, w, came = [], walls[0], None
    for _ in walls:
        step = [c for c in corners(w) if c[0] is not came]
        if len(corners(w)) != 2 or not step:
            return None
        came, (w, p) = w, step[0]
        ring.append(p)
    if w is not walls[0] or len(set(ring)) != len(walls):
        return None
    return ring if polygon_area(ring) > 0 else ring[::-1]


def roof(data, style, pitch=35, eaves=2.7, overhang=.6):
    """Put a gable, shed or flat roof on a house whose outer walls form a rectangle or an L."""
    house, data = house_of(data), copy.deepcopy(data)
    ring = footprint(house)
    if ring is None:
        raise HouseError('A roof can be drawn for a rectangle or an L. Edit other shapes in the house file')
    pitch, eaves, overhang = number_from(pitch, 'Pitch'), number_from(eaves, 'Eaves'), number_from(overhang, 'Overhang')
    if style != 'flat' and not 3 <= pitch <= 60:
        raise HouseError('Pitch runs from 3 to 60 degrees')
    data['surfaces'] = [s for s in data.get('surfaces', []) if not s.get('roof')] + roof_faces(ring, style, pitch, eaves, overhang + max(w.thickness for w in house.walls) / 2)
    for w, raw in zip(house.walls, data['walls']):
        if min(min(pair) for pair in w.faces) < 0 and sum(a for pair, a in w.faces.items() if min(pair) < 0) > sum(a for pair, a in w.faces.items() if min(pair) >= 0):
            raw['top'] = 'roof'
    return data


def roof_faces(ring, style, pitch, eaves, o):
    p = np.array(ring, float)
    lo, hi = p.min(0), p.max(0)
    k = math.tan(math.radians(pitch))

    def face(name, points):
        return dict(id=name, roof=True, points=[[tidy(v) for v in q] for q in points])
    if len(p) == 4:
        (x, y), (X, Y) = lo - o, hi + o
        long = 0 if X - x >= Y - y else 1

        def turn(points):
            return points if long == 0 else [(b, a, z) for a, b, z in points][::-1]
        if long:
            x, y, X, Y = y, x, Y, X
        middle, drop = (y + Y) / 2, k * o
        if style == 'flat':
            return [face('Roof', turn([(x, y, eaves), (X, y, eaves), (X, Y, eaves), (x, Y, eaves)]))]
        if style == 'shed':
            return [face('Roof', turn([(x, y, eaves - drop + k * (Y - y)), (X, y, eaves - drop + k * (Y - y)), (X, Y, eaves - drop), (x, Y, eaves - drop)]))]
        ridge = eaves - drop + k * (middle - y)
        return [face('Roof south' if not long else 'Roof west', turn([(x, y, eaves - drop), (X, y, eaves - drop), (X, middle, ridge), (x, middle, ridge)])),
                face('Roof north' if not long else 'Roof east', turn([(x, middle, ridge), (X, middle, ridge), (X, Y, eaves - drop), (x, Y, eaves - drop)]))]
    # An L. Find the inner corner, and mirror so that the outer corner lies at the high x and low y.
    inner = next(p[i] for i in range(6) if np.cross(np.append(p[i] - p[i - 1], 0), np.append(p[(i + 1) % 6] - p[i], 0))[2] < 0)
    outer = next(c for c in ((x, y) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])) if not any(abs(np.array(c) - q).max() < 1e-6 for q in p))
    flip = np.array([1. if outer[0] == lo[0] else -1., 1. if outer[1] == hi[1] else -1.])
    q = p * flip
    lo, hi, inner = q.min(0), q.max(0), inner * flip
    # The bar runs along x at the low y, and the wing runs up at the high x.
    a, b = inner[1] - lo[1], hi[0] - inner[0]

    def back(name, points):
        points = [(x * flip[0], y * flip[1], z) for x, y, z in points]
        return face(name, points if flip[0] * flip[1] > 0 else points[::-1])
    if style == 'shed':
        raise HouseError('An L takes a gable or a flat roof')
    if style == 'flat':
        return [back('Roof bar', [(lo[0] - o, lo[1] - o, eaves), (hi[0] + o, lo[1] - o, eaves), (hi[0] + o, inner[1] + o, eaves), (lo[0] - o, inner[1] + o, eaves)]),
                back('Roof wing', [(inner[0] - o, inner[1] + o, eaves), (hi[0] + o, inner[1] + o, eaves), (hi[0] + o, hi[1] + o, eaves), (inner[0] - o, hi[1] + o, eaves)])]
    if abs(a - b) > .02:
        raise HouseError('A gable over an L needs both arms equally wide. Drag a wall to match them, or choose a flat roof')
    low, top = eaves - k * o, eaves + k * a / 2
    cx, cy, y0, y1, x0, x1 = hi[0] - a / 2, lo[1] + a / 2, lo[1] - o, hi[1] + o, lo[0] - o, hi[0] + o
    vx, vy = inner[0] - o, inner[1] + o
    return [back('Roof bar front', [(x0, y0, low), (x1, y0, low), (cx, cy, top), (x0, cy, top)]), back('Roof bar back', [(x0, cy, top), (cx, cy, top), (vx, vy, low), (x0, vy, low)]),
            back('Roof wing outside', [(x1, y0, low), (x1, y1, low), (cx, y1, top), (cx, cy, top)]), back('Roof wing inside', [(cx, cy, top), (cx, y1, top), (vx, y1, low), (vx, vy, low)])]


# Where to begin in each climate: insulation, glass, eaves in metres, roof colour as the share of sun it takes in, and heating.
CLIMATES = dict(cold=dict(insulation='passive', glazing='clear', eaves=.5, roof=.7, recovery=.8), temperate=dict(insulation='good', glazing='clear', eaves=.5, roof=.7, recovery=.75),
                warm=dict(insulation='good', glazing='double', eaves=.8, roof=.4, recovery=0), hot=dict(insulation='good', glazing='sun control', eaves=1.1, roof=.25, recovery=0))


def start(name='My house', shape='bar', length=None, depth=None, style='gable', pitch=35., latitude=50., longitude=10., weather=None, storeys=1, climate='temperate', furnished=True):
    """A first house to change: a living room, and a hall with bedrooms and a bathroom. Two storeys put the bedrooms upstairs."""
    if climate not in CLIMATES:
        raise HouseError(f'climate is {", ".join(CLIMATES)}')
    if storeys not in (1, 2) or storeys == 2 and shape != 'bar':
        raise HouseError('A starter has one storey, or two when it is a bar')
    preset = CLIMATES[climate]
    length = length or {'bar': 14., 'L': 15.}[shape] if storeys == 1 else length or 10.
    depth = depth or {'bar': 8., 'L': 6.8}[shape] if storeys == 1 else depth or 8.
    t, i, h = .27, .1, 2.6
    if shape not in ('bar', 'L'):
        raise HouseError('shape is bar or L')
    if length < (9 if shape == 'bar' else 12) or depth < 6.5 or shape == 'L' and depth > length / 1.7 or storeys == 2 and depth < 7.4:
        raise HouseError('Start with at least 9 by 6.5 m, or 12 by 6.5 m for an L, measured outside. Two storeys need a depth of 7.4 m, and an L a length well over its depth')
    x1, y1 = length - 2 * t, depth - 2 * t
    rooms, walls, boxes = [], [], []

    def room(name, x, y, X, Y, **more):
        rooms.append(dict(id=name, outline=[[tidy(a), tidy(b)] for a, b in ((x, y), (X, y), (X, Y), (x, Y))], **(more or dict(height=h))))

    def wall(name, a, b, thick=i, top=h, **more):
        walls.append({'id': name, 'from': [tidy(v) for v in a], 'to': [tidy(v) for v in b], 'thickness': thick, 'top': top} | more)

    def window(name, at, width, sill=.9, head=2.3, **more):
        return dict(id=name, at=tidy(at), width=tidy(width), sill=sill, head=head, **more)

    def door(name, at, width=.9, **more):
        return dict(id=name, kind='door', at=tidy(at), width=width, sill=0) | dict(head=2.1) | more

    def pane(area):
        # Glass for about a ninth of the floor.
        return tidy(min(2.8, max(1.5, area / 9 / 1.4)))
    e = t / 2
    if storeys == 2:
        up, m, d = 2.9, tidy(x1 * .6), .95
        s, w = tidy(y1 * .4), 2.1
        top = tidy(s + i + w)
        room('Living', 0, 0, m, y1, height=h, goal_lx=200)
        room('Study', m + i, 0, x1, s, height=h)
        room('Hall', m + i, s + i, x1, top, height=h, goal_lx=100)
        mid = tidy(m + i + 1.3)
        room('Toilet', m + i, top + i, mid, y1, height=h, goal_lx=100)
        room('Utility', mid + i, top + i, x1, y1, height=h, goal_lx=100)
        walls_up = dict(base=up, top=up + 2.4)
        l, half, b = tidy(m - 2.1), tidy(y1 / 2), tidy(y1 - 2.5)
        for name_, x, y, X, Y, goal in (('Bedroom', 0, 0, l - i, half - i / 2, 150), ('Second bedroom', 0, half + i / 2, l - i, y1, 150), ('Landing', l, 0, m, y1, 100),
                                        ('Third bedroom', m + i, 0, x1, b - i, 150), ('Bathroom', m + i, b, x1, y1, 200)):
            room(name_, x, y, X, Y, height=2.4, floor=up, goal_lx=goal)

        def above(name, at, width, sill=.9, **more):
            return window(name, at, width, up + sill, up + 2.2, **more)
        right = (m + i + x1) / 2
        wall('South', (-t, -e), (x1 + t, -e), t, 'roof', openings=[window('Terrace doors', t + m / 2, min(3.6, m - 1.2), .02, 2.3, panes=3, opens=.3), window('Study window', t + right, 1.5, panes=2),
             above('Bedroom window', t + (l - i) / 2, 1.5, panes=2), above('Landing window', t + (l + m) / 2, .8), above('Third bedroom window', t + right, pane((x1 - m - i) * (b - i)), panes=2)])
        wall('East', (x1 + e, -t), (x1 + e, y1 + t), t, 'roof', openings=[door('Front door', t + s + i + w / 2, 1.0, head=2.3)])
        wall('North', (x1 + t, y1 + e), (-t, y1 + e), t, 'roof', openings=[window('Utility window', t + x1 - (mid + i + x1) / 2, .8, 1.5), window('Toilet window', t + x1 - (m + i + mid) / 2, .5, 1.5, glazing='obscured'),
             window('Kitchen window', t + x1 - m * .42, 1.5, 1.1, panes=2), above('Bathroom window', t + x1 - right, .8, 1.4, glazing='obscured'), above('Second bedroom window', t + x1 - (l - i) / 2, 1.5, panes=2)])
        wall('West', (-e, y1 + t), (-e, -t), t, 'roof', openings=[window('West window', t + y1 / 2, 1.2)])
        wall('Living wall', (m + i / 2, 0), (m + i / 2, y1), openings=[door('Living door', s + i + w - .65)])
        wall('Study wall', (m, s + i / 2), (x1, s + i / 2), openings=[door('Study door', (x1 - m) * .3)])
        wall('Hall north', (m, top + i / 2), (x1, top + i / 2), openings=[door('Toilet door', i + .68, .8), door('Utility door', (mid + x1) / 2 - m, .8)])
        wall('Between toilet and utility', (mid + i / 2, top + i / 2), (mid + i / 2, y1))
        wall('Bedrooms wall', (l - i / 2, 0), (l - i / 2, y1), i, up + 2.4, base=up, openings=[door('Bedroom door', half - .75) | dict(sill=up, head=up + 2.1), door('Second bedroom door', half + .75) | dict(sill=up, head=up + 2.1)])
        wall('Between bedrooms', (0, half), (l - i / 2, half), i, up + 2.4, base=up)
        wall('Landing wall', (m + i / 2, 0), (m + i / 2, y1), i, up + 2.4, base=up, openings=[door('Third bedroom door', b - .62) | dict(sill=up, head=up + 2.1), door('Bathroom door', b + .6, .8) | dict(sill=up, head=up + 2.1)])
        wall('Bathroom wall', (m, b - i / 2), (x1, b - i / 2), i, up + 2.4, base=up)
        ring = [(-e, -e), (x1 + e, -e), (x1 + e, y1 + e), (-e, y1 + e)]

        boxes.append(dict(id='Stairs', kind='stairs', faces='north', min=[tidy(m - d), .05, 0], max=[tidy(m), 3.65, up]))
    elif shape == 'bar':
        m = tidy(x1 * .5)
        bath, hall = 2.1, 1.2
        s = tidy(y1 - bath - hall - 2 * i)
        mid = tidy((m + i + x1) / 2)
        room('Living', 0, 0, m, y1, open_to_roof=True, goal_lx=200)
        # A short house gets one good bedroom in place of two narrow ones.
        two = x1 - mid - i / 2 >= 2.5
        room('Bedroom', m + i, 0, mid - i / 2 if two else x1, s, height=h, goal_lx=150)
        if two:
            room('Second bedroom', mid + i / 2, 0, x1, s, height=h, goal_lx=150)
        room('Hall', m + i, s + i, x1, s + i + hall, height=h, goal_lx=100)
        room('Bathroom', m + i, y1 - bath, mid - i / 2, y1, height=h, goal_lx=200)
        room('Utility', mid + i / 2, y1 - bath, x1, y1, height=h, goal_lx=200)
        quarter = (x1 - m) / 4
        wall('South', (-t, -e), (x1 + t, -e), t, 'roof', openings=[window('Terrace doors', t + m / 2, min(3.6, m - 1), .02, 2.3, panes=3, opens=.3), *([window('Bedroom window', t + m + quarter, 1.5, panes=2), window('Second bedroom window', t + m + 3 * quarter, 1.5, panes=2)] if two else [window('Bedroom window', t + m + i + 2 * quarter, 1.8, panes=2)])])
        wall('East', (x1 + e, -t), (x1 + e, y1 + t), t, 'roof', openings=[door('Front door', t + s + i + hall / 2, 1.0, head=2.3)])
        wall('North', (x1 + t, y1 + e), (-t, y1 + e), t, 'roof', openings=[window('Utility window', t + quarter, .8, 1.5), window('Bathroom window', t + 3 * quarter, .8, 1.5, glazing='obscured'), window('Kitchen window', t + x1 - m / 2, 1.5, 1.1, panes=2)])
        wall('West', (-e, y1 + t), (-e, -t), t, 'roof', openings=[window('West window', t + y1 / 2, 1.2)])
        wall('Living wall', (m + i / 2, 0), (m + i / 2, y1), i, 'roof', openings=[door('Living door', s + i + hall / 2)])
        wall('Hall south', (m, s + i / 2), (x1, s + i / 2), openings=[door('Bedroom door', quarter), *([door('Second bedroom door', 3 * quarter)] if two else [])])
        wall('Hall north', (m, y1 - bath - i / 2), (x1, y1 - bath - i / 2), openings=[door('Bathroom door', quarter, .8), door('Utility door', 3 * quarter, .8)])
        if two:
            wall('Between bedrooms', (mid, 0), (mid, s + i / 2))
        wall('Between bathroom and utility', (mid, y1 - bath - i / 2), (mid, y1))
        ring = [(-e, -e), (x1 + e, -e), (x1 + e, y1 + e), (-e, y1 + e)]
    else:
        # The living bar runs west to east. The wing turns north from its east end.
        w = depth - 2 * t
        x1, y1 = length - 2 * t, w + max(7., length * .5)
        m = tidy(x1 - w)
        hall = 1.2
        n = tidy(m + hall)
        a, b = tidy(w + (y1 - w) * .36), tidy(w + (y1 - w) * .62)
        room('Living', 0, 0, m - i, w, open_to_roof=True, goal_lx=200)
        # A wide wing has room for a study beside the bedroom.
        study = w * (w - i - hall) > 30
        cut = tidy(m + w * .4) if study else m
        if study:
            room('Study', m, 0, cut - i, w - i - hall, height=h)
        room('Bedroom', cut, 0, x1, w - i - hall, height=h, goal_lx=150)
        rooms.append(dict(id='Hall', outline=[[tidy(p), tidy(q)] for p, q in ((m, w - hall), (x1, w - hall), (x1, w), (n, w), (n, y1), (m, y1))], height=h, goal_lx=100))
        room('Bathroom', n + i, w + i, x1, a, height=h, goal_lx=200)
        room('Second bedroom', n + i, a + i, x1, y1, height=h, goal_lx=150)
        wall('South', (-t, -e), (x1 + t, -e), t, 'roof', openings=[window('Terrace doors', t + (m - i) / 2, min(3.6, m - 1.2), .02, 2.3, panes=3, opens=.3), *([window('Study window', t + (m + cut - i) / 2, 1.5, panes=2)] if study else []), window('Bedroom window', t + (cut + x1) / 2, pane((x1 - cut) * (w - i - hall)), panes=2)])
        wall('East', (x1 + e, -t), (x1 + e, y1 + t), t, 'roof', openings=[door('Front door', t + w - hall / 2, 1.0, head=2.3), window('Bathroom window', t + (w + i + a) / 2, .7, 1.5, glazing='obscured'), window('Second bedroom window', t + (a + y1) / 2, pane((x1 - n - i) * (y1 - a - i)), panes=2)])
        wall('Wing north', (x1 + t, y1 + e), (m - t, y1 + e), t, 'roof')
        wall('Wing west', (m - e, y1 + t), (m - e, w + e), t, 'roof', openings=[window('Hall window', t + (y1 - w) / 2, 1.2)])
        wall('Bar north', (m, w + e), (-t, w + e), t, 'roof', openings=[window('Kitchen window', m / 2, 1.5, 1.1, panes=2)])
        wall('West', (-e, w + t), (-e, -t), t, 'roof', openings=[window('West window', t + w / 2, 1.2)])
        wall('Living wall', (m - i / 2, 0), (m - i / 2, w), i, 'roof', openings=[door('Living door', w - hall / 2)])
        wall('Bedroom wall', (m - i, w - hall - i / 2), (x1, w - hall - i / 2), openings=[*([door('Study door', .9)] if study else []), door('Bedroom door', cut - m + i + .9)])
        if study:
            wall('Study wall', (cut - i / 2, 0), (cut - i / 2, w - hall - i / 2))
        wall('Hall side', (n + i / 2, w), (n + i / 2, y1), openings=[door('Bathroom door', (a - w) / 2, .8), door('Second bedroom door', (a - w) + i + .7)])
        wall('Bathroom south', (n, w + i / 2), (x1, w + i / 2))
        wall('Bathroom north', (n, a + i / 2), (x1, a + i / 2))
        ring = [(-e, -e), (x1 + e, -e), (x1 + e, y1 + e), (m - e, y1 + e), (m - e, w + e), (-e, w + e)]
    eaves = (2.8 if style != 'flat' else 3.0) + 2.9 * (storeys - 1)
    south = next(w for w in walls if w['id'] == 'South')['openings'][0]
    x = south['at'] - t
    surfaces = roof_faces(ring, style, pitch, eaves, preset['eaves'] + e) + [dict(id='Terrace', material='paving', points=[[tidy(x - 2.4), -3.6, -.05], [tidy(x + 2.4), -3.6, -.05], [tidy(x + 2.4), -t, -.05], [tidy(x - 2.4), -t, -.05]])]
    # Three broadleaf trees that shade no window. Move them to where yours are.
    leaves = [4, 5, 6, 7, 8, 9, 10] if latitude >= 0 else [10, 11, 12, 1, 2, 3, 4]
    trees = [dict(centre=[tidy(u), tidy(v), z], radius=r, leaf_months=leaves) for u, v, z, r in ((-6.5, y1 + 3.5, 4.2, 2.3), (x1 + 7, y1 + 1, 3.6, 1.9), (x1 * .35, y1 + 9.5, 4.6, 2.6))]
    out = dict(format=2, name=name, site=dict(latitude=latitude, longitude=longitude, bearing=0 if latitude >= 0 else 180, ground_level=-.15), insulation=preset['insulation'],
               constructions=dict(wall='timber frame', roof=dict(type='timber roof', absorptance=preset['roof']), floor='concrete slab'), rooms=rooms, walls=walls, surfaces=surfaces, boxes=boxes, trees=trees, heat=dict(air_changes=.4, heat_recovery=preset['recovery']))
    for w_ in walls:
        for o in w_.get('openings', []):
            if 'kind' not in o and 'glazing' not in o and preset['glazing'] != 'clear':
                o['glazing'] = preset['glazing']
    if climate == 'cold':
        out = fit_walls(out)
    if furnished:
        out = furnish(out)
    if weather:
        out['site']['weather'] = weather
    return out


def furnish(data, room=None, fresh=False):
    """Let furnish.py fill one room or all. Fresh clears the furniture first."""
    from .furnish import furnish as fill
    from .rooms import within
    if fresh:
        house, data = house_of(data), copy.deepcopy(data)
        gone = {b['id'] for b in house.boxes if b['kind'] and b['kind'] not in ('stairs', 'stove') and any(within(r, b) for r in house.rooms if room is None or r['id'] == room)}
        data['boxes'] = [b for b in data.get('boxes', []) if b['id'] not in gone]
    return fill(data, room)


ACTIONS = dict(furnish=furnish, fit_walls=fit_walls, move_wall=move_wall, line_up=line_up, split_room=split_room, add_opening=add_opening, move_opening=move_opening, add_box=add_box, move_box=move_box, turn_box=turn_box,
               remove=remove, change=change, change_house=change_house, roof=roof)


def do(data, action, args):
    """Carry out one named change and check the result."""
    if action not in ACTIONS:
        raise HouseError(f'There is no action called {action}')
    try:
        out = ACTIONS[action](data, **args)
    except TypeError:
        raise HouseError(f'{action}: something is missing or misnamed') from None
    try:
        return out, House(out)
    except HouseError as err:
        if 'light grid' not in str(err):
            raise
        # A room that has become too small for light points keeps everything else.
        name = str(err).split('room ', 1)[-1].split(':')[0]
        for r in out['rooms']:
            if r['id'] == name:
                r['grid'] = False
        return out, House(out)


def pretty(data):
    """JSON with one line for each room, window or box, as a person would lay it out."""
    def flat(v):
        return json.dumps(v, ensure_ascii=False)

    def item(v, pad):
        if isinstance(v, dict) and isinstance(v.get('openings'), list) and v['openings'] and isinstance(v['openings'][0], dict):
            head = flat({k: x for k, x in v.items() if k != 'openings'})[:-1]
            return f'{pad}{head}, "openings": [\n' + ',\n'.join(f'{pad}  {flat(o)}' for o in v['openings']) + ']}'
        return pad + flat(v)
    out = []
    for k, v in data.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            out.append(f'  "{k}": [\n' + ',\n'.join(item(x, '    ') for x in v) + '\n  ]')
        elif isinstance(v, dict) and len(flat(v)) > 130:
            out.append(f'  "{k}": {{\n' + ',\n'.join(f'    {flat(a)}: {flat(b)}' for a, b in v.items()) + '\n  }')
        else:
            out.append(f'  "{k}": {flat(v)}')
    return '{\n' + ',\n'.join(out) + '\n}\n'

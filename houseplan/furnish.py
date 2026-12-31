"""Puts sensible furniture into rooms, so that a sketch can be judged with things in it.

Pieces go in one after another. Each is tried along every wall, or across the floor, and takes the best place that keeps
doors, windows and walkways free. The result is a first proposal to drag around, not a finished interior.
"""
import copy

import numpy as np

from .furniture import HANGS, KINDS, stairwell
from .house import HouseError, inside
from .rooms import use, within

DIRECTION = {(0, -1): 'south', (0, 1): 'north', (1, 0): 'east', (-1, 0): 'west'}


def box(a, b):
    return np.minimum(a, b), np.maximum(a, b)


def clash(p, q, slack=.005):
    return bool((np.minimum(p[1], q[1]) - np.maximum(p[0], q[0]) > slack).all())


class Room:
    """One room being furnished."""

    def __init__(self, house, i, names):
        r = house.rooms[i]
        self.house, self.r, self.names, self.i = house, r, names, i
        self.outline = np.array(r['outline'], float)
        self.z, self.added = r['floor'], []
        well = stairwell(house, r['floor'])
        self.taken = [box(np.array(b['min'][:2], float), np.array(b['max'][:2], float)) for b in house.boxes
                      if b['kind'] not in ('rug',) and r['floor'] - .5 < b['min'][2] < r['floor'] + 2 or any(b is q for q in well)]
        self.kept, self.glass, self.doors, self.ways = [], [], [], []
        for o in house.openings:
            if i not in o.sides:
                continue
            w, side = o.wall, 1 if o.sides[0] == i else -1
            low, top = min(z for _, z in o.outline) - self.z, max(z for _, z in o.outline) - self.z
            half = w.thickness / 2

            def strip(deep, more=0.):
                return box(*(np.array(w.point(u, 0, side * v)[:2]) for u, v in ((o.left - more, half - .02), (o.right + more, half + deep))))
            if o.kind != 'window' or low < .3:
                self.kept.append(strip(.95 if o.kind != 'window' else .8, .03))
                self.ways += [self.kept[-1]] if o.kind != 'window' else []
                self.doors.append(np.array(w.point((o.left + o.right) / 2, 0, side * (half + .5))[:2]))
            if o.kind == 'window':
                self.glass.append((strip(.3), low, top, o, side))
        self.edges = []
        for a, b in zip(self.outline, np.roll(self.outline, -1, 0)):
            d = b - a
            if min(abs(d)) > 1e-3 or np.abs(d).max() < .3:
                continue
            length = float(np.abs(d).max())
            d = d / length
            n = np.array([-d[1], d[0]])
            if not inside(self.outline, *((a + b) / 2 + n * .02)):
                n = -n
            # Only where a wall or something like it stands behind.
            t = np.linspace(.05, length - .05, 8)
            behind = [self.solid(a + d * u - n * .06) for u in t]
            if sum(behind) >= 4:
                self.edges.append((a, d, n, length))

    def solid(self, p):
        j = self.house.room_at(p[:1], p[1:], self.z + 1)
        return int(j[0]) < 0

    def fits(self, q, zones=True, pieces=True):
        lo, hi = q
        pts = np.array([(x, y) for x in (lo[0] + .01, (lo[0] + hi[0]) / 2, hi[0] - .01) for y in (lo[1] + .01, (lo[1] + hi[1]) / 2, hi[1] - .01)])
        if not inside(self.outline, pts[:, 0], pts[:, 1]).all():
            return False
        if any((lo + .02 < v).all() and (v < hi - .02).all() for v in self.outline):
            return False
        if pieces and any(clash(q, t) for t in self.taken):
            return False
        return not (zones and any(clash(q, t) for t in self.kept))

    def passable(self, extra):
        """Whether every door can still be reached from the first with the new piece in place."""
        if len(self.doors) < 1:
            return True
        lo, hi = self.outline.min(0), self.outline.max(0)
        n = np.maximum(2, ((hi - lo) / .1).astype(int))
        x, y = np.meshgrid(*(lo[k] + (np.arange(n[k]) + .5) * .1 for k in (0, 1)), indexing='ij')
        free = inside(self.outline, x, y)
        for a, b in self.taken + extra:
            free &= ~((x > a[0] - .3) & (x < b[0] + .3) & (y > a[1] - .3) & (y < b[1] + .3))
        cells = [tuple(np.clip(((d - lo) / .1).astype(int), 0, n - 1)) for d in self.doors]
        seen = np.zeros_like(free)
        for a in range(-2, 3):
            for b in range(-2, 3):
                seen[np.clip(cells[0][0] + a, 0, n[0] - 1), np.clip(cells[0][1] + b, 0, n[1] - 1)] = True
        seen &= free
        while True:
            more = seen.copy()
            more[1:] |= seen[:-1]
            more[:-1] |= seen[1:]
            more[:, 1:] |= seen[:, :-1]
            more[:, :-1] |= seen[:, 1:]
            more &= free
            if (more == seen).all():
                break
            seen = more
        # Each door needs a way, and the middle of what is left has to belong to it.
        ok = all(seen[max(0, c[0] - 3):c[0] + 4, max(0, c[1] - 3):c[1] + 4].any() for c in cells)
        return ok and seen.sum() >= .8 * free.sum()

    def add(self, name, kind, q, way=None, z=0., h=None, block=True, keep=None):
        n, base = 2, name
        while name in self.names:
            name, n = f'{base} {n}', n + 1
        self.names.add(name)
        height = h or KINDS[kind][1][2]
        z = self.z + z + HANGS.get(kind, 0)
        b = dict(id=name, kind=kind, min=[*(round(float(v), 3) for v in q[0]), round(z, 3)], max=[*(round(float(v), 3) for v in q[1]), round(z + height, 3)])
        if way is not None:
            b['faces'] = DIRECTION[tuple(int(round(v)) for v in way)]
        self.added.append(b)
        if block:
            self.taken.append(q)
        if keep is not None:
            self.kept.append(keep)
        return dict(q=q, way=way, name=name, mid=(q[0] + q[1]) / 2)

    def wall(self, name, kind, sizes, ahead, score=lambda c: 0, sides=(0, 0), height=None, over=False):
        """Put a piece with its back to a wall, in the first size that fits."""
        for size in sizes:
            w, d = size if isinstance(size, tuple) else (size, KINDS[kind][1][1])
            h, spots = height or KINDS[kind][1][2], []
            for k, (a, u, n, length) in enumerate(self.edges):
                if length < w:
                    continue
                last = length - w
                for s in sorted({0., last, last / 2, *np.arange(0, last, .1).round(3)}):
                    p = a + u * s
                    q = box(p, p + u * w + n * d)
                    if not self.fits(q):
                        continue
                    room = box(p - u * 0, p + u * w + n * (d + ahead))
                    if ahead and not self.fits((room[0], room[1]), zones=False):
                        continue
                    if any(side and not self.fits(box(p + u * e, p + u * (e + g) + n * d), zones=False) for side, e, g in ((sides[0], -sides[0], sides[0]), (sides[1], w, sides[1]))):
                        continue
                    view = [(g, o) for g, low, top, o, _ in self.glass if clash(box(p + u * .02 - n * .05, p + u * (w - .02) + n * .1), g, .02) and low < h - .02 and top > (HANGS.get(kind, 0))]
                    if view and h > 1.2 or any(low < .3 for g, low, *_ in self.glass if clash(q, g)):
                        continue
                    under = sum(1 for g, low, *_ in self.glass if clash(box(p, p + u * w + n * .1), g, .02) and low >= h - .06)
                    c = dict(q=q, mid=(q[0] + q[1]) / 2, way=n, u=u, edge=k, start=s, length=length, w=w, corner=min(s, last - s), window=len(view) + under, front=p + u * w / 2 + n * (d + ahead / 2), p=p)
                    spots.append((score(c) - .02 * c['corner'], -len(spots), c))
            for _, _, c in sorted(spots, key=lambda v: v[:2], reverse=True)[:14]:
                p, n = c['p'], c['way']
                if self.passable([c['q']]):
                    keep = box(p + n * (d + .005), p + c['u'] * w + n * (d + min(ahead, 1.0))) if ahead else None
                    return self.add(name, kind, c['q'], n, h=height, keep=keep) | c
        return None

    def floor(self, name, kind, sizes, margins, chairs, score):
        """Put a piece somewhere on the open floor. Margins are along its length and its depth, and chairs is what those stick out."""
        lo, hi = self.outline.min(0), self.outline.max(0)
        for size in sizes:
            spots = []
            for turn in (0, 1):
                w, d = size if not turn else size[::-1]
                a, b = margins if not turn else margins[::-1]
                if turn and size[0] == size[1]:
                    continue
                for x in np.arange(lo[0], hi[0] - w + .01, .15):
                    for y in np.arange(lo[1], hi[1] - d + .01, .15):
                        q = np.array([x, y]), np.array([x + w, y + d])
                        if self.fits((q[0] - [a, b], q[1] + [a, b]), zones=False) and self.fits((q[0] - ([0, chairs] if not turn else [chairs, 0]), q[1] + ([0, chairs] if not turn else [chairs, 0]))):
                            spots.append((score((q[0] + q[1]) / 2, turn), -len(spots), q))
            for _, _, q in sorted(spots, key=lambda v: v[:2], reverse=True)[:40]:
                # Chairs count as part of the piece from here on.
                out = np.array([0, chairs] if q[1][0] - q[0][0] >= q[1][1] - q[0][1] else [chairs, 0]) if kind == 'table' else np.array([chairs, chairs])
                full = q[0] - out, q[1] + out
                if self.passable([full]):
                    self.taken.append(full)
                    return self.add(name, kind, q)
        return None

    def near_window(self, p):
        return min((float(np.linalg.norm((g[0] + g[1]) / 2 - p)) for g, *_ in self.glass), default=5.)

    def far_from_doors(self, p):
        return min((float(np.linalg.norm(d - p)) for d in self.doors), default=3.)


def cook(room, area):
    big = [3.6, 3.0, 2.4, 1.8] if area > 32 else [3.0, 2.4, 1.8] if area > 16 else [2.4, 1.8]

    def score(c):
        # Room for the fridge at one end, on the wall and clear of windows.
        a, u, n, _ = room.edges[c['edge']]
        ends = [box(a + u * (c['start'] - .61), a + u * (c['start'] - .01) + n * .65), box(a + u * (c['start'] + c['w'] + .01), a + u * (c['start'] + c['w'] + .61) + n * .65)]
        ok = any(room.fits(e) and not any(clash(e, g) for g, *_ in room.glass) for e in ends)
        low = any(l < .3 and np.linalg.norm((g[0] + g[1]) / 2 - c['mid']) < 2.5 for g, l, *_ in room.glass)
        return 1.5 * ok + 1.2 * bool(c['window']) - 1.5 * low + .1 * min(4, room.far_from_doors(c['mid']))
    k = room.wall('Kitchen', 'kitchen', big, 1.05, score)
    if not k:
        return None
    a, u, n, length = room.edges[k['edge']]
    for s in (k['start'] + k['w'] + .005, k['start'] - .605):
        q = box(a + u * s, a + u * (s + .6) + n * .65)
        if s >= -.01 and s + .6 <= length + .01 and room.fits(q) and not any(clash(q, g) for g, *_ in room.glass):
            room.add('Fridge', 'fridge', q, n, keep=box(a + u * s + n * .66, a + u * (s + .6) + n * 1.5))
            break
    # Wall units where no window is in the way, first over the hob.
    free, marks = [], [k['start'], k['start'] + k['w']]
    for g, low, top, *_ in room.glass:
        if clash(box(a + u * marks[0], a + u * marks[1] + n * .3), g):
            along = sorted(float((e - a) @ u) for e in g)
            marks += [along[0] - .08, along[1] + .08]
    marks = sorted(v for v in marks if k['start'] - .001 <= v <= k['start'] + k['w'] + .001)
    for s, e in zip(marks, marks[1:]):
        q = box(a + u * s, a + u * e + n * .35)
        if e - s >= .6 and not any(clash(q, g, .03) and low < 2.1 and top > 1.45 for g, low, top, *_ in room.glass):
            free.append((s, e))
    ceiling = room.r['height'] or 3
    for s, e in free:
        if ceiling > 2.2:
            room.add('Wall units', 'wall units', box(a + u * s, a + u * e + n * .35), n, block=False)
    return k


def eat(room, kitchen, people, area):
    seats = [(2.4, .95), (1.9, .9), (1.4, .85)] if people > 4 and area > 30 else [(1.9, .9), (1.4, .85)] if area > 22 else [(1.4, .8), (1.2, .8)]

    def score(p, turn):
        s = -.12 * room.near_window(p)
        if kitchen:
            d = float(np.linalg.norm(p - kitchen['mid']))
            s -= abs(d - 2.4) * .8
        side = (np.array(p) - room.outline.min(0)) / np.ptp(room.outline, 0)
        return s - .3 * float(np.abs(side - .5).min())
    t = room.floor('Table', 'table', seats, (.35, .85), .24, score) or room.floor('Table', 'round table', [(1.1, 1.1), (.9, .9)], (.7, .7), .24, score)
    if t:
        q = t['q']
        room.kept.append((q[0] - .6, q[1] + .6))
    return t


def sit(room, kitchen, people, area):
    cook_at, busy = kitchen['mid'] if kitchen else None, list(room.kept)
    if kitchen:
        # Whoever cooks needs this strip free.
        busy.append(box(*(kitchen['mid'] + kitchen['u'] * s * kitchen['w'] / 2 + kitchen['way'] * d for s, d in ((-1, 0), (1, 1.4)))))

    def score(c):
        n, out = c['way'], 0.
        for g, low, top, o, _ in room.glass:
            to = (g[0] + g[1]) / 2 - c['mid']
            if o.area > 1.8 and to @ n > .6:
                out += .5 * o.area / 4 * (to @ n) / np.linalg.norm(to)
        across = float(max(((v - c['mid']) @ n for v in room.outline), default=0))
        out += .8 * (2.4 < across < 5) - .8 * bool(c['window'])
        if cook_at is not None:
            out += .25 * min(6, float(np.linalg.norm(c['mid'] - cook_at)))
        return out + .1 * min(3, room.far_from_doors(c['mid']))
    s = room.wall('Sofa', 'sofa', [(2.5, .92), (2.1, .9), (1.6, .88)] if area > 24 else [(2.1, .9), (1.6, .88)], 1.15, score)
    if not s:
        return None
    n, u, mid = s['way'], s['u'], s['mid']
    room.kept.pop()
    front = mid + n * .46
    table = box(front + n * .42 - u * .55, front + n * 1.0 + u * .55)
    if room.fits(table, zones=False) and not any(clash(table, k) for k in busy):
        room.add('Coffee table', 'coffee table', table, n)
        room.kept.append(box(table[0] - .35, table[1] + .35))
    screen = None
    for a, e, m, length in room.edges:
        if m @ n > -.9:
            continue
        for w in (1.8, 1.4):
            at = float((mid - a) @ e)
            for shift in (0, .2, -.2, .4, -.4):
                q = box(a + e * (at + shift - w / 2), a + e * (at + shift + w / 2) + m * .4)
                far = float((mid - a) @ m)
                if 2.2 < far < 5 and room.fits(q) and not any(clash(q, g) for g, *_ in room.glass) and room.passable([q]):
                    screen = room.add('Screen', 'tv', q, m)
                    break
            if screen:
                break
        if screen:
            break
    if people > 2 or area > 24:
        for side in (1, -1):
            for along in (1.0, 1.25):
                c = front + n * .72 + u * side * (.55 + .35 + .43)
                q = box(c - .43, c + .43)
                if room.fits(q, zones=False) and not any(clash(q, k) for k in busy) and room.passable([q]):
                    room.add('Armchair', 'armchair', q, -u * side)
                    break
            else:
                continue
            break
    for side in (1, -1):
        c = mid + u * side * (s['w'] / 2 + .26) - n * .2
        q = box(c - .2, c + .2)
        if room.fits(q):
            room.add('Lamp', 'lamp', q)
            break
    rug = box(front - n * .25 - u * (s['w'] / 2 - .05), front + n * 1.55 + u * (s['w'] / 2 - .05))
    if room.fits(rug, zones=False, pieces=False):
        room.add('Rug', 'rug', rug, n, block=False)
    return s


def green(room):
    """A plant in a corner near the light."""
    best = None
    for v in room.outline:
        for sx in (1, -1):
            for sy in (1, -1):
                c = v + np.array([sx, sy]) * .34
                q = c - .28, c + .28
                if room.fits(q) and (best is None or room.near_window(c) < best[0]):
                    best = room.near_window(c), q
    if best and best[0] < 2.5 and room.passable([best[1]]):
        room.add('Plant', 'plant', best[1])


def sleep(room, double, area, desk):
    def score(c):
        n = c['way']
        out = -1.2 * bool(c['window']) - .35 * abs(c['length'] / 2 - c['start'] - c['w'] / 2) * double + (0 if double else -.5 * min(1, c['corner']))
        out += .15 * min(3, room.far_from_doors(c['mid']))
        # Seeing the door or a window from the pillow.
        out += .3 * any((g[0] + g[1] - 2 * c['mid']) @ n > 1 for g, *_ in room.glass) + .3 * any((d - c['mid']) @ n > .5 for d in room.doors)
        return out
    bed = None
    if double:
        bed = room.wall('Bed', 'bed', [(1.8, 2.08), (1.6, 2.05), (1.4, 2.05)] if area > 14 else [(1.6, 2.05), (1.4, 2.05)], .55, score, (.62, .62))
    if not bed:
        # A single bed may stand along the wall as well, which leaves more floor.
        bed = room.wall('Bed', 'bed', [(.95, 2.05), (.9, 2.0)], .5, score, (.0, .72)) or room.wall('Bed', 'bed', [(.95, 2.05), (.9, 2.0)], .3, score, (.72, 0)) or room.wall('Bed', 'bed', [(.9, 2.0)], .3, score)
    if not bed:
        return
    u, n, p, w = bed['u'], bed['way'], bed['p'], bed['w']
    for side, at in ((1, w + .02), (0, -.47)):
        q = box(p + u * at, p + u * (at + .45) + n * .38)
        if room.fits(q) and room.passable([q]):
            room.add('Bedside table', 'bedside table', q, n)
        free = box(p + u * (w + .01 if side else -.6) + n * .5, p + u * (w + .6 if side else -.01) + n * 2)
        if room.fits(free, zones=False):
            room.kept.append(free)
    room.wall('Wardrobe', 'cupboard', [2.4, 1.8, 1.2, .9] if double else [1.8, 1.2, .9], .7, lambda c: -.6 * min(1, c['corner']) + .12 * min(3, float(np.linalg.norm(c['mid'] - bed['mid']))) - .1 * room.far_from_doors(c['mid']))
    if desk:
        work(room, [1.2, 1.0])
    if area > 11:
        room.wall('Drawers', 'cupboard', [1.2, .9], .7, lambda c: .3 * bool(c['window']) - .4 * min(1, c['corner']), height=.85) if area > 16 else None
        q = box(p + u * (-.45) + n * 1.05, p + u * (w + .45) + n * 2.5)
        if double and room.fits(q, zones=False, pieces=False):
            room.add('Rug', 'rug', q, n, block=False)
    green(room)


def work(room, sizes):
    def score(c):
        out = -.45 * room.near_window(c['mid'])
        for g, low, top, o, side in room.glass:
            facing = abs(o.normal[:2] @ c['way'])
            out += .5 * (facing < .3) / max(1, len(room.glass))
        return out - .2 * min(1, c['corner'])
    return room.wall('Desk', 'desk', [(s, .7) for s in sizes], .8, score)


def wash(room, area, main):
    door = room.doors[0] if room.doors else None

    def hidden(c):
        """Toilets are better out of view from the door."""
        if door is None:
            return 0.
        to = c['mid'] - door
        return -.5 * (abs(to[0]) < .4 or abs(to[1]) < .4) + .1 * min(3, float(np.linalg.norm(to)))
    if main:
        tub = area >= 5.2 and room.wall('Bath', 'bath', [1.7, 1.6], .7, lambda c: .5 * bool(c['window']) - min(1, c['corner']) - .5 * (c['length'] > 2.4) + .1 * min(3, room.far_from_doors(c['mid'])))
        if area >= 8 or not tub:
            room.wall('Shower', 'shower', [(1.2, .9), (.9, .9), (.8, .8)], .6, lambda c: -1.5 * bool(c['window']) - min(1, c['corner']) + .1 * min(3, room.far_from_doors(c['mid'])), height=2.1)
    seat = room.wall('Toilet', 'toilet', [(.38, .6), (.36, .54)], .6, lambda c: hidden(c) - .2 * bool(c['window']), (.22, .22))
    if seat:
        wide = np.abs(seat['u']) * .22
        room.kept.append((seat['q'][0] - wide, seat['q'][1] + wide))
    room.wall('Washbasin', 'basin', [(1.2, .48), (.9, .46), (.7, .46), (.6, .42), (.45, .32), (.4, .28)] if main else [(.6, .42), (.45, .32), (.4, .28)], .7 if main else .55, lambda c: -.8 * bool(c['window']) - .2 * min(1, c['corner']))


def furnish(data, room=None):
    """Furnish one room or all rooms. What is already there stays."""
    from .edit import house_of
    house, data = house_of(data), copy.deepcopy(data)
    if room is not None and not any(r['id'] == room for r in house.rooms):
        raise HouseError(f'There is no room called {room}')
    names, uses = {b['id'] for b in house.boxes}, [use(house, r) for r in house.rooms]
    beds = [i for i, k in enumerate(uses) if k == 'bedroom']
    people = max(2, min(8, len(beds) + 1))
    largest = max(beds, key=lambda i: (round(house.rooms[i]['area']), -i), default=None)
    entry = {i for o in house.openings if o.kind == 'door' and o.exterior for i in o.sides if i >= 0}
    placed = 0
    for i, r in enumerate(house.rooms):
        if room is not None and r['id'] != room or not r['heated'] and room is None or min(np.ptp(np.array(r['outline']), 0)) < .8:
            continue
        kinds, kind, area = {b['kind'] for b in house.boxes if b['kind'] and within(r, b)}, uses[i], r['area']
        place = Room(house, i, names)
        if kind in ('living', 'kitchen'):
            kitchen = None
            alone = kind == 'living' and 'kitchen' in uses
            if not alone and 'kitchen' not in kinds:
                kitchen = cook(place, area)
            if kind == 'living' and 'sofa' not in kinds:
                if area > 26:
                    # In a large room the table claims its place by the kitchen first.
                    if not kinds & {'table', 'round table'}:
                        eat(place, kitchen, people, area)
                    sit(place, kitchen, people, area)
                else:
                    sit(place, kitchen, people, area)
                    if not kinds & {'table', 'round table'}:
                        eat(place, kitchen, people, area)
            elif not kinds & {'table', 'round table'} and area > 11:
                eat(place, kitchen, people, area)
            if 'shelves' not in kinds and kind == 'living':
                place.wall('Bookshelf', 'shelves', [2.4, 1.6, 1.0], .6, lambda c: -.3 * min(1, c['corner']) + (.1 * min(4, float(np.linalg.norm(c['mid'] - kitchen['mid']))) if kitchen else 0))
            green(place)
        elif kind == 'bedroom' and 'bed' not in kinds:
            sleep(place, area >= 11 and (i == largest or area >= 14 or 'guest' in r['id'].lower()), area, i != largest and area > 9)
        elif kind in ('bath', 'toilet') and not kinds & {'toilet', 'bath', 'shower'}:
            wash(place, area, kind == 'bath')
        elif kind == 'study' and 'desk' not in kinds:
            work(place, [1.6, 1.4, 1.2])
            place.wall('Bookshelf', 'shelves', [2.4, 1.6, 1.0], .7, lambda c: -.2 * min(1, c['corner']))
            if area > 9:
                place.wall('Reading chair', 'armchair', [(.85, .85)], .6, lambda c: -.3 * place.near_window(c['mid']) - .3 * min(1, c['corner']))
            green(place)
        elif kind == 'hall' and i in entry and not kinds & {'coats', 'cupboard'}:
            place.wall('Coats', 'coats', [(1.4, .38), (1.1, .36), (.8, .34)], .85, lambda c: -.2 * min(1, c['corner']))
        elif kind == 'service' and r['heated'] and not kinds:
            place.wall('Washing machine', 'washer', [.6], .8, lambda c: -min(1, c['corner']))
            place.wall('Cupboard', 'cupboard', [1.8, 1.2, .9, .6], .7, lambda c: -.3 * min(1, c['corner']))
        placed += len(place.added)
        data.setdefault('boxes', []).extend(place.added)
    if room is not None and not placed:
        raise HouseError(f'Nothing to add in {room}. Its name decides what goes in, such as Bedroom, Bathroom, Living or Study, and existing furniture stays')
    return data

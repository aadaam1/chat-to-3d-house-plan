"""Where people can walk, the ways they take, and how wide those ways are. Everything in metres."""
import heapq
import math

import numpy as np

from .drawing import cut_walls
from .furniture import front
from .house import inside
from .model import levels
from .scene import THIN

STEP = .05      # grid for the free floor
BODY = .24      # nobody fits through less than twice this
EASY = .45      # half of a comfortable width, which ways keep to when they can
TIGHT, NARROW = .6, .8
AHEAD = dict(south=(0, -1), north=(0, 1), east=(1, 0), west=(-1, 0))


def footprint(b):
    """The floor a piece takes up in daily use, with chairs pushed in, as west, south, east, north."""
    (x, y, _), (X, Y, _) = b['min'], b['max']
    out = {'table': .22, 'round table': .22, 'island': 0}.get(b['kind'], 0)
    if b['kind'] == 'round table':
        return x - out, y - out, X + out, Y + out
    if b['kind'] == 'table':
        return (x, y - out, X, Y + out) if X - x >= Y - y else (x - out, y, X + out, Y)
    return x, y, X, Y


def distance(free, step, far=1.5):
    """Distance of each free cell to the nearest taken one, up to a limit."""
    n = int(far / step) + 1
    big = float(n * n + 1)
    row = np.where(free, big, 0.)
    along = np.full(free.shape, float(n))
    for way in (1, -1):
        run = np.full(free.shape[1], float(n))
        for i in range(free.shape[0])[::way]:
            run = np.where(free[i], np.minimum(run + 1, n), 0)
            along[i] = np.minimum(along[i], run)
    square, best = along ** 2, row
    for k in range(n + 1):
        for d in {k, -k}:
            moved = np.full(free.shape, big)
            if d >= 0:
                moved[:, d:] = square[:, :free.shape[1] - d]
            else:
                moved[:, :d] = square[:, -d:]
            best = np.minimum(best, moved + k * k)
    # From the middle of a cell to the edge of the taken one.
    return np.maximum(0, np.sqrt(np.minimum(best, n * n)) - .5) * step


class Floor:
    """The walkable floor of one storey."""

    def __init__(self, house, level=0):
        self.house, self.level = house, level
        self.z, self.members = levels(house)[level]
        z = self.z
        pts = np.vstack([house.rooms[i]['outline'] for i in self.members])
        self.low = pts.min(0) - .6
        self.shape = tuple(np.ceil((pts.max(0) + .6 - self.low) / STEP).astype(int))
        x, y = np.meshgrid(*(self.low[a] + (np.arange(self.shape[a]) + .5) * STEP for a in (0, 1)), indexing='ij')
        self.room = np.full(self.shape, -1)
        for i in self.members:
            self.room[inside(house.rooms[i]['outline'], x, y)] = i
        free = self.room >= 0
        self.shapes = []     # (owner, polygon) for everything in the way
        self.shut = []       # door openings, which count as closed when the space in front of furniture is measured
        self.doors = []      # openings a person can use
        low_cut = z + .35
        for _, points, _ in cut_walls(house, low_cut):
            self.shapes.append(('', np.array(points, float)))
        for w in house.walls:
            if not w.base <= low_cut < max(q[1] for q in w.profile):
                continue
            for o in w.openings:
                bottom, top = min(q[1] for q in o.outline), max(q[1] for q in o.outline)
                # A window reaching the floor is a way through only when enough of it opens.
                through = bottom < z + .3 and top > z + 1.7 and (o.kind != 'window' or (o.opens or 0) > .2)
                box = np.array([w.point(u, 0, d)[:2] for u, d in ((o.left, -w.thickness / 2), (o.right, -w.thickness / 2), (o.right, w.thickness / 2), (o.left, w.thickness / 2))])
                if through:
                    self.doors.append(o)
                    free |= inside(box, x, y)
                    if o.kind != 'open':
                        self.shut.append(box)
                elif bottom < low_cut < top:
                    self.shapes.append(('', box))
        for b in house.boxes:
            if b['kind'] in THIN and b['kind'] != 'plant':
                continue
            stairwell = b['kind'] == 'stairs' and abs(b['max'][2] - z) < .4
            if stairwell or b['min'][2] < z + 1.8 and b['max'][2] > z + .12 and b['min'][2] > z - .5:
                a, c, d, e = footprint(b)
                self.shapes.append((b['id'], np.array([(a, c), (d, c), (d, e), (a, e)], float)))
        if not self.shapes:  # an open platform, with nothing nearby to walk into
            self.shapes.append(('', np.array([(1e4, 1e4), (1e4 + 1, 1e4), (1e4 + 1, 1e4 + 1), (1e4, 1e4 + 1)])))
        for _, p in self.shapes:
            free &= ~inside(p, x, y)
        self.free, self.clear = free, distance(free, STEP)
        self.shut = np.array(self.shut).reshape(-1, 4, 2)
        self.owners = np.array([k for k, (_, p) in enumerate(self.shapes) for _ in p])
        self.starts = np.vstack([p for _, p in self.shapes])
        self.ends = np.vstack([np.roll(p, -1, 0) for _, p in self.shapes])

    def cell(self, p):
        return tuple(np.clip(((np.asarray(p[:2], float) - self.low) / STEP).astype(int), 0, np.array(self.shape) - 1))

    def point(self, c):
        return self.low + (np.asarray(c, float) + .5) * STEP

    def near(self, p, reach=1.2, room=None, least=BODY):
        """The free cell nearest to a point, with space to stand."""
        c, n = self.cell(p), int(reach / STEP)
        x0, y0 = max(0, c[0] - n), max(0, c[1] - n)
        part = self.clear[x0:c[0] + n + 1, y0:c[1] + n + 1] >= least
        if room is not None:
            part = part & (self.room[x0:c[0] + n + 1, y0:c[1] + n + 1] == room)
        at = np.argwhere(part) + [x0, y0]
        if not len(at):
            return None
        return tuple(at[((at - c) ** 2).sum(1).argmin()])

    def reach(self, p, way, skip=(), far=9., shut=False):
        """How far one can go from a point in a direction before something is in the way."""
        p, d = np.asarray(p, float), np.asarray(way, float)
        starts, ends, owners = self.starts, self.ends, self.owners
        if shut:
            starts, ends = np.vstack([starts, *self.shut]), np.vstack([ends, *np.roll(self.shut, -1, 1)])
            owners = np.append(owners, np.full(len(starts) - len(owners), -1))
        e = ends - starts
        cross = d[0] * e[:, 1] - d[1] * e[:, 0]
        ok = np.abs(cross) > 1e-9
        for s in skip:
            ok &= ~np.isin(owners, [k for k, (name, _) in enumerate(self.shapes) if name == s and name])
        q = starts - p
        with np.errstate(divide='ignore', invalid='ignore'):
            t, u = (q[:, 0] * e[:, 1] - q[:, 1] * e[:, 0]) / cross, (q[:, 0] * d[1] - q[:, 1] * d[0]) / cross
        hit = t[ok & (t > -1e-9) & (u >= -1e-9) & (u <= 1 + 1e-9)]
        return min(far, float(hit.min())) if len(hit) else far

    def width(self, p):
        """The narrowest gap across a point, and the direction of that gap."""
        best = (9., (1., 0.))
        for t in np.arange(12) * math.pi / 12:
            d = np.array([math.cos(t), math.sin(t)])
            best = min(best, (self.reach(p, d, far=2.) + self.reach(p, -d, far=2.), tuple(d)))
        return best

    def ahead(self, b, part=False):
        """Free floor in front of a piece of furniture, m, at its tightest, or along its better half."""
        x, y, X, Y = b['min'][0], b['min'][1], b['max'][0], b['max'][1]
        d = np.array(AHEAD[front(self.house, b)], float)
        across = np.array([-d[1], d[0]])
        mid, half = np.array([(x + X) / 2, (y + Y) / 2]), np.array([X - x, Y - y]) / 2
        out, side = abs(half @ d), abs(half @ across)
        free = [self.reach(mid + d * out + across * s * side, d, (b['id'],), shut=True) for s in (-.85, -.4, 0, .4, .85)]
        return max(min(free[:3]), min(free[2:])) if part else min(free)

    def beside(self, b):
        """Free floor to the left and right of a piece, seen from its back, m."""
        x, y, X, Y = b['min'][0], b['min'][1], b['max'][0], b['max'][1]
        d = np.array(AHEAD[front(self.house, b)], float)
        across = np.array([-d[1], d[0]])
        mid, half = np.array([(x + X) / 2, (y + Y) / 2]), np.array([X - x, Y - y]) / 2
        # Measured along the front half, where one gets in and out.
        return [min(self.reach(mid + across * s * abs(half @ across) + d * abs(half @ d) * f, across * s, (b['id'],), shut=True) for f in (.0, .4, .8)) for s in (1, -1)]

    def stand(self, b, out=.35):
        """Where one stands to use a piece: in front of it, or beside a bed."""
        x, y, X, Y = b['min'][0], b['min'][1], b['max'][0], b['max'][1]
        d = np.array(AHEAD[front(self.house, b)], float)
        across = np.array([-d[1], d[0]])
        mid, half = np.array([(x + X) / 2, (y + Y) / 2]), np.array([X - x, Y - y]) / 2
        room = self.room[self.cell(mid)]
        tries = [mid + d * (abs(half @ d) + out)]
        if b['kind'] in ('bed', 'table', 'round table', 'island'):
            tries = [mid + across * s * (abs(half @ across) + out) for s in (1, -1)] + tries
        spots = [c for c in (self.near(p, .7, room if room >= 0 else None) for p in tries) if c is not None]
        return spots

    def ways(self, start):
        """The easiest way from a cell to every other: cost and the cell before."""
        n = 2   # every second cell is close enough for finding a way
        clear = self.clear[::n, ::n]
        shape = clear.shape
        pay = 1 + 5 * np.clip((EASY - clear) / EASY, 0, 1) ** 1.5
        ok, pay = (clear >= BODY).ravel().tolist(), pay.ravel().tolist()
        w = shape[1]
        source = (start[0] // n) * w + start[1] // n
        if not ok[source]:
            near = np.argwhere(clear >= BODY)
            if not len(near):
                return None
            source = int(near[((near - np.array(start) // n) ** 2).sum(1).argmin()] @ [w, 1])
        cost, came = {source: 0.}, {source: None}
        queue, done = [(0., source)], set()
        moves = [(w, 1.), (-w, 1.), (1, 1.), (-1, 1.), (w + 1, 1.414), (w - 1, 1.414), (-w + 1, 1.414), (-w - 1, 1.414)]
        size = len(ok)
        while queue:
            c, i = heapq.heappop(queue)
            if i in done:
                continue
            done.add(i)
            for m, k in moves:
                j = i + m
                if 0 <= j < size and ok[j] and j not in done and (k < 1.1 or ok[i + (w if m > 1 else -w)]):
                    q = c + k * .5 * (pay[i] + pay[j])
                    if q < cost.get(j, 1e9):
                        cost[j], came[j] = q, i
                        heapq.heappush(queue, (q, j))
        return Ways(self, n, w, came)


class Ways:
    def __init__(self, floor, n, w, came):
        self.floor, self.n, self.w, self.came = floor, n, w, came

    def to(self, cell):
        """Points along the way to a cell, or None when there is no way."""
        if cell is None:
            return None
        i, j = cell[0] // self.n, cell[1] // self.n
        # The coarse grid can miss the exact cell by one.
        spot = next((k for a, b in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)) for k in [(i + a) * self.w + j + b] if k in self.came), None)
        if spot is None:
            return None
        out = []
        while spot is not None:
            out.append(self.floor.low + (np.array(divmod(spot, self.w)) * self.n + .5) * STEP)
            spot = self.came[spot]
        return np.array(out[::-1])


def length(path):
    return float(np.linalg.norm(np.diff(smooth(path), axis=0), axis=1).sum()) if len(path) > 1 else 0.


def smooth(path, turns=6):
    """The same way with its grid steps rounded off."""
    p = np.array(path, float)
    for _ in range(turns):
        if len(p) < 3:
            break
        p[1:-1] = p[1:-1] * .5 + (p[:-2] + p[2:]) * .25
    return p


def walk(house):
    """Ways from the front door through the house, everyday trips, and the places where a way gets narrow."""
    from .rooms import use
    floors = [Floor(house, i) for i in range(len(levels(house)))]
    uses = [use(house, r) for r in house.rooms]
    out = dict(floors=floors, ways=[], trips=[], pinches=[], unreached=[], entrance=None)
    fronts = [o for o in floors[0].doors if o.exterior]
    if not fronts:
        out['unreached'] = [r['id'] for r in house.rooms if r['heated']]
        return out

    def rank(o):
        r = house.rooms[max(o.sides)]
        name = o.id.lower()
        return (o.kind == 'door') * 2 + (uses[max(o.sides)] == 'hall') * 2 + ('front' in name or 'entrance' in name or 'main' in name) * 3 + r['heated'] - ('terrace' in name or 'garden' in name) * 1
    entry = max(fronts, key=rank)
    out['entrance'] = entry
    stairs = [b for b in house.boxes if b['kind'] == 'stairs']
    starts = [entry.wall.point((entry.left + entry.right) / 2, 0)[:2]]
    for f in floors[1:]:
        own = [b for b in stairs if abs(b['max'][2] - f.z) < .4]
        if own:
            b = own[0]
            d = np.array(AHEAD[front(house, b)], float)
            mid, half = (np.add(b['min'][:2], b['max'][:2]) / 2), np.subtract(b['max'][:2], b['min'][:2]) / 2
            # One arrives at the back end of the stairs, and may turn there.
            starts.append(mid - d * (abs(half @ d) + .3))
        else:
            starts.append(None)
    trees = []
    for f, s in zip(floors, starts):
        c = None if s is None else f.near(s, 1.6, least=.28)
        tree = f.ways(c) if c is not None else None
        trees.append(tree)
        small = [i for i in f.members if min(np.ptp(np.array(house.rooms[i]['outline']), 0)) < .7]
        for i in f.members:
            r = house.rooms[i]
            if i in small:
                continue
            own = np.where(f.room == i, f.clear, 0)
            goal = np.unravel_index(own.argmax(), own.shape)
            way = tree.to(goal) if tree and own.max() >= BODY else None
            if way is None:
                if r['heated'] and (tree or not f.level):
                    out['unreached'].append(r['id'])
                continue
            # Go into the room, and stop there.
            here = np.array([f.room[f.cell(p)] for p in way])
            first = int(np.argmax(here == i))
            out['ways'].append(dict(level=f.level, room=r['id'], points=way[:min(len(way), first + 9)], steps=length(way)))
        # In the main rooms, go on to where things are done, and out to the garden.
        goals = [(b['id'], c) for b in house.boxes if b['kind'] in ('kitchen', 'sofa') and f.z - .5 < b['min'][2] < f.z + 1.4 for c in f.stand(b, .5)[:1]]
        for o in f.doors:
            if o.exterior and o is not entry:
                side = 1 if o.sides[0] >= 0 else -1
                goals.append((o.id, f.near(o.wall.point((o.left + o.right) / 2, 0, side * (o.wall.thickness / 2 + .2))[:2], .8)))
        for name, c in goals:
            way = tree.to(c) if tree and c is not None else None
            if way is not None and len(way) > 3:
                i = f.room[f.cell(way[-1])]
                out['ways'].append(dict(level=f.level, room=house.rooms[i]['id'] if i >= 0 else name, points=way, steps=length(way), kind='use', goal=name))
        for b in stairs:
            if abs(b['min'][2] - f.z) < .4 and tree:
                for c in f.stand(b, .4)[:1]:
                    way = tree.to(c)
                    if way is not None:
                        out['ways'].append(dict(level=f.level, room=b['id'], points=way, steps=length(way)))
    boxes = [b for b in house.boxes if b['kind']]

    def trip(name, one, other, kinds):
        f = next((f for f in floors if f.z - .5 < one['min'][2] < f.z + 1.4), None)
        if f is None:
            return None
        a = f.stand(one)
        ends = [(b, c) for b in other if f.z - .5 < b['min'][2] < f.z + 1.4 for c in f.stand(b)]
        best = None
        for s in a:
            tree = f.ways(s)
            for b, c in ends:
                way = tree.to(c) if tree else None
                if way is not None and (best is None or length(way) < best['metres']):
                    best = dict(level=f.level, name=name, start=one['id'], end=b['id'], points=way, metres=length(way), kind=kinds)
        if best:
            out['trips'].append(best)
        return best
    toilets = [b for b in boxes if b['kind'] == 'toilet']
    for b in boxes:
        if b['kind'] == 'bed' and toilets:
            trip(f'{b["id"]} to the toilet', b, toilets, 'night')
    cook = next((b for b in boxes if b['kind'] == 'kitchen'), None)
    tables = [b for b in boxes if b['kind'] in ('table', 'round table')]
    if cook and tables:
        trip('Kitchen to the table', cook, tables, 'meal')
    if cook and trees[0]:
        f = floors[0]
        for c in f.stand(cook)[:1]:
            way = trees[0].to(c)
            if way is not None:
                out['trips'].append(dict(level=0, name='Front door to the kitchen', start=entry.id, end=cook['id'], points=way, metres=length(way), kind='shopping'))
    # Narrow places. Doors have a width of their own, and one always ends up close to the furniture one goes to.
    found = []
    for way in out['ways'] + out['trips']:
        f = floors[way['level']]
        p, k = way['points'], np.arange(len(way['points'])) * .1
        for q, left in zip(p, k[-1] - k):
            if f.clear[f.cell(q)] >= NARROW / 2 + .05 or left < .6 and 'kind' in way:
                continue
            if any(abs((q - o.wall.a) @ o.wall.left) < o.wall.thickness / 2 + .3 and o.left - .1 < (q - o.wall.a) @ o.wall.along < o.right + .1 for o in f.doors):
                continue
            gap, d = f.width(q)
            if gap < NARROW - .015:
                found.append((gap, way['level'], q, d))
    for gap, level, q, d in sorted(found, key=lambda v: v[0]):
        if all(l != level or np.linalg.norm(q - p['at']) > .9 for p in out['pinches'] for l in [p['level']]):
            f, d = floors[level], np.array(d)
            a, b = f.reach(q, d, far=2.), f.reach(q, -d, far=2.)
            i = f.room[f.cell(q)]
            names = []
            for t, way in ((a, d), (b, -d)):
                p = q + way * (t + .03)
                names.append(next((n for n, s in f.shapes if n and inside(s, *p)), 'a wall'))
            out['pinches'].append(dict(level=level, at=q, width=gap, ends=(q + d * a, q - d * b), between=names, room=house.rooms[i]['id'] if i >= 0 else ''))
    return out

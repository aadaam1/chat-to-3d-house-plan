"""Walls from measured rooms. A wall is what lies between two rooms, or between a room and the air."""
import copy
import math

import numpy as np

from .house import House, HouseError, inside, polygon_area
from .scan import OUTSIDE, side_of
from .scan_stairs import boxes_of

THICK = 1.  # Faces farther apart than this are not two sides of one wall, m.
SHORT = .5  # What is left of a side between two walls, such as the end of a partition, m.


class Piece:
    """A straight stretch of wall: ends of its centreline, thickness, and whether it is an outside wall."""

    def __init__(self, a, b, thick, outer, out=None):
        self.a, self.b, self.thick, self.outer, self.out = np.array(a, float), np.array(b, float), thick, outer, out

    @property
    def u(self):
        return (self.b - self.a) / np.linalg.norm(self.b - self.a)

    @property
    def long(self):
        return float(np.linalg.norm(self.b - self.a))


def less(spans, a, b):
    """Stretches with one part taken out."""
    return [(p, q) for s, e in spans for p, q in ((s, min(e, a)), (max(s, b), e)) if q - p > 1e-6]


def pieces(rooms, thickness):
    sides = [(n, i, *side_of(r['corners'], i), r['sides'][i]['how'] == 'open') for n, r in enumerate(rooms) for i in range(len(r['corners']))]
    free, out, notes = {k: [(0., s[4])] for k, s in enumerate(sides)}, [], []
    near = []
    for k, (n, i, a, u, long, o, gone) in enumerate(sides):
        for m, (n2, j, b, w, wide, _, gone2) in enumerate(sides):
            if m <= k or u @ w > -.97:
                continue
            ends = sorted(((b - a) @ u, (b + w * wide - a) @ u))
            low, high = max(0, ends[0]), min(long, ends[1])
            if high - low < .1:
                continue
            gap = float((b + w * ((a + u * (low + high) / 2 - b) @ w) - a) @ o)
            if -.03 < gap < THICK:
                near.append((max(gap, 0), k, m, low, high))
    for gap, k, m, low, high in sorted(near):
        n, i, a, u, long, o, gone = sides[k]
        n2, j, b, w, wide, _, gone2 = sides[m]
        for p, q in [(max(low, s), min(high, e)) for s, e in free[k] if min(high, e) - max(low, s) > .05]:
            free[k] = less(free[k], p, q)
            ends = sorted(((a + u * p - b) @ w, (a + u * q - b) @ w))
            free[m] = less(free[m], *ends)
            # A short block that is thicker than long is a lump at a corner, not a wall.
            if gone or gone2 or gap < .03 or q - p < min(.35, gap):
                if gap < .03 and not (gone or gone2):
                    notes.append(f'{rooms[n]["id"]} side {i + 1} and {rooms[n2]["id"]} side {j + 1} touch, so no wall was drawn between them')
                continue
            across = [a + u * s for s in (p, q)]
            over = [b + w * ((c - b) @ w) for c in across]
            out.append(Piece((across[0] + over[0]) / 2, (across[1] + over[1]) / 2, gap, False))
    for k, (n, i, a, u, long, o, gone) in enumerate(sides):
        if gone:
            continue
        whole = len(free[k]) == 1 and free[k][0][1] - free[k][0][0] > long - .01
        for p, q in free[k]:
            if q - p < (.35 if whole else SHORT):
                continue
            out.append(Piece(a + u * p + o * thickness / 2, a + u * q + o * thickness / 2, thickness, True, o))
    return out, notes


def merged(parts, rooms):
    """Stretches of one wall that go on behind a partition or past a corner become one wall."""
    done = []
    free = lambda c: not any(inside([tuple(p) for p in r['corners']], np.array([c[0]]), np.array([c[1]]))[0] for r in rooms)
    for w in sorted(parts, key=lambda q: (-q.thick, -q.long)):
        joined = True
        while joined:
            joined = False
            for v in done:
                if v.outer != w.outer or abs(v.u @ w.u) < .999 or not w.outer and abs(v.thick - w.thick) > .07 or w.outer and v.out @ w.out < .9:
                    continue
                side = np.array([-v.u[1], v.u[0]])
                off = ((w.a + w.b) / 2 - v.a) @ side
                if abs(off) > (.35 if w.outer else .06):
                    continue
                s = sorted(((w.a - v.a) @ v.u, (w.b - v.a) @ v.u))
                gap = max(s[0] - v.long, -s[1])
                if gap > (1. if w.outer else .6):
                    continue
                if gap > .02:
                    c = v.a + v.u * (v.long + gap / 2 if s[0] >= v.long else -gap / 2)
                    # Not across a room, and not through a wall that runs on past both.
                    if not free(c) or not w.outer and any(q is not v and abs(q.u @ v.u) < .3 and abs((c - q.a) @ [-q.u[1], q.u[0]]) < q.thick / 2 + .1 and -.05 < (c - q.a) @ q.u - v.thick < q.long - 2 * v.thick for q in done):
                        continue
                # The longer stretch says where the wall stands. An outside wall keeps to its outermost face.
                shift = off * w.long / (w.long + v.long) if not w.outer else (off if off * (side @ w.out) > 0 else 0)
                low, high, u, a = min(0, s[0]), max(v.long, s[1]), v.u, v.a + side * shift
                thick = v.thick if w.outer else (v.thick * v.long + w.thick * w.long) / (v.long + w.long)
                w = Piece(a + u * low, a + u * high, thick, w.outer, w.out)
                done.remove(v)
                joined = True
                break
        done.append(w)
    return done


def corners(walls):
    """Let walls meet: one runs on to the outer corner, the other stops at its face."""
    ends = []
    for k, w in enumerate(walls):
        for end in (0, 1):
            tip, u = (w.a, -w.u) if end == 0 else (w.b, w.u)
            best = None
            for m, v in enumerate(walls):
                if m == k or abs(v.u @ u) > .5:
                    continue
                go = np.linalg.solve(np.array([u, -v.u]).T, v.a - tip)
                reach = v.thick / 2 + .25
                past = max(-go[1], go[1] - v.long)
                if -reach - .05 < go[0] < reach + (w.thick if v.outer and w.outer else 0) and past < w.thick / 2 + .3 and (best is None or abs(go[0]) < abs(best[0])):
                    best = go[0], m, past > -(w.thick / 2 + .12)
            if best:
                go, m, corner = best
                v = walls[m]
                # At a corner the thicker wall, or the first one, goes round the outside.
                first = corner and (w.thick, -k) > (v.thick, -m)
                ends.append((k, end, u * (go + v.thick / 2 * (1 if first else -1))))
    for k, end, d in ends:
        w = walls[k]
        if end == 0:
            w.a = w.a + d
        else:
            w.b = w.b + d
    return [w for w in walls if w.long > .05]


def walls_of(level, thickness):
    parts, notes = pieces(level['rooms'], thickness)
    return corners(merged(parts, level['rooms'])), notes


def openings_of(level, walls, notes):
    """Put each opening into its wall. One that was given from both sides counts once."""
    out = {}
    for r in level['rooms']:
        for o in r['openings']:
            a, u, long, way = side_of(r['corners'], o['side'] - 1)
            c, wide = a + u * (o['from'] + o['to']) / 2, o['to'] - o['from']
            best = None
            for k, w in enumerate(walls):
                if abs(w.u @ u) < .97:
                    continue
                s, d = (c - w.a) @ w.u, (w.a + w.u * ((c - w.a) @ w.u) - c) @ way
                if -.1 < s < w.long + .1 and -.1 < d < w.thick / 2 + .4 and (best is None or d < best[0]):
                    best = d, k, s
            if best is None:
                notes.append(f'{o["id"] or o["kind"]} in {r["id"]}: no wall was drawn there, so it was left out')
                continue
            _, k, s = best
            new = dict(id=o['id'] or f'{o["kind"].capitalize()} {r["id"]} {o["side"]}', kind=o['kind'], at=s, width=wide, sill=o['sill'], head=o['head'], rooms=[r['id']])
            twin = next((q for q in out.get(k, []) if abs(q['at'] - s) < (q['width'] + wide) / 4 and r['id'] not in q['rooms']), None)
            if twin:
                notes.append(f'{twin["id"]} was measured from both sides: {twin["width"]:.2f} and {wide:.2f} m wide' + ('. That is too far apart. Look at both room sheets, and give only the clear one' if abs(twin["width"] - wide) > .05 else ''))
                twin.update(at=(twin['at'] + s) / 2, width=(twin['width'] + wide) / 2, head=(twin['head'] + o['head']) / 2, rooms=[*twin['rooms'], r['id']])
            else:
                out.setdefault(k, []).append(new)
    return out


def write_house(name, levels, thickness, site, first=0., stairs=(), above=None):
    """A house file from measured levels, and the stairs that begin on them. above is the floor over the last one, if there is one. Gives the data, and what a person has to know about it."""
    r3 = lambda v: round(float(v), 3)
    thick, notes = thickness or OUTSIDE, []
    levels = sorted((v for v in levels if v['rooms']), key=lambda v: v['floor'])
    rooms, walls, count = [], [], 0
    usual = [r['height'] for v in levels for r in v['rooms'] if r['height']]
    for n, v in enumerate(levels):
        base = v['floor'] - first
        for r in v['rooms']:
            if not r['height']:
                notes.append(f'{r["id"]}: no ceiling was seen, so its height is a guess')
            # Under a floor it is the underside of stairs that slopes, not a roof.
            under = [f for s in stairs if s['from'] == v['id'] for f in s['flights'] if inside([tuple(c) for c in r['corners']], *(np.array([(f['min'][i] + f['max'][i]) / 2]) for i in (0, 1)))[0]]
            if (r['slopes'] or 0) > .25 and not under:
                notes.append(f'{r["id"]}: {r["slopes"]:.0%} of its ceiling slopes. Its height here is the flat part. Draw the roof by hand and set open_to_roof')
            rooms.append(dict(id=r['id'], outline=[[r3(x), r3(y)] for x, y in r['corners']], height=r3(r['height'] or (np.median(usual) if usual else 2.5)), **({'floor': r3(base)} if abs(base) > .001 else {})))
        up = max(r['height'] or 2.4 for r in v['rooms'])
        top = levels[n + 1]['floor'] - first if n + 1 < len(levels) else max(base + up + .02, above - first if above is not None else 0)
        own, said = walls_of(v, thick)
        notes += said
        holes = openings_of(v, own, notes)
        for k, w in enumerate(own):
            count += 1
            ready = []
            for o in sorted(holes.get(k, []), key=lambda q: q['at']):
                left, right = max(.02, o['at'] - o['width'] / 2), min(w.long - .02, o['at'] + o['width'] / 2)
                ready.append(dict(id=o['id'], kind=o['kind'], at=r3((left + right) / 2), width=r3(right - left - .001), sill=r3(max(base, o['sill'] - first) if o['kind'] == 'window' else base), head=r3(min(top - .03, o['head'] - first))))
            walls.append(dict(id=f'{"Outside" if w.outer else "Inner"} wall {count}', **{'from': [r3(q) for q in w.a], 'to': [r3(q) for q in w.b]}, thickness=r3(w.thick), top=r3(top), **({'base': r3(base)} if abs(base) > .001 else {}), openings=ready))
    pts = np.array([p + s * np.array([-w.u[1], w.u[0]]) * w.thick / 2 for v in levels for w in walls_of(v, thick)[0] for p in (w.a, w.b) for s in (1, -1)])
    (x, y), (X, Y) = pts.min(0), pts.max(0)
    last = max(w['top'] for w in walls)
    given = {k: q for k, q in (site or {}).items() if q is not None}
    if len(given) < 3:
        notes.append('The place or the compass direction is not known yet. Set site before any light or heat is calculated')
    if not thickness:
        notes.append(f'Outside walls are drawn {thick:g} m thick. That is a guess. Measure one at a window or door')
    notes.append('The roof was not scanned. A flat lid stands in its place')
    data = dict(format=2, name=name, notes='Measured with a phone. ' + '. '.join(notes) + '.', site=dict(latitude=50, longitude=10, bearing=0) | given, rooms=rooms, walls=walls,
                surfaces=[dict(id='Lid in place of the roof', roof=True, points=[[r3(a), r3(b), r3(last)] for a, b in ((x, y), (X, y), (X, Y), (x, Y))])])
    own = [s for s in stairs if s['from'] in [v['id'] for v in levels]]
    if own:
        data['boxes'] = [b for key in dict.fromkeys((s['from'], s['to']) for s in own) for b in boxes_of([s for s in own if (s['from'], s['to']) == key], first)]
        said = [f'Stairs {s["from"]} to {s["to"]}: {t}' for s in own for t in s['notes']]
        notes += said
        data['notes'] += ''.join(f' {t}.' for t in said)
    House(copy.deepcopy(data))
    return data, notes

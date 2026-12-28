"""Where the sun reaches outdoors: the garden, a terrace, a roof. Plain geometry, so it needs neither Radiance nor a weather file."""
import math

import numpy as np

from .house import inside
from .scene import faces, rotation

DAYS = {'21 March': 0., '21 June': 23.44, '21 December': -23.44}


def solids(house):
    """Everything outdoors that throws a shadow, as (points, unit normal), in house axes."""
    out = []
    indoors = {b['id'] for b in house.boxes if any(inside(r['outline'], (b['min'][0] + b['max'][0]) / 2, (b['min'][1] + b['max'][1]) / 2) for r in house.rooms)}
    for f in faces(house):
        if f.kind in ('floor', 'ceiling', 'glass', 'frame') or f.kind == 'box' and f.owner in indoors:
            continue
        p = np.array(f.points, float)
        after = np.roll(p, -1, 0)
        n = np.cross(p, after).sum(0)
        size = np.linalg.norm(n)
        if size > 2e-3:
            out.append((p, n / size))
    return out


def reach(house, points, directions, leafless=None, found=None):
    """Share of direct sun that arrives at each point from each direction, from 0 to 1, in house axes.
    leafless(tree) says for which directions that tree stands bare."""
    points, d = np.asarray(points, float), np.asarray(directions, float)
    lit = np.ones((len(points), len(d)))
    for p, n in found or solids(house):
        slant = d @ n
        ahead = np.abs(slant) > 1e-6
        t = np.full(lit.shape, -1.)
        t[:, ahead] = ((p[0] - points) @ n)[:, None] / slant[ahead]
        i, j = np.nonzero((t > .02) & (lit > 0))
        if not len(i):
            continue
        at = points[i] + d[j] * t[i, j, None]
        # Seen along its longest axis the face is a flat outline, and a point is in or out of it.
        keep = [k for k in range(3) if k != np.argmax(np.abs(n))]
        x, y, inner = at[:, keep[0]], at[:, keep[1]], np.zeros(len(i), bool)
        for a, b in zip(p[:, keep], np.roll(p, -1, 0)[:, keep]):
            if a[1] != b[1]:
                inner ^= ((a[1] > y) != (b[1] > y)) & (x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0])
        lit[i[inner], j[inner]] = 0
    for tree in house.trees:
        to = np.array(tree['centre'], float) - points
        ahead = to @ d.T
        hit = (ahead > 0) & ((to ** 2).sum(1)[:, None] - ahead ** 2 < tree['radius'] ** 2)
        lit = np.where(hit, np.minimum(lit, np.where(leafless(tree) if leafless else False, tree['bare'], tree['in_leaf'])), lit)
    return lit


def sun_day(house, lean, minutes=10):
    """Directions to the sun through one day, in house axes, for a tilt of the earth in degrees."""
    lat, tilt = math.radians(house.site['latitude']), math.radians(lean)
    angle = np.radians(np.arange(-180 + minutes / 8, 180, minutes / 4))
    way = np.c_[-math.cos(tilt) * np.sin(angle), math.cos(lat) * math.sin(tilt) - math.sin(lat) * math.cos(tilt) * np.cos(angle),
                math.sin(lat) * math.sin(tilt) + math.cos(lat) * math.cos(tilt) * np.cos(angle)]
    # Below 2 degrees, hills and neighbours nearly always hide it.
    return way[way[:, 2] > math.sin(math.radians(2))] @ rotation(house.site['bearing'])


def bare(tree, day):
    return {'21 March': 3, '21 June': 6, '21 December': 12}[day] not in tree['leaf_months']


def sun_hours(house, points, minutes=10):
    """Hours of direct sun on a clear day at each point, for three days of the year."""
    out, found = {}, solids(house)
    for day, lean in DAYS.items():
        d = sun_day(house, lean, minutes)
        if not len(d):
            out[day] = np.zeros(len(points))
            continue
        out[day] = reach(house, points, d, lambda t: bare(t, day), found).sum(1) * minutes / 60
    return out


def ground(house, step=.5, around=9.):
    """A grid of points on the ground and the terraces around the house, leaving out what is built on. Returns the points and which cells are open."""
    ends = np.array([p[:2] for w in house.walls for p in (w.a, w.b)])
    low, high = np.floor(ends.min(0) - around), np.ceil(ends.max(0) + around)
    x, y = np.arange(low[0] + step / 2, high[0], step), np.arange(low[1] + step / 2, high[1], step)
    across, up = np.meshgrid(x, y)
    flat = np.c_[across.ravel(), up.ravel()]
    open_ = np.array([not any(inside(r['outline'], *p) for r in house.rooms) for p in flat])
    tall = np.full(len(flat), float(house.site['ground_level']))
    for s in house.surfaces:
        # On a terrace the sun counts on top of it, and not on the soil below.
        p = np.asarray(s['points'], float)
        if not s['roof'] and np.ptp(p[:, 2]) < .05:
            tall = np.where(inside(p[:, :2], *flat.T), np.maximum(tall, p[:, 2].max()), tall)
    for b in house.boxes:
        # Sheds are built on too. Benches and planters are not.
        if b['max'][2] - house.site['ground_level'] > 1.8:
            open_ &= ~((flat > np.array(b['min'][:2])) & (flat < np.array(b['max'][:2]))).all(1)
    for n in house.neighbours:
        open_ &= ~inside(n['outline'], *flat.T)
    return np.c_[flat, tall + .1], open_, (len(y), len(x)), low, step

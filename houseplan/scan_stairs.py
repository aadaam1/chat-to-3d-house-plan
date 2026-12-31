"""Stairs from a scan. The phone's own way between two floors says where a stair is, and level surfaces under it are its steps."""
import numpy as np

try:
    from scipy import ndimage
    from scipy.spatial import cKDTree
except ImportError:
    pass

BESIDE = .9  # How far from the way of the phone a step may lie, m.
RISE = .11, .27  # Heights between two steps, m.
GOING = .14, .45  # Depths of a step, m.
DEEP = .5  # A step deeper than this both ways is a landing, m.
TRIM = .035  # A surface shows this much less at each side than there is, m.
FACES = {(0, 1): 'west', (0, -1): 'east', (1, 1): 'south', (1, -1): 'north'}  # The side a flight begins at, by the way it climbs.


def climbs(eyes, tall, low, high):
    """Stretches in which someone went from one floor to the other, as places of the feet."""
    out = []
    for e in eyes:
        feet = np.c_[e[:, :2], e[:, 2] - tall]
        end = np.where(feet[:, 2] < low + .4, -1, np.where(feet[:, 2] > high - .4, 1, 0))
        k = np.flatnonzero(end)
        for i, j in zip(k, k[1:]):
            if end[i] != end[j]:
                out.append(feet[max(0, i - 40):j + 40])
    return out


def treads(cloud, way, low, high):
    """Level surfaces beside the way, one for each height: its height and its edges."""
    m = (cloud.n[:, 2] > .93) & (cloud.p[:, 2] > low + .06) & (cloud.p[:, 2] < high - .06) & (cloud.p[:, :2] > way[:, :2].min(0) - BESIDE).all(1) & (cloud.p[:, :2] < way[:, :2].max(0) + BESIDE).all(1)
    p = cloud.p[m]
    if len(p) < 50:
        return []
    p = p[cKDTree(way).query(p, distance_upper_bound=BESIDE)[0] < BESIDE]
    row = np.floor((p[:, 2] - low) / .01).astype(int)
    area = np.zeros(int((high - low) / .01) + 2)
    for k in np.unique(row):
        area[k] = len(np.unique(np.floor(p[row == k, :2] / .03).astype(int), axis=0)) * .0009
    area, out = np.convolve(area, np.ones(3), 'same'), []
    while area.max() > .08:
        k = int(area.argmax())
        area[max(0, k - 9):k + 10] = 0
        q = p[np.abs(p[:, 2] - low - (k + .5) * .01) < .03]
        cell = np.floor(q[:, :2] / .05).astype(int)
        cell -= cell.min(0) - 1
        grid = np.zeros(cell.max(0) + 2, bool)
        grid[tuple(cell.T)] = True
        # The top of a thin wall or a rail beside a step is not part of it.
        broad = ndimage.binary_opening(grid, np.ones((3, 3)))
        name, _ = ndimage.label(broad if broad.any() else grid, np.ones((3, 3)))
        name = name[tuple(cell.T)]
        size = [len(np.unique(cell[name == g], axis=0)) for g in range(1, name.max() + 1)]
        q = q[name == 1 + int(np.argmax(size))]
        q = q[np.abs(q[:, 2] - np.median(q[:, 2])) < .02]
        if max(size) * .0025 > .07:
            a, b = np.percentile(q[:, :2], (2, 98), axis=0)
            out.append(dict(z=float(np.median(q[:, 2])), a=a, b=b, wide=b - a, mid=(a + b) / 2))
    return sorted(out, key=lambda t: t['z'])


def flight(own, low, high):
    """A straight flight through two or more steps, from the level below to the one above. None when they do not lie in a line."""
    if len(own) < 2:
        return None
    z = np.array([t['z'] for t in own])
    rise = np.median(np.diff([low, *z, high]))
    if not RISE[0] < rise < RISE[1]:
        return None
    count = max(len(own) + 1, round((high - low) / rise))
    at = np.round((z - low) / (high - low) * count).astype(int)
    if len(set(at)) < len(at) or at[0] < 1 or at[-1] >= count:
        return None
    mid = np.array([t['mid'] for t in own])
    slope = [np.polyfit(at, mid[:, k], 1) for k in (0, 1)]
    axis = int(abs(slope[1][0]) > abs(slope[0][0]))
    going, first = slope[axis]
    off = np.abs(mid[:, axis] - first - going * at).max()
    if not GOING[0] < abs(going) < GOING[1] or off > .07 or min(t['b'][1 - axis] for t in own) - max(t['a'][1 - axis] for t in own) < .15:
        return None
    way = int(np.sign(going))
    ends = first + going * .5, first + going * (count - .5)
    # A step that was seen in part does not say how wide the flight is.
    whole = [t for t in own if t['wide'][1 - axis] > .8 * max(q['wide'][1 - axis] for q in own)]
    side = [float(np.median([t[k][1 - axis] for t in whole])) + d for k, d in (('a', -TRIM), ('b', TRIM))]
    a, b = np.zeros(2), np.zeros(2)
    a[axis], b[axis] = min(ends), max(ends)
    a[1 - axis], b[1 - axis] = side
    rises = np.diff([low, *z, high]) / np.diff([0, *at, count])
    return dict(faces=FACES[axis, way], min=[*a, low], max=[*b, high], steps=int(count), seen=len(own), rise=float((high - low) / count), going=float(abs(going)), width=side[1] - side[0], uneven=float(np.ptp(rises)), sure=round(max(.01, float(off)), 3))


def straight(own, low, high):
    """Cut a run of steps into straight flights, longest first. What is left turns."""
    # One surface among the steps may be something else, such as a box that stands there.
    whole = flight(own, low, high) or next((f for i in range(len(own)) if len(own) > 3 and (f := flight(own[:i] + own[i + 1:], low, high))), None)
    if whole:
        return [whole], []
    for n in range(len(own) - 1, 1, -1):
        for i in range(len(own) - n + 1):
            bottom, top = own[i - 1]['z'] if i else low, own[i + n]['z'] if i + n < len(own) else high
            got = flight(own[i:i + n], bottom, top)
            if got:
                a, b = straight(own[:i], low, bottom) if i else ([], []), straight(own[i + n:], top, high) if i + n < len(own) else ([], [])
                return a[0] + [got] + b[0], a[1] + b[1]
    return [], own


def stairs(cloud, levels, eyes):
    """Every stair someone walked between two neighbouring levels."""
    out = []
    up = np.concatenate(eyes)[:, 2]
    near = np.concatenate([(up - v['floor'])[(up - v['floor'] > 1) & (up - v['floor'] < 1.9)] for v in levels])
    if not len(near):
        return out
    tall = float(np.median(near))
    for v, w in zip(levels, levels[1:]):
        low, high = v['floor'], w['floor']
        ways = climbs(eyes, tall, low, high)
        # Ways that keep close to each other went over the same stair.
        groups = []
        for q in ways:
            mid = q[np.abs(q[:, 2] - (low + high) / 2).argmin(), :2]
            own = next((g for g in groups if np.linalg.norm(g[0] - mid) < 1.5), None)
            if own:
                own[1].append(q)
            else:
                groups.append((mid, [q]))
        for _, g in groups:
            found = dict(**{'from': v['id'], 'to': w['id']}, flights=[], landings=[], turning=[], notes=[])
            steps = treads(cloud, np.concatenate(g), low, high)
            run, base = [], low
            flat = [low, high, *(t['z'] for t in steps if t['wide'].min() >= DEEP)]
            steps = [t for t in steps if t['wide'].min() >= DEEP or min(abs(t['z'] - z) for z in flat) > RISE[0]]
            for t in [*steps, None]:
                if t is not None and t['wide'].min() < DEEP:
                    run.append(t)
                    continue
                top = t['z'] if t else high
                if run:
                    flights, turning = straight(run, base, top)
                    found['flights'] += flights
                    found['turning'] += [dict(min=[*(q['a'] - TRIM), q['z'] - .04], max=[*(q['b'] + TRIM), q['z']]) for q in turning]
                    run = []
                if t:
                    found['landings'].append(dict(min=[*(t['a'] - TRIM), t['z'] - .1], max=[*(t['b'] + TRIM), t['z']]))
                    base = t['z']
            finish(found, low, high)
            out.append(found)
    return out


def finish(found, low, high):
    """Let landings reach the flights, and say what a person has to know."""
    say = found['notes'].append
    for q in found['landings']:
        for f in found['flights']:
            axis, up = (0 if f['faces'] in ('west', 'east') else 1), f['faces'] in ('west', 'south')
            starts, ends = abs(f['min'][2] - q['max'][2]) < .02, abs(f['max'][2] - q['max'][2]) < .02
            if not (starts or ends):
                continue
            edge = f['max' if up == ends else 'min'][axis]
            side = 'min' if up == ends else 'max'
            if abs(q[side][axis] - edge) < .3:
                q[side][axis] = min(q[side][axis], edge) if side == 'min' else max(q[side][axis], edge)
    if not found['flights'] and not found['turning']:
        say('someone walked between them, but no steps were seen')
        return
    unseen = sum(f['steps'] - 1 - f['seen'] for f in found['flights'])
    if unseen:
        say(f'{unseen} step{"s were" if unseen > 1 else " was"} not seen and drawn from the others')
    if found['turning']:
        say(f'{len(found["turning"])} step{"s turn" if len(found["turning"]) > 1 else " turns"} or stand alone. They are drawn as plain boards')
    for f in found['flights']:
        if f['uneven'] > .03:
            say(f'the steps of one flight differ by {f["uneven"] * 100:.0f} cm in height')


def boxes_of(found, first=0.):
    """What a house file holds of the stairs from one level to the next."""
    r3, out = lambda p: [round(float(v), 3) for v in p], []
    drop = lambda p: r3([*p[:2], p[2] - first])
    for n, s in enumerate(found):
        name = f'Stairs {s["from"]} to {s["to"]}' + (f' {n + 1}' if len(found) > 1 else '')
        many = len(s['flights']) > 1
        out += [dict(id=name + (f', flight {k + 1}' if many else ''), kind='stairs', faces=f['faces'], steps=f['steps'], min=drop(f['min']), max=drop(f['max'])) for k, f in enumerate(s['flights'])]
        for what in ('landings', 'turning'):
            out += [dict(id=f'{name}, {"landing" if what == "landings" else "turning step"} {k + 1}', min=drop(q['min']), max=drop(q['max'])) for k, q in enumerate(s[what])]
    return out

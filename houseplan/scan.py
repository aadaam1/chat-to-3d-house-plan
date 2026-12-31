"""A house that stands already: from recordings of a phone with LiDAR to a house file.

Code finds where the phone was, where the surfaces are and how sure that is. Which surface is a wall and which a cupboard, and
where one room ends, is said by whoever looks at the pictures, roughly. Code then puts every side on the surface that was measured.
"""
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import shape
from .house import HouseError, crosses, edge_distance, inside, polygon_area
from .path import Bend, Path as Route, middle, thin, workers
from .recording import Recording, move, picture, ready
from .scan_stairs import stairs

REACH = .3  # How far from the rough line a wall is looked for, m.
OUTSIDE = .4  # Thickness of outside walls until someone measures one, m.
KINDS = 'window', 'door', 'open'
FILE = dict(format=1, recordings=[], meet=[], levels=[], tape=[], outside_wall=None, site=dict(latitude=None, longitude=None, bearing=None), notes='')
LEVEL = dict(id=None, floor=None, ceiling=None, band=None, cellar=False, rooms=[])
CLOSE = .08  # The same for sides named in near, m.
ASKEW = 1.5  # A side slants when it is turned by more than this, in degrees.
FEW = .2  # Less of a wall than this in view leaves a doubt.
ROOM = dict(id=None, corners=None, open=[], near=[], given=[], openings=[])
OPENING = dict(id=None, side=None, **{'from': None, 'to': None}, kind='window', sill=None, head=None)
TAPE = dict(room=None, m=None, what='', **{'from': None, 'to': None})


def scan_file(house):
    return house.with_name(f'{house.stem} scan.json')


def scan_folder(house):
    return house.with_name(f'{house.stem} scan')


# The scan file

def _fill(raw, spec, where):
    if not isinstance(raw, dict):
        raise HouseError(f'{where}: expected an object')
    if unknown := sorted(set(raw) - set(spec)):
        raise HouseError(f'{where}: unknown {", ".join(unknown)}. Accepted: {", ".join(spec)}')
    return json.loads(json.dumps(spec)) | raw


def _real(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise HouseError(f'{where}: expected a number, found {v!r}')
    return float(v)


def template(house, folder):
    """A scan file with every recording found in a folder."""
    file, folder = scan_file(house), Path(folder)
    if file.exists():
        raise HouseError(f'{file.name} already exists')
    found = sorted({p.parent for p in folder.rglob('odometry.csv')}) if folder.is_dir() else []
    if not found:
        raise HouseError(f'{folder}: no recordings in it. Look for folders with an odometry.csv, as the Stray Scanner app makes them')
    def near(p):
        try:
            return Path(os.path.relpath(p.resolve(), file.parent.resolve())).as_posix()
        except ValueError:  # Another drive on Windows.
            return str(p.resolve())
    data = FILE | dict(recordings=[dict(id=f'recording {i + 1}', folder=near(p)) for i, p in enumerate(found)])
    file.write_text(pretty(data), encoding='utf-8')
    return file, found


def pretty(data):
    """One room, opening or recording to a line, so that a person can read it."""
    def show(v, pad):
        flat = json.dumps(v, ensure_ascii=False)
        if not isinstance(v, (dict, list)) or len(flat) < 130 and not (pad < 4 and v):
            return flat
        gap, items = ' ' * (pad + 2), v.items() if isinstance(v, dict) else v
        body = [f'{json.dumps(k, ensure_ascii=False)}: {show(q, pad + 2)}' for k, q in items] if isinstance(v, dict) else [show(q, pad + 2) for q in items]
        ends = '{}' if isinstance(v, dict) else '[]'
        return ends[0] + '\n' + ',\n'.join(gap + b for b in body) + '\n' + ' ' * pad + ends[1]
    return show(data, 0) + '\n'


def read_scan(house):
    file = scan_file(house)
    if not file.exists():
        raise HouseError(f'{file.name} does not exist yet. Start it with: scan {house.name} --template FOLDER')
    try:
        data = _fill(json.loads(file.read_text(encoding='utf-8')), FILE, file.name)
    except json.JSONDecodeError as err:
        raise HouseError(f'{file.name}: not valid JSON at line {err.lineno}, {err.msg}') from None
    if data['format'] != 1:
        raise HouseError(f'{file.name}: format {data["format"]} is not supported, expected 1')
    if not data['recordings']:
        raise HouseError(f'{file.name}: no recordings')
    data['recordings'] = [_fill(r, dict(id=None, folder=None), 'recording') for r in data['recordings']]
    names = [str(r['id']) for r in data['recordings']]
    for pair in data['meet']:
        if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(q, str) or q.count('/') != 1 or q.split('/')[0] not in names or not q.split('/')[1].removesuffix('.jpg').isdigit() for q in pair) or pair[0].split('/')[0] == pair[1].split('/')[0]:
            raise HouseError(f'{file.name}: meet holds pairs of pictures from two recordings taken at about the same place, such as ["{names[0]}/000120.jpg", "{names[-1]}/004500.jpg"]')
    data['site'] = _fill(data['site'], FILE['site'], 'site')
    data['levels'] = [_fill(v, LEVEL, f'level {i + 1}') for i, v in enumerate(data['levels'])]
    for v in data['levels']:
        v['rooms'] = [_fill(r, ROOM, f'room {i + 1}') for i, r in enumerate(v['rooms'])]
        for r in v['rooms']:
            where = f'room {r["id"]}'
            if not r['id'] or not isinstance(r['corners'], list) or len(r['corners']) < 3:
                raise HouseError(f'{where}: give an id and at least three corners, in order around the room')
            r['corners'] = [[_real(c, where) for c in p] for p in r['corners']]
            if any(len(p) != 2 for p in r['corners']) or crosses([tuple(p) for p in r['corners']]) or abs(polygon_area(r['corners'])) < .2:
                raise HouseError(f'{where}: its corners cross or enclose nothing. List them in order around the room, as [x, y]')
            n = len(r['corners'])
            r['openings'] = [_fill(o, OPENING, f'{where}, opening {i + 1}') for i, o in enumerate(r['openings'])]
            for s in [*r['open'], *r['near'], *r['given'], *(o['side'] for o in r['openings'])]:
                if s not in range(1, n + 1):
                    raise HouseError(f'{where}: there is no side {s}. Side 1 runs from the first corner to the second, and this room has {n}')
            for o in r['openings']:
                for k in ('from', 'to'):
                    _real(o[k], f'{where}, opening {o["id"]} {k}')
                if o['kind'] not in KINDS or o['to'] <= o['from']:
                    raise HouseError(f'{where}, opening {o["id"]}: kind is {", ".join(KINDS)}, and "to" lies beyond "from"')
    names = [r['id'] for v in data['levels'] for r in v['rooms']]
    openings = [o['id'] for v in data['levels'] for r in v['rooms'] for o in r['openings'] if o['id']]
    for what, ids in (('room', names), ('opening', openings), ('recording', [r['id'] for r in data['recordings']])):
        if twice := sorted({i for i in ids if ids.count(i) > 1}):
            raise HouseError(f'{file.name}: {what} {", ".join(map(str, twice))} appears more than once')
    data['tape'] = [_fill(t, TAPE, 'tape') for t in data['tape']]
    return data


# From recordings to surfaces

def recordings(house, data):
    base = scan_file(house).parent
    return [Recording(str(r['id']), base / r['folder']) for r in data['recordings']]


class Cloud:
    """Every surface that was seen, on plan axes: X and Y along the walls, Z up, 0 at the lowest floor."""

    def __init__(self, points, normals, piece, times):
        self.p, self.n, self.piece, self.times = points, normals, piece, times

    @classmethod
    def load(cls, folder):
        file = folder / 'surfaces.npz'
        if not file.exists():
            raise HouseError('The recordings have not been worked through yet. Run scan without anything behind it first')
        with np.load(file) as z:
            return cls(z['p'], z['n'].astype(np.float32) / 127, z['piece'], z['times'])

    def save(self, folder):
        np.savez(folder / 'surfaces.npz', p=self.p.astype(np.float32), n=np.round(self.n * 127).astype(np.int8), piece=self.piece, times=self.times)


def work(house, data, say=print):
    """The slow part: the path of the phone, and every surface on common axes."""
    ready()
    folder = scan_folder(house)
    folder.mkdir(exist_ok=True)
    recs = recordings(house, data)
    told = dict(recordings=[r.report() for r in recs])
    for r, t in zip(recs, told['recordings']):
        r.mended = r.repair()
    say('Reading the videos')
    route = Route(recs, folder / 'pictures', say)
    say('Looking for places seen twice')
    route.again()
    groups = route.join()
    if not route.links:
        say('  None. The path stays as the phone had it, and nothing says how far it drifted')
    say('Bending the path')
    bends = []
    for g in groups:
        own = [((g.index(a[0]), a[1]), (g.index(b[0]), b[1]), *q) for a, b, *q in route.links if a[0] in g and b[0] in g]
        bends.append(Bend([recs[k] for k in g], own))
        t = bends[-1].run()
        told.setdefault('path', dict(places=0, kept_out=0, flat=0., moved={}))
        for k in ('places', 'kept_out'):
            told['path'][k] += t[k]
        told['path']['flat'] = max(told['path']['flat'], t['flat'])
        told['path']['moved'] |= t['moved']
    told['path'] |= {k: middle(np.concatenate(v)) for k, v in (('before', [b.before for b in bends]), ('after', [b.after for b in bends])) if sum(map(len, v))}
    if len(groups) > 1:
        fitted(data, recs, groups, told, say)
    return gather(folder, recs, groups, bends, told, say)


def fitted(data, recs, groups, told, say):
    """Join what shares no picture by its shape."""
    say('No picture shows the same place in ' + ' and in '.join(' + '.join(recs[k].name for k in g) for g in groups) + '. Trying the shape of what they saw')
    names, meet = [r.name for r in recs], []
    for pair in data['meet']:
        spots = [(names.index(q.split('/')[0]), int(q.split('/')[1].removesuffix('.jpg'))) for q in pair]
        meet.append([v for m, i in spots for v in (m, min(len(recs[m]) - 1, max(0, i + recs[m].late)))])
    told['shape'], left, base = shape.join(recs, groups, workers(), say, meet)
    if left:
        text = ' | '.join(' + '.join(names[k] for k in g) for g in [base, *(g for g, _ in left)])
        why = '. '.join(f'{" + ".join(names[k] for k in g)}: {w}' for g, w in left)
        raise HouseError(f'no place was found that joins these recordings: {text}. {why}. Look through the folder pictures for two that were taken at about the same place, one from each side, and write them into meet. '
                         'If there are none, record the way between them again, and look slowly around well inside a room at both ends')


def gather(folder, recs, groups, bends, told, say):
    """Every surface on the axes of the plan, and the floors."""
    say('Collecting surfaces')

    def collect(q):
        bend, k = q
        r, frames = bend.frames(k)
        if bend.loose[k]:
            frames = []
        got = [(move(r.T[i], p), n @ r.T[i, :3, :3].T) for i in frames for p, n in [r.surface(i, 3.6)]]
        p, n, _ = thin(np.concatenate([g[0] for g in got]), np.concatenate([g[1] for g in got]), .025) if sum(len(g[0]) for g in got) else (np.zeros((0, 3)), np.zeros((0, 3)), 0)
        return p.astype(np.float32), n.astype(np.float32)
    with ThreadPoolExecutor(workers()) as pool:
        got = list(pool.map(collect, [(b, k) for b in bends for k in range(b.N)]))
    p, n = np.concatenate([g[0] for g in got]), np.concatenate([g[1] for g in got])
    piece = np.repeat(np.arange(len(got), dtype=np.int32), [len(g[0]) for g in got])
    G = axes(p, n)
    p, n = move(G, p), n @ G[:3, :3].T
    times = np.array([(g[m], recs[g[m]].t[i] - recs[g[m]].t[0]) for g, b in zip(groups, bends) for m, i in b.nodes])
    eyes = np.concatenate([move(G, r.T[:, :3, 3]) for r in recs])
    levels = floors(p, n, eyes)
    if not levels:
        raise HouseError('No floor was found under the phone. Did the recording see the floor?')
    G[2, 3] -= levels[0]['floor']
    p[:, 2] -= levels[0]['floor']
    for v in reversed(levels):
        v['floor'], v['ceiling'] = round(v['floor'] - levels[0]['floor'], 3), v['ceiling'] and round(v['ceiling'] - levels[0]['floor'], 3)
    Cloud(p, n, piece, times).save(folder)
    np.savez(folder / 'path.npz', **{f'T{i}': G @ r.T for i, r in enumerate(recs)}, late=[r.late for r in recs], loose=np.array([(m, a, b) for m, r in enumerate(recs) for a, b in r.loose], int).reshape(-1, 3))
    told['left_out'] = [dict(recording=r.name, **{'from': round(float(r.t[a] - r.t[0]), 1), 'to': round(float(r.t[b - 1] - r.t[0]), 1)}) for r in recs for a, b in r.loose]
    for r in recs:
        corrected(r, folder / f'{r.name} odometry.csv')
    told['levels'] = levels
    (folder / 'report.json').write_text(json.dumps(told, indent=1), encoding='utf-8')
    return told


def corrected(rec, file):
    """The app's own odometry.csv with the better path, for any other program that reads such recordings."""
    from scipy.spatial.transform import Rotation
    head, *rows = [r for r in (rec.folder / 'odometry.csv').read_text(encoding='utf-8').splitlines() if r.strip()]
    col = {h.strip(): i for i, h in enumerate(head.split(','))}
    q = Rotation.from_matrix(rec.T[:, :3, :3]).as_quat()
    out = [head]
    for r, T, turn in zip(rows, rec.T, q):
        r = r.split(',')
        for k, v in zip(('x', 'y', 'z', 'qx', 'qy', 'qz', 'qw'), (*T[:3, 3], *turn)):
            r[col[k]] = f' {v:.7f}'
        out.append(','.join(r))
    file.write_text('\n'.join(out) + '\n', encoding='utf-8')


def axes(p, n):
    """From the axes of the recording, Y up, to the plan: walls along X and Y, the house beginning near 0."""
    G = np.eye(4)
    G[:3, :3] = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    q, m = move(G, p), n @ G[:3, :3].T
    wall = np.abs(m[:, 2]) < .1
    wall &= np.linalg.norm(m, axis=1) > .97
    a = np.arctan2(m[wall, 1], m[wall, 0])
    if len(a):
        turn = np.angle(np.exp(4j * a).mean()) / 4
        # The mean is pulled by whatever stands askew, so settle on the walls that nearly fit.
        for _ in range(4):
            off = (a - turn + np.pi / 4) % (np.pi / 2) - np.pi / 4
            turn += np.median(off[np.abs(off) < np.radians(6)]) if (np.abs(off) < np.radians(6)).any() else 0
        c, s = np.cos(turn), np.sin(turn)
        G[:3, :3] = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) @ G[:3, :3]
        q = move(G, p)
        G[:2, 3] = -np.percentile(q[wall, :2], .5, axis=0)
    return G


def floors(p, n, eyes):
    """Each floor someone walked on, with the ceiling above it."""
    cell = lambda q: np.unique(np.floor(q / .05).astype(int), axis=0).shape[0] * .0025

    def sheets(m, least):
        """Heights with much level surface, and how many m² that is."""
        z = p[m, 2]
        if not len(z):
            return []
        bins = np.arange(z.min() - .03, z.max() + .05, .02)
        at = np.digitize(z, bins)
        area = np.array([cell(p[m][at == k, :2]) if (at == k).any() else 0 for k in range(len(bins) + 2)])
        out = []
        while area.max() >= least:
            k = int(area.argmax())
            near = np.abs(z - (bins[k - 1] + .01)) < .03
            out.append((float(np.median(z[near])), float(cell(p[m][near, :2]))))
            area[max(0, k - 4):k + 5] = 0
        return out
    ground, over = sheets(n[:, 2] > .95, 1.2), sheets(n[:, 2] < -.95, 1.)
    votes = {}
    for z in eyes[::5, 2]:
        own = [s for s in ground if .7 < z - s[0] < 2.1]
        if own:
            best = max(own, key=lambda s: s[1])[0]
            votes[best] = votes.get(best, 0) + 1
    out = []
    for z in sorted(votes, key=votes.get, reverse=True):
        if votes[z] > .02 * len(eyes[::5]) and all(abs(z - v['floor']) > 1.5 for v in out):
            top = [s for s in over if 1.7 < s[0] - z < 4.5]
            out.append(dict(floor=z, ceiling=max(top, key=lambda s: s[1])[0] if top else None))
    return sorted(out, key=lambda v: v['floor'])


# Sides of rooms

def side_of(corners, i):
    """Start, direction, length, and the way out of the room, for one side."""
    a, b = np.array(corners[i], float), np.array(corners[(i + 1) % len(corners)], float)
    u = (b - a) / np.linalg.norm(b - a)
    out = np.array([u[1], -u[0]]) * (1 if polygon_area(corners) > 0 else -1)
    return a, u, float(np.linalg.norm(b - a)), out


def wall_line(cloud, level, a, u, long, out, reach=REACH):
    """The wall near a rough line. It is the surface farthest out that covers much of the side, because furniture stands in front of it.

    Gives a point on it halfway along the side, its direction, and how sure that is.
    """
    high = level['ceiling'] or level['floor'] + 2.4
    centre, trim = a + u * long / 2, min(.12, long * .2)
    # A side drawn by eye is a few degrees off. Walls mostly follow the axes of the plan, so start from there when it is close.
    rough = np.degrees(np.arctan2(u[1], u[0]))
    straight = abs((rough + 45) % 90 - 45) < 9
    base = round(rough / 90) * 90 if straight else rough
    p = cloud.p[:, :2] - centre
    m = (np.abs(cloud.p[:, 2] - (level['floor'] + high) / 2) < (high - level['floor']) / 2 - .12) & (np.hypot(*p.T) < long / 2 + reach) & (np.abs(p @ out) < reach + .12 * long) & (cloud.n[:, :2] @ out < -.9)
    if m.sum() < 60:
        return None
    p, z, piece = p[m], cloud.p[m, 2], cloud.piece[m]
    up, count = np.floor(z / .06).astype(int), round(2 * reach / .01)

    def spread_at(angle):
        """How much of the side is covered at each distance from the line, 1 cm apart."""
        c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
        d, o = np.array([c, s]), np.array([s, -c]) * np.sign(np.array([s, -c]) @ out)
        along, off = p @ d, p @ o
        ok = (np.abs(along) < long / 2 - trim) & (np.abs(off) < reach - .001)
        row = np.floor((off[ok] + reach) / .01).astype(int)
        cells = np.unique((np.floor(along[ok] / .06).astype(int) + 500) * 100000 + (up[ok] % 1000) * 100 + row)
        return d, o, np.convolve(np.bincount(cells % 100, minlength=count)[:count], np.ones(3), 'same')
    # Seen along its own direction, a wall is thin. Take the direction in which the surfaces are sharpest.
    tries = [base + q for q in np.arange(-3, 3.01, .25)] if straight else [base + q for q in np.arange(-8, 8.01, .5)]
    angle = max(tries, key=lambda q: (spread_at(q)[2].astype(float) ** 2).sum())
    d, o, cover = spread_at(angle)
    bins = (np.arange(count) + .5) * .01 - reach
    whole = max(.3, long - 2 * trim) * (high - level['floor'] - .24) / .0036
    peaks = [k for k in range(count) if cover[k] == cover[max(0, k - 4):k + 5].max() and cover[k] > max(36, .12 * whole)]
    if not peaks:
        return None
    most = max(cover[k] for k in peaks)
    good = [k for k in peaks if cover[k] >= .35 * most]
    k = max(good)
    others = sorted({round(float(bins[j] - bins[k]), 2) for j in good if abs(j - k) > 2})
    # A straight line through the middle of each hand's width, so that a wall seen for longer in one place does not tip it.
    along, off = p @ d, p @ o
    m, slope, at = (np.abs(along) < long / 2 - trim) & (np.abs(off - bins[k]) < .035), 0., float(bins[k])
    for _ in range(4):
        part = np.floor(along[m] / .1).astype(int)
        q = np.array([(np.median(along[m][part == c]), np.median(off[m][part == c]), (part == c).sum()) for c in np.unique(part) if (part == c).sum() >= 5])
        if len(q) < 2:
            break
        w = 1 / (1 + ((q[:, 1] - at - slope * q[:, 0]) / .01) ** 2) * np.minimum(q[:, 2], 40)
        if np.ptp(q[:, 0]) > max(.8, .5 * long):
            A = np.c_[np.ones(len(q)), q[:, 0]] * np.sqrt(w)[:, None]
            at, slope = np.linalg.lstsq(A, q[:, 1] * np.sqrt(w), rcond=None)[0]
        else:
            slope, at = 0., float((w * q[:, 1]).sum() / w.sum())
        m = (np.abs(along) < long / 2 - trim) & (np.abs(off - at - slope * along) < .03)
        if m.sum() < 30:
            return None
    left = off[m] - at - slope * along[m]
    # Different visits to the same wall show what drift is left.
    who = cloud.times[piece[m]]
    visit = who[:, 0] * 1000 + np.floor(who[:, 1] / 15)
    seen = [float(np.median(left[visit == v])) for v in np.unique(visit) if (visit == v).sum() > 60]
    spread = float(np.percentile(np.abs(left - np.median(left)), 68))
    share = min(1, float(cover[k] / 3 / whole))
    # Even a wall seen well is not known better than a phone measures.
    sure = max(.01 if share >= FEW else .02 if share >= FEW / 2 else .03, spread / 2, (max(seen) - min(seen)) / 2 if len(seen) > 1 else 0)
    way = (d + o * slope) / np.hypot(1, slope)
    return dict(point=centre + o * at, way=way, moved=float((o * at) @ out), sure=round(sure, 3), visits=len(seen), cover=round(share, 2), others=others)


def level_height(cloud, outline, low, high, way):
    """Height of the floor (way 1) or the ceiling (way -1) inside an outline, how sure, and how much of it slopes."""
    x, y = np.array(outline, float).min(0), np.array(outline, float).max(0)
    m = (cloud.p[:, 0] > x[0]) & (cloud.p[:, 0] < y[0]) & (cloud.p[:, 1] > x[1]) & (cloud.p[:, 1] < y[1]) & (cloud.p[:, 2] > low) & (cloud.p[:, 2] < high) & (cloud.n[:, 2] * way > .4) & (np.linalg.norm(cloud.n, axis=1) > .96)
    m[m] &= inside([tuple(c) for c in outline], cloud.p[m, 0], cloud.p[m, 1])
    if m.sum() < 80:
        return None
    level = cloud.n[m, 2] * way > .97
    slopes = float((cloud.n[m, 2] * way < .95).mean())
    z = cloud.p[m, 2][level]
    if len(z) < 80:
        return None
    count, edges = np.histogram(z, np.arange(low, high + .02, .02))
    at = edges[count.argmax()] + .01
    z = z[np.abs(z - at) < .04]
    return dict(z=float(np.median(z)), sure=round(max(.004, float(np.percentile(np.abs(z - np.median(z)), 68)) / 2), 3), slopes=round(slopes, 2))


class Look:
    """The depth pictures again, to see through openings: a ray that goes on behind the wall passed a hole in it."""

    def __init__(self, house, data):
        with np.load(scan_folder(house) / 'path.npz') as z:
            self.T = [z[f'T{i}'] for i in range(len(data['recordings']))]
            self.late, loose = z['late'], z['loose']
        self.recs = recordings(house, data)
        self.sets = [(m, i) for m, r in enumerate(self.recs) for i in range(0, len(r), max(1, round(.2 / r.step))) if not any(n == m and a <= i < b for n, a, b in loose)]
        self.eye = np.array([self.T[m][i, :3, 3] for m, i in self.sets])
        self.way = np.array([self.T[m][i, :3, 2] for m, i in self.sets])

    def within(self, corners, eyes):
        """Whether the phone was in a room, or in its doorway."""
        e = np.asarray(eyes, float)
        return inside([tuple(c) for c in corners], e[:, 0], e[:, 1]) | (edge_distance(np.array(corners, float), e[:, 0], e[:, 1]) < .15)

    def side(self, a, u, long, out, low, high, corners, step=.01, most=160):
        """How often wall was seen, seen through, hidden, or nothing measured, on a grid along the side and up."""
        nx, nz = int(np.ceil((long + .3) / step)), int(np.ceil((high - low) / step))
        grid = np.zeros((4, nz, nx), np.int32)
        q = self.eye[:, :2] - a
        s, d = q @ u, -(q @ out)
        good = np.flatnonzero((d > .25) & (d < 4.5) & (s > -1.5) & (s < long + 1.5) & (self.way[:, :2] @ out > .35) & (self.eye[:, 2] > low - .2) & (self.eye[:, 2] < high + .3))
        # From another room, the walls between would count as something in front.
        good = good[self.within(corners, self.eye[good])]
        good = good[::max(1, len(good) // most)]

        def one(k):
            m, i = self.sets[k]
            r, T = self.recs[m], self.T[m][i]
            deep = picture(r.folder / f'depth/{r.frames[i]:06d}.png')
            if deep is None:
                return None
            sure = picture(r.folder / f'confidence/{r.frames[i]:06d}.png')
            deep = deep.astype(np.float32) / 1000
            f, g, x, y = r.lens_at(i, r.wide)
            v, w = np.mgrid[:r.high, :r.wide]
            ray = np.stack([(w - x) / f, (v - y) / g, np.ones(w.shape)], -1).reshape(-1, 3) @ T[:3, :3].T
            ahead = ray[:, :2] @ out
            with np.errstate(divide='ignore', invalid='ignore'):
                t = d[k] / ahead
            ok = (ahead > .15) & (t > .2) & (t < 5)
            far, t, ray, ahead = deep.reshape(-1)[ok], t[ok], ray[ok], ahead[ok]
            past = (far - t) * ahead
            c = sure.reshape(-1)[ok] if sure is not None else np.full(len(t), 2)
            # Wall, open, something in front, or nothing measured, as with glass and the sky.
            kind = np.where((far <= 0) | (c < 2) & (past < .15), 3, np.where(np.abs(past) < .03, 0, np.where(past > 0, 1, 2)))
            # A ray that ends on the wall counts where it ended, so that the cheek of an opening counts as its edge.
            at = T[:3, 3] + ray * np.where(kind == 0, far, t)[:, None]
            j, h = np.floor(((at[:, :2] - a) @ u + .15) / step).astype(int), np.floor((at[:, 2] - low) / step).astype(int)
            fit = (j >= 0) & (j < nx) & (h >= 0) & (h < nz)
            return np.bincount((kind * nz * nx + h * nx + j)[fit], minlength=4 * nz * nx).reshape(4, nz, nx)
        with ThreadPoolExecutor(workers()) as pool:
            for got in pool.map(one, good):
                if got is not None:
                    grid += got
        return grid


def edge(line, rough, step, reach=.22, half=.09):
    """Where a profile of open shares changes from closed to open, near a rough place. Gives the place and how clear the change is."""
    wall, hole = line
    n = len(wall)
    k0 = rough / step
    best = None
    w = max(2, round(half / step))
    total = lambda v, i, j: v[max(0, i):max(0, j)].sum()
    for k in range(max(1, int(k0 - reach / step)), min(n, int(k0 + reach / step) + 1)):
        a, b = (total(hole, k - w, k), total(wall, k - w, k)), (total(hole, k, k + w), total(wall, k, k + w))
        if min(sum(a), sum(b)) < 12:
            continue
        gain = b[0] / sum(b) - a[0] / sum(a)
        if best is None or gain > best[1]:
            best = k, gain
    if best is None or best[1] < .45:
        return None
    # Finer than the grid: the place where as much is closed inside as is open outside.
    k = best[0]
    i = np.arange(max(0, k - w), min(n, k + w))
    share = hole[i] / np.maximum(hole[i] + wall[i], 1)
    share = np.where(hole[i] + wall[i] > 0, share, (i >= k).astype(float))
    return (max(0, k - w) + float((1 - share).sum())) * step, float(best[1])


def opening_edges(grid, o, floor_low, step, long, top):
    """The four edges of an opening from the grid of its wall. An edge that does not show stays as it was given."""
    seen, hole = grid[0].astype(float), (grid[1] + grid[3]).astype(float)
    x0, x1 = o['from'] + .15, o['to'] + .15
    z0, z1 = (o['sill'] if o['sill'] is not None else 0 if o['kind'] != 'window' else .9) - floor_low, (o['head'] if o['head'] is not None else 2.) - floor_low
    out, kept = {}, []
    # Twice, so that the second look uses the right rows and columns.
    for _ in range(2):
        rows = slice(max(0, int((z0 + .2 * (z1 - z0)) / step)), max(1, int((z1 - .15 * (z1 - z0)) / step)))
        cols = slice(max(0, int((x0 + .2 * (x1 - x0)) / step)), max(1, int((x1 - .2 * (x1 - x0)) / step)))
        across, up = (seen[rows].sum(0), hole[rows].sum(0)), (seen[:, cols].sum(1), hole[:, cols].sum(1))
        back = lambda v: tuple(q[::-1] for q in v)
        n, h = seen.shape[1], seen.shape[0]
        found = dict(left=edge(across, x0, step), right=edge(back(across), n * step - x1, step), sill=edge(up, z0, step) if o['kind'] == 'window' else None, head=edge(back(up), h * step - z1, step))
        kept = [k for k, v in found.items() if v is None and not (k == 'sill' and o['kind'] != 'window')]
        x0, x1 = found['left'][0] if found['left'] else x0, n * step - found['right'][0] if found['right'] else x1
        z0, z1 = found['sill'][0] if found['sill'] else z0, h * step - found['head'][0] if found['head'] else z1
    # An opening ends where its wall ends. One that reaches the corner has no edge there to measure.
    for name, past in (('left', x0 < .15), ('right', x1 > long + .15), ('head', z1 + floor_low > top)):
        if past and name not in kept:
            kept.append(name)
    x0, x1, z1 = max(x0, .15), min(x1, long + .15), min(z1, top - floor_low)
    return dict(o, **{'from': round(x0 - .15, 3), 'to': round(x1 - .15, 3)}, sill=round(z0 + floor_low, 3), head=round(z1 + floor_low, 3), kept=kept)


def measure(house, data, say=print):
    """Put every side, height and opening on what was measured. Rough corners go in, and each number comes out with how sure it is."""
    folder = scan_folder(house)
    cloud, look = Cloud.load(folder), Look(house, data)
    out, grids = [], {}
    if not any(v['rooms'] for v in data['levels']):
        raise HouseError(f'{scan_file(house).name}: no rooms yet. Open the plan pictures in {folder.name} and write down the corners of each room, roughly')
    for v in data['levels']:
        level = dict(id=v['id'], floor=v['floor'], ceiling=v['ceiling'], cellar=v['cellar'], rooms=[])
        low, high = v['floor'] - .12, (v['ceiling'] or v['floor'] + 2.4) + .1

        def one(r):
            c, n = r['corners'], len(r['corners'])
            lines, sides = [], []
            for i in range(n):
                a, u, long, o = side_of(c, i)
                got = None if i + 1 in r['open'] or i + 1 in r['given'] else wall_line(cloud, v, a, u, long, o, CLOSE if i + 1 in r['near'] else REACH)
                lines.append((got['point'], got['way']) if got else (a, u))
                sides.append(dict(side=i + 1, how='open' if i + 1 in r['open'] else 'given' if i + 1 in r['given'] or not got else 'measured', **({k: got[k] for k in ('sure', 'visits', 'cover', 'others')} if got else {}), moved=round(got['moved'], 3) if got else 0, doubt=bool(got) and (got['cover'] < FEW or bool(got['others']))))
            corners = []
            for i in range(n):
                (p, a), (q, b) = lines[i - 1], lines[i]
                m = np.array([a, -b]).T
                if abs(np.linalg.det(m)) > .25:
                    corners.append(p + a * np.linalg.solve(m, q - p)[0])
                else:
                    # Two sides in one line: keep the rough place along it, halfway between both.
                    g = np.array(c[i], float)
                    corners.append(sum(s + d * ((g - s) @ d) / (d @ d) for s, d in ((p, a), (q, b))) / 2)
            corners = [[round(float(x), 3) for x in p] for p in corners]
            f = level_height(cloud, corners, v['floor'] - .35, v['floor'] + .35, 1)
            # Above stairs one sees the ceiling of the next floor too, so look near the usual height first.
            top = v['ceiling'] and level_height(cloud, corners, v['floor'] + 1.6, v['ceiling'] + .4, -1) or level_height(cloud, corners, v['floor'] + 1.6, v['floor'] + 4.6, -1)
            base = f['z'] if f else v['floor']
            room = dict(id=r['id'], corners=corners, sides=sides, area=round(abs(polygon_area(corners)), 2), floor=round(base, 3), height=round(top['z'] - base, 3) if top else None,
                        height_sure=round(math.hypot(f['sure'], top['sure']), 3) if f and top else None, slopes=top['slopes'] if top else None, openings=[])
            for i in range(n):
                a, u, long, o = side_of(corners, i)
                sides[i]['m'] = round(long, 3)
                # Someone who drew a side straight did not see it slant. A curtain or a shelf may have turned it.
                turn = lambda v: abs((np.degrees(np.arctan2(v[1], v[0])) + 45) % 90 - 45)
                if sides[i]['how'] == 'measured' and long > 1 and turn(u) > ASKEW and turn(side_of(r['corners'], i)[1]) < ASKEW:
                    sides[i] |= dict(askew=round(float(turn(u)), 1), doubt=True)
                if i + 1 in r['open']:
                    continue
                g = look.side(a, u, long, o, low, high, corners)
                grids[r['id'], i + 1] = g
                for q in r['openings']:
                    if q['side'] == i + 1:
                        moved = q | {k: q[k] + v['floor'] if q[k] is not None else None for k in ('sill', 'head')}
                        got = opening_edges(g, moved, low, .01, long, top['z'] if top else high)
                        if got['sill'] is not None and q['kind'] != 'window':
                            got['sill'] = round(base, 3) if q['sill'] is None else round(q['sill'] + v['floor'], 3)
                        room['openings'].append(got)
            return room
        for r in v['rooms']:
            level['rooms'].append(one(r))
        out.append(level)
    # Every level that was found counts here, also one without rooms yet.
    steps = stairs(cloud, sorted(data['levels'], key=lambda v: v['floor']), [T[:, :3, 3] for T in look.T])
    told = dict(levels=out, stairs=steps, tape=compare(out, data['tape']))
    (folder / 'measured.json').write_text(json.dumps(told, indent=1, ensure_ascii=False, default=lambda v: round(float(v), 4)), encoding='utf-8')
    return told, grids


def compare(levels, tape):
    """Sizes someone took with a laser or a tape, against the same sizes here."""
    rooms, out = {r['id']: r for v in levels for r in v['rooms']}, []
    for t in tape:
        r = rooms.get(t['room'])
        if not r:
            raise HouseError(f'tape: there is no room {t["room"]}')
        given = _real(t['m'], f'tape {t["room"]}')
        if t['what'] == 'height':
            here = r['height']
        else:
            n = len(r['corners'])
            if t['from'] not in range(1, n + 1) or t['to'] not in range(1, n + 1) or t['from'] == t['to']:
                raise HouseError(f'tape {t["room"]}: "from" and "to" are two different sides of the room, 1 to {n}, or "what" is "height"')
            a, u, long, o = side_of(r['corners'], t['from'] - 1)
            b, w, wide, _ = side_of(r['corners'], t['to'] - 1)
            if abs(u @ w) < .96:
                raise HouseError(f'tape {t["room"]}: sides {t["from"]} and {t["to"]} are not opposite each other')
            here = float(abs((b + w * wide / 2 - a - u * long / 2) @ o))
        out.append(dict(room=t['room'], what=t['what'] or f'side {t["from"]} to side {t["to"]}', tape=given, here=round(here, 3) if here else None, off=round(here - given, 3) if here else None))
    return out

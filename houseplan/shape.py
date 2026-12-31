"""Join recordings that share no picture, by the shape of what both have seen.

A stair is often recorded with its back to the rooms it leads to, or looks into a hall through a door that another recording passed
from the other side. No picture shows the same thing twice then, but the walls, floors and edges are the same ones. Every place where
one part of the house could lie against the other is tried. Surfaces that fall together speak for it. A wall that would stand where the
other recording looked through empty air speaks against it, and that tells a cellar from the ground floor above it.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .recording import move

try:
    from scipy import fft
    from scipy.spatial import cKDTree
    from scipy.spatial.transform import Rotation
except ImportError:
    pass

GRAIN = .04  # Size of the cubes that hold one point each, m.
CELL = .1  # Size of the cubes for the first look, m.
AIR = 2.  # What a surface in empty air counts against one that fits. A fit can be chance, a wall in the air cannot.
LEAST = .4  # Surface that has to fit in each of the three directions, m². Two walls and no floor do not fix a place.
APART = .5  # Two places farther apart than this are two answers, m.
CLEAR = 2.  # The best answer has to be this much better than the next.
WORTH = 4.5  # m² that have to fit after everything that speaks against it. Parts of unrelated houses reached 3.6 by chance, true places began at 5.8.
TOLD = 1.5  # The same when someone said where to look. There are few places left to fit by chance then.
BESIDE = 2.5  # How far apart two moments may be that someone says were at the same place, m.
PARALLEL = 1.5  # Walls of two floors that differ by less than this many degrees are taken as parallel.
WAYS = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1.]])


def spin(degrees):
    T = np.eye(4)
    T[:3, :3] = Rotation.from_euler('y', degrees, degrees=True).as_matrix()
    return T


def lean(n):
    """By how much the walls are turned against the axes, in degrees."""
    n = n[(np.abs(n[:, 1]) < .1) & (np.linalg.norm(n, axis=1) > .97)]
    if not len(n):
        return 0.
    a = np.arctan2(n[:, 2], n[:, 0])
    turn = np.angle(np.exp(4j * a).mean()) / 4
    for wide in (6, 6, 3, 3, 1.5, 1.5, 1.5):
        off = (a - turn + np.pi / 4) % (np.pi / 2) - np.pi / 4
        near = np.abs(off) < np.radians(wide)
        turn += np.median(off[near]) if near.any() else 0
    return float(np.degrees(turn))


class Shape:
    """What some recordings saw together: flat surfaces with the way they face, and the air in front of them. Y is up."""

    def __init__(self, recordings, workers, every=.4, far=4.5):
        looks = [(r, i) for r in recordings for i in range(0, len(r), max(1, round(every / r.step))) if not any(a <= i < b for a, b in getattr(r, 'loose', []))]

        def one(q):
            r, i = q
            T = r.T[i]
            p, n = r.surface(i, far, 3)
            ok = np.linalg.norm(n, axis=1) > .97
            d = r.depth(i, 2, far)[4::9, 4::9]
            f, g, x, y = r.lens_at(i, r.wide)
            v, u = np.nonzero(d)
            z = d[v, u]
            ray = np.stack([(u * 9 + 4 - x) / f, (v * 9 + 4 - y) / g, np.ones(len(u))], 1)
            # Air ends well before the surface, so that a wall a little off is not held against anyone.
            s = np.arange(.3, far, .08)
            k, m = np.nonzero(s[None] < z[:, None] - .25)
            air = np.unique(np.floor(move(T, ray[k] * s[m, None]) / .08).astype(np.int32), axis=0)
            return move(T, p[ok]).astype(np.float32), (n[ok] @ T[:3, :3].T).astype(np.float32), air
        with ThreadPoolExecutor(workers) as pool:
            got = list(pool.map(one, looks))
        self.p, self.n = few(np.concatenate([g[0] for g in got]), np.concatenate([g[1] for g in got]), GRAIN)
        cells, seen = np.unique(np.concatenate([g[2] for g in got]), axis=0, return_counts=True)
        self.air = (cells[seen >= 3] + .5) * .08
        # What its own recording also looked through has moved, such as a door or a person. Next to what is left there is no telling.
        stood = cKDTree(self.air).query(self.p, distance_upper_bound=.06, workers=-1)[0] > .06
        self.p, self.n = self.p[stood], self.n[stood]
        self.air = self.air[cKDTree(self.p).query(self.air, distance_upper_bound=.14, workers=-1)[0] > .14]
        self.lean = lean(self.n)

    def with_(self, other, T):
        """Both together, with the other one moved to its place."""
        out = Shape.__new__(Shape)
        out.p, out.n, out.air, out.lean = np.concatenate([self.p, move(T, other.p)]), np.concatenate([self.n, other.n @ T[:3, :3].T]), np.concatenate([self.air, move(T, other.air)]), self.lean
        return out

    def cubes(self, T):
        """Surfaces facing each of the six ways, and air, on a grid."""
        p, n, air = move(T, self.p), self.n @ T[:3, :3].T, move(T, self.air)
        low = p.min(0) - 2 * CELL
        size = np.ceil((p.max(0) - low) / CELL).astype(int) + 3
        at = lambda q: np.floor((q - low) / CELL).astype(int)
        out = np.zeros((7, *size), np.float32)
        for k, way in enumerate(WAYS):
            c = at(p[n @ way > .9])
            out[k][tuple(c.T)] = 1
        solid = out[:6].max(0) > 0
        c = at(air)
        c = c[((c >= 0) & (c < size)).all(1)]
        out[6][tuple(c.T)] = 1
        # Next to a surface there is no telling.
        near = solid.copy()
        for axis in range(3):
            near |= np.roll(near, 1, axis) | np.roll(near, -1, axis)
        out[6][near] = 0
        return out, low


def few(p, n, size):
    """One point, as it was seen, for each small cube and each way a surface faces."""
    way = np.abs(n).argmax(1) * 2 + (np.take_along_axis(n, np.abs(n).argmax(1)[:, None], 1)[:, 0] < 0)
    c = np.floor(p / size).astype(np.int64)
    c -= c.min(0)
    top = c.max(0) + 1
    _, at, count = np.unique(((c[:, 0] * top[1] + c[:, 1]) * top[2] + c[:, 2]) * 6 + way, return_inverse=True, return_counts=True)
    at = at.ravel()
    mean = lambda v: np.stack([np.bincount(at, v[:, k], len(count)) for k in range(3)], 1) / count[:, None]
    q, m = mean(p), mean(n)
    ok = count >= 2
    return q[ok], m[ok] / np.maximum(np.linalg.norm(m[ok], axis=1, keepdims=True), 1e-9)


def soft(v):
    """A surface one cube beside another still counts half."""
    out = v.copy()
    for axis in range(1, 4):
        out = np.maximum(out, .5 * np.maximum(np.roll(v, 1, axis), np.roll(v, -1, axis)))
    return out


def places(a, b, meet=(), most=14):
    """Where a could lie in the axes of b, best first: the move, and its score. meet holds pairs of points that lay close together."""
    B, low_b = b.cubes(spin(b.lean))
    out = []
    for quarter in range(4):
        turn = spin(a.lean + 90 * quarter)
        A, low_a = a.cubes(turn)
        size = [fft.next_fast_len(int(x + y), True) for x, y in zip(A.shape[1:], B.shape[1:])]
        to = lambda v: fft.rfftn(v, size, axes=(-3, -2, -1), workers=-1)
        FA, FB, solid_a, solid_b = to(A), to(np.concatenate([soft(B[:6]), B[6:]])), to(A[:6].max(0)), to(B[:6].max(0))
        # Level surfaces slide over each other everywhere, so they count half.
        weight = np.array([1, 1, .5, .5, 1, 1], np.float32)[:, None, None, None]
        total = (np.conj(FA[:6]) * FB[:6] * weight).sum(0) - AIR / 2 * (np.conj(solid_a) * FB[6] + np.conj(FA[6]) * solid_b)
        score = fft.irfftn(total, size, workers=-1)
        shifts = [np.where(np.arange(s) >= n, np.arange(s) - s, np.arange(s)) * CELL for s, n in zip(size, B.shape[1:])]
        for p, q in meet:
            at = move(spin(b.lean), np.array(q)) - move(turn, np.array(p)) - low_b + low_a
            far = sum((v.reshape([-1 if k == axis else 1 for k in range(3)]) - at[axis]) ** 2 for axis, v in enumerate(shifts))
            score[far > BESIDE ** 2] = -1e9
        for _ in range(most):
            k = np.unravel_index(score.argmax(), score.shape)
            best = float(score[k])
            if best <= 0:
                break
            T = np.eye(4)
            T[:3, 3] = low_b + [v[i] for v, i in zip(shifts, k)] - low_a
            out.append((spin(-b.lean) @ T @ turn, best * CELL ** 2))
            r = round(.3 / CELL)
            score[np.ix_(*[np.arange(i - r, i + r + 1) % s for i, s in zip(k, size)])] = -1e9
    return sorted(out, key=lambda q: -q[1])[:most]


class Judge:
    """Says how well a place fits, from the points themselves."""

    def __init__(self, a, b):
        self.a, self.b, self.tree = a, b, cKDTree(b.p)
        self.air_a, self.air_b = cKDTree(a.air), cKDTree(b.air)
        self.walls = spin(b.lean)[:3, :3]

    def meet(self, T, near, use=slice(None)):
        """The points of a that lie on a surface of b which faces the same way, that surface, and which of the three ways it faces."""
        p, n = move(T, self.a.p[use]), self.a.n[use] @ T[:3, :3].T
        r, j = self.tree.query(p, distance_upper_bound=near, workers=-1)
        m = np.isfinite(r)
        m[m] &= (n[m] * self.b.n[j[m]]).sum(1) > .9
        return p[m], self.b.p[j[m]], self.b.n[j[m]], np.abs(self.b.n[j[m]] @ self.walls.T).argmax(1)

    def settle(self, T, use=slice(None), reach=(.25, .25, .2, .2, .15, .15, .1, .1, .08, .08, .06, .06, .05, .05, .05), turn=True):
        """Slide, and turn about the upright, until the surfaces lie on each other."""
        for d in reach:
            p, o, n, face = self.meet(T, d, use)
            if len(p) < 60:
                return T
            off = ((p - o) * n).sum(1)
            # Each way a surface can face has the same say, or the floor drowns the walls.
            w = (1 / (1 + (off / (d / 3)) ** 2)) ** 2 / np.sqrt(np.bincount(face, minlength=3)[face])
            c = p.mean(0)
            J = np.c_[np.cross(p - c, n)[:, 1] * turn, n]
            x = -np.linalg.solve((J * w[:, None]).T @ J + np.eye(4) * 1e-2, (J * w[:, None]).T @ off)
            D = spin(np.degrees(x[0]))
            D[:3, 3] = c + x[1:] - D[:3, :3] @ c
            T = D @ T
        return T

    def look(self, T):
        """m² that fit for each of the three ways, m² that would stand in the air, how closely the rest fits, and where that is."""
        p, o, n, face = self.meet(T, .08)
        off = np.abs(((p - o) * n).sum(1))
        good = off < .04
        size = GRAIN ** 2
        back = move(np.linalg.inv(T), self.b.p)
        air = sum(int((t.query(q, distance_upper_bound=.06, workers=-1)[0] < .06).sum()) for t, q in ((self.air_b, move(T, self.a.p)), (self.air_a, back))) * size
        face = np.bincount(face[good], minlength=3) * size
        return dict(T=T, face=face, air=air, worth=float(face[0] + face[2] + .5 * face[1] - AIR * air), off=float(np.median(off)) if len(off) else 9., at=p.mean(0) if len(p) else T[:3, 3])

    def doubt(self, T):
        """How far the place moves when a quarter of the house is not looked at, m. Tried with each quarter."""
        c = np.floor(self.a.p / .5).astype(int)
        part = np.random.default_rng(3).integers(0, 4, 4096)[(c[:, 0] * 73 + c[:, 1] * 179 + c[:, 2] * 283) % 4096]
        at = self.look(T)['at']
        inner = np.linalg.inv(T)
        return max(float(np.linalg.norm(move(self.settle(T, part != k, (.08, .06, .05, .05, .05)) @ inner, at) - at)) for k in range(4))


def parallel(judge, best):
    """The same place with the walls of both parts parallel.

    What both saw is often a few metres wide, and leaves the turn open by half a degree. Ten metres away that is a hand's width. The
    walls of one house say it better, unless what both saw is clearly against it.
    """
    T = best['T']
    turn = (judge.a.lean - judge.b.lean - np.degrees(np.arctan2(T[0, 2], T[0, 0])) + 45) % 90 - 45
    if abs(turn) > PARALLEL:
        return best
    D = spin(turn)
    D[:3, 3] = best['at'] - D[:3, :3] @ best['at']
    new = judge.look(judge.settle(D @ T, reach=(.1, .08, .06, .06, .05, .05, .05, .05), turn=False))
    return new | dict(turned=float(turn)) if new['worth'] > .9 * best['worth'] and new['off'] < 1.3 * best['off'] + .001 else best


def fits(a, b, meet=()):
    """All places where a could lie against b, settled and judged, best first."""
    judge, out = Judge(a, b), []
    for T, _ in places(a, b, meet):
        new = judge.look(judge.settle(T))
        if not any(np.linalg.norm(move(new['T'], a.p.mean(0)) - move(q['T'], a.p.mean(0))) < APART and new['T'][:3, 0] @ q['T'][:3, 0] > .9 for q in out):
            out.append(new)
    out.sort(key=lambda q: -q['worth'])
    return judge, out


def place(a, b, meet=()):
    """The one place where a belongs, or None and why not."""
    judge, found = fits(a, b, meet)
    good = [q for q in found if q['worth'] > 0 and q['face'].min() > LEAST]
    if not good:
        return None, 'nothing that both saw fits together'
    if good[0]['worth'] < (TOLD if meet else WORTH):
        return None, 'too little fits to be sure that it is not chance'
    best, rest = good[0], [q['worth'] for q in found if q is not good[0]]
    if rest and max(rest) * CLEAR > best['worth']:
        return None, 'what both saw fits in more than one place'
    best['doubt'] = judge.doubt(best['T'])
    if best['doubt'] > .1:
        return None, 'what both saw is too little to say exactly where'
    return dict(parallel(judge, best), doubt=best['doubt']), ''


def join(recordings, groups, workers, say=print, meet=()):
    """Bring each group of recordings into the axes of the first group. Gives what was joined, and the groups that are left over."""
    names = lambda g: ' + '.join(recordings[k].name for k in g)
    shapes = [Shape([recordings[k] for k in g], workers) for g in groups]
    base, whole, left, told, why = list(groups[0]), shapes[0], list(range(1, len(groups))), [], {}
    while left:
        found = {}
        for g in left:
            near = []
            for m, i, n, j in meet:
                for (p, x), (q, y) in (((m, i), (n, j)), ((n, j), (m, i))):
                    if p in groups[g] and q in base:
                        near.append((recordings[p].T[x, :3, 3], recordings[q].T[y, :3, 3]))
            found[g], why[g] = place(shapes[g], whole, near)
        good = {g: q for g, q in found.items() if q}
        if not good:
            break
        g = max(good, key=lambda k: good[k]['worth'])
        best = good[g]
        for k in groups[g]:
            recordings[k].T = best['T'] @ recordings[k].T
        moves = 'less than 1' if best['doubt'] < .01 else f'up to {best["doubt"] * 100:.0f}'
        laid = ', and its walls were laid parallel' if 'turned' in best else ''
        say(f'  {names(groups[g])} joined to {names(base)} by shape: {best["face"].sum():.0f} m² of surface that both saw lies {best["off"] * 100:.1f} cm apart. Without a quarter of it, the place moves by {moves} cm{laid}. Check on the plans that the outside walls lie over each other')
        told.append(dict(joined=[recordings[k].name for k in groups[g]], to=[recordings[k].name for k in base], fits=round(float(best['face'].sum()), 1), in_the_air=round(best['air'], 1), apart=round(best['off'] * 100, 1), doubt=round(best['doubt'] * 100, 1), turned=round(best.get('turned', 0), 2)))
        left.remove(g)
        base += groups[g]
        whole = whole.with_(shapes[g], best['T'])
    return told, [(groups[g], why[g]) for g in left], base

"""Where the phone really was. A phone's own path drifts by centimetres to decimetres in a house.

Places that were seen twice say by how much. The path is bent until those places, and the flat surfaces around them, lie on top of
each other. A quarter of the places is kept out of it and used only to say how well it went. Several recordings, such as one for each
floor, are joined the same way through what both of them saw.
"""
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .recording import cv2, move

try:
    from scipy.linalg import cho_factor, cho_solve
    from scipy.spatial import cKDTree
    from scipy.spatial.transform import Rotation
except ImportError:
    pass

AGAIN = 12  # Seconds between two looks before they count as coming back to a place.
SLID = .25  # A slide this long is put right before the path is bent, m.
AROUND = 7  # Seconds before and after trouble that are looked at again.
MOST = 1500  # Pieces of the path that are moved on their own.
ROUNDS = (0, 0, 0, 0, .15, .15, .12, .12, .1, .1, .08, .08, .06, .06, .05, .05, .05, .05)  # How far a surface looks for its partner, m.


def workers():
    return max(2, min(8, (os.cpu_count() or 4) - 2))


def cross(v):
    """Matrices that do the cross product with each vector."""
    v = np.atleast_2d(v)
    out = np.zeros((len(v), 3, 3))
    out[:, 0, 1], out[:, 0, 2], out[:, 1, 0], out[:, 1, 2], out[:, 2, 0], out[:, 2, 1] = -v[:, 2], v[:, 1], v[:, 2], -v[:, 0], -v[:, 1], v[:, 0]
    return out


def fit(a, b):
    """Turn and shift that bring points a onto b. Works on stacks of point sets too."""
    ca, cb = a.mean(-2, keepdims=True), b.mean(-2, keepdims=True)
    u, _, v = np.linalg.svd(np.swapaxes(a - ca, -1, -2) @ (b - cb))
    v, u = np.swapaxes(v, -1, -2), np.swapaxes(u, -1, -2)
    s = np.ones(u.shape[:-1])
    s[..., 2] = np.sign(np.linalg.det(v @ u))
    r = (v * s[..., None, :]) @ u
    return r, (cb - ca @ np.swapaxes(r, -1, -2))[..., 0, :]


# Places seen twice

def marks(rec, file, i):
    """Points in one picture that can be known again, with their place in front of the camera."""
    g = cv2.imread(str(file), 0)
    if g.mean() < 45:
        g = np.clip(g.astype(np.float32) * min(6, 60 / max(g.mean(), 3)), 0, 255).astype(np.uint8)
    key, d = cv2.SIFT_create(2500, contrastThreshold=.015).detectAndCompute(cv2.createCLAHE(3, (8, 8)).apply(g), None)
    if d is None:
        return np.zeros((0, 3)), np.zeros((0, 128), np.float32)
    order = np.argsort([-k.response for k in key])
    uv, d = np.array([k.pt for k in key])[order], d[order]
    f, h, x, y = rec.lens_at(i, g.shape[1])
    deep = rec.depth(i, 1, 4.5, edges=False)
    at = np.clip(np.round((uv + .5) * rec.wide / g.shape[1] - .5).astype(int), 0, [rec.wide - 1, rec.high - 1])
    z = deep[at[:, 1], at[:, 0]]
    ok = z > 0
    d = np.sqrt(d / (d.sum(1, keepdims=True) + 1e-6))
    return np.stack([(uv[:, 0] - x) / f * z, (uv[:, 1] - y) / h * z, z], 1)[ok], d[ok]


def pairs_of(da, db):
    """Marks that look alike, and like no other."""
    s = da @ db.T
    j = s.argmax(1)
    two = np.partition(s, s.shape[1] - 2, axis=1)[:, -2:]
    apart = np.sqrt(np.maximum(0, 2 - 2 * two))
    ok = (apart[:, 1] < .82 * apart[:, 0]) & (s.argmax(0)[j] == np.arange(len(j)))
    return np.flatnonzero(ok), j[ok]


def same(a, b, few=12):
    """The points two pictures share, or None. They must agree on one way to move from one to the other."""
    (pa, da), (pb, db) = a, b
    if len(pa) < 20 or len(pb) < 20:
        return None
    i, j = pairs_of(da, db)
    if len(i) < few:
        return None
    x, y = pa[i], pb[j]
    k = np.random.default_rng(0).integers(0, len(x), (400, 3))
    k = k[(k[:, 0] != k[:, 1]) & (k[:, 1] != k[:, 2]) & (k[:, 0] != k[:, 2])]
    r, t = fit(x[k], y[k])
    off = np.linalg.norm(x @ np.swapaxes(r, 1, 2) + t[:, None] - y, axis=2)
    good = off < .04 + .01 * y[:, 2]
    good = good[good.sum(1).argmax()]
    for _ in range(3):
        if good.sum() < few:
            return None
        r, t = fit(x[good], y[good])
        good = np.linalg.norm(x @ r.T + t - y, axis=1) < .03 + .008 * y[:, 2]
    if good.sum() < few:
        return None
    # Points along one line or in one spot do not fix a place.
    if np.linalg.svd(x[good] - x[good].mean(0), compute_uv=False)[1] / np.sqrt(good.sum()) < .12:
        return None
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = r, t
    return x[good], y[good], T


class Path:
    """All recordings in the axes of the first one, with every picture's marks."""

    def __init__(self, recordings, folder, say=print):
        self.recs, self.say = recordings, say
        self.keys, self.found = [], {}
        for n, rec in enumerate(recordings):
            late, every = rec.watch(folder / rec.name)
            rec.late, rec.every = late, every
            files = sorted((folder / rec.name).glob('*.jpg'))
            own = [(f, int(f.stem) + late) for f in files if 0 <= int(f.stem) + late < len(rec)]
            with ThreadPoolExecutor(workers()) as pool:
                got = list(pool.map(lambda q: marks(rec, *q), own))
            for (_, i), m in zip(own, got):
                self.keys.append((n, i))
                self.found[n, i] = m
            say(f'  {rec.name}: {len(own)} pictures, about {np.median([len(m[0]) for m in got]):.0f} marks in each' + (f'. The video runs {late} picture{"s" if abs(late) > 1 else ""} late, taken into account' if late else ''))
        self.links = []

    def _views(self, n, every=2):
        """Some points each picture of a recording saw, in the common axes."""
        rec = self.recs[n]
        own = [i for m, i in self.keys if m == n][::every]
        return {i: move(rec.T[i], rec.points(i, rec.depth(i, 1, 4.5), 24)) for i in own}

    def _meet(self, a, b, most=22, seed=0):
        """Pictures that should show the same place, going by the path so far."""
        ra, rb = self.recs[a], self.recs[b]
        va, vb = self._views(a), self._views(b)
        rng, out = np.random.default_rng(seed), []
        for j in vb:
            f, g, x, y = rb.lens_at(j, rb.size[0])
            back, near = np.linalg.inv(rb.T[j]), []
            for i in va:
                if a == b and rb.t[j] - ra.t[i] < AGAIN or not len(va[i]):
                    continue
                if np.linalg.norm(ra.T[i, :3, 3] - rb.T[j, :3, 3]) > 4.5 or ra.T[i, :3, 2] @ rb.T[j, :3, 2] < .4:
                    continue
                p = move(back, va[i])
                p = p[p[:, 2] > .2]
                u, v = p[:, 0] / p[:, 2] * f + x, p[:, 1] / p[:, 2] * g + y
                part = ((u > 0) & (u < rb.size[0]) & (v > 0) & (v < rb.size[1]) & (p[:, 2] < 5)).sum() / len(va[i])
                if part > .3:
                    near.append((part * rng.uniform(.6, 1), i))
            out += [((a, i), (b, j)) for _, i in sorted(near, reverse=True)[:most]]
        return out

    def _compare(self, pairs):
        with ThreadPoolExecutor(workers()) as pool:
            got = list(pool.map(lambda q: same(self.found[q[0]], self.found[q[1]]), pairs))
        return [(a, b, *m) for (a, b), m in zip(pairs, got) if m]

    def mend(self):
        """Put right where the phone slid before it jumped, from the pictures taken around that moment.

        A phone that loses its place may go on at a false speed for some seconds and then snap back. Its turns stay good, so only the
        positions are solved again. Small slides are left alone: bending the path does better there than a few pictures can.
        """
        for n, rec in enumerate(self.recs):
            own = np.array([i for m, i in self.keys if m == n])
            rec.cuts, rec.loose, spots = [], [], [k for k in rec.mended if own[0] <= k < own[-1]] if len(own) > 3 else []
            for part in np.split(np.array(spots), np.flatnonzero(np.diff(rec.t[spots]) > AROUND) + 1) if spots else []:
                self._unslide(n, rec, own[(rec.t[own] > rec.t[part[0]] - AROUND) & (rec.t[own] < rec.t[part[-1]] + AROUND)], part)

    def _unslide(self, n, rec, own, jumps):
        t, size = rec.t[own], len(own)
        got = self._compare([((n, own[a]), (n, own[b])) for a in range(size) for b in range(a + 1, size) if t[b] - t[a] < 1.5 or t[b] - t[a] < AROUND and a % 2 == b % 2 == 0])
        if not got:
            rec.cuts += [int(k) for k in jumps]
            return
        A, B = (np.searchsorted(own, [q[side][1] for q in got]) for side in (0, 1))
        at = rec.T[own, :3, 3]
        # How much farther the pictures say the phone went between two of them than its path does.
        miss = np.array([np.median(x @ rec.T[a[1], :3, :3].T - y @ rec.T[b[1], :3, :3].T, 0) for a, b, x, y, _ in got]) - at[B] + at[A]
        gap = np.clip(np.searchsorted(own, jumps, side='right') - 1, 0, size - 2)
        step, fits = np.ones(size - 1), np.ones(len(got))
        for a, b, m in zip(A, B, np.linalg.norm(miss, axis=1)):
            if b - a <= 2 and m > .06:
                step[a:b] = .01
        step[gap] = .01
        p, q = np.r_[np.arange(size - 1), A], np.r_[np.arange(1, size), B]
        for turn in range(30):
            H, g, w = np.zeros((size, size)), np.zeros((size, 3)), np.r_[step / .006 ** 2, fits / .025 ** 2]
            v = np.concatenate([np.zeros((size - 1, 3)), miss]) * w[:, None]
            for x, y, z in ((p, p, w), (q, q, w), (p, q, -w), (q, p, -w)):
                np.add.at(H, (x, y), z)
            np.add.at(g, q, v)
            np.add.at(g, p, -v)
            H[0, 0] += 1e9
            free = np.linalg.solve(H, g)
            # Steps and pictures that do not fit the others lose their say, little by little.
            off = np.linalg.norm(free[B] - free[A] - miss, axis=1)
            fits = 1 / (1 + (off / max(.05, .4 * .8 ** turn)) ** 2)
            slid = np.linalg.norm(np.diff(free, axis=0), axis=1)
            step = 1 / (1 + (slid / .012) ** 2)
        over = lambda k: int(((off < .06) & (A <= k) & (B > k)).sum())
        rec.cuts += [int(j) for j, k in zip(jumps, gap) if over(k) < 3]
        whole = float(np.linalg.norm(free[:, None] - free, axis=2).max())
        if whole < SLID or over(int(slid.argmax())) < 3:
            return
        i = np.arange(len(rec))
        rec.T[:, :3, 3] += np.stack([np.interp(i, own, free[:, c]) for c in range(3)], 1)
        # Its place is known again, but not well enough to draw a wall from what it saw while it slid.
        bad = np.flatnonzero(slid > min(.04, slid.max() * .9))
        rec.loose.append((int(own[bad[0]]), int(own[bad[-1] + 1])))
        self.say(f'  {rec.name}: the phone slid by {whole * 100:.0f} cm around {rec.t[jumps[0]] - rec.t[0]:.0f} s. Put right from the pictures before and after')

    def stray(self):
        """Stretches between two jumps that nothing ties to the rest. Where they belong is not known, so they must not draw walls."""
        for n, rec in enumerate(self.recs):
            part = lambda i: int(np.searchsorted(rec.cuts, i, side='left'))
            count = len(rec.cuts) + 1
            tied = np.eye(count, dtype=int) * 9
            for a, b, *_ in self.links:
                if a[0] == n == b[0]:
                    p, q = part(a[1]), part(b[1])
                    tied[p, q] += 1
                    tied[q, p] += 1
            tied = np.linalg.matrix_power((tied >= 3).astype(float), count) > 0
            ends = [0, *(k + 1 for k in rec.cuts), len(rec)]
            long = np.diff(ends)
            most = max(range(count), key=lambda p: long[tied[p]].sum())
            lost = [(ends[p], ends[p + 1]) for p in range(count) if not tied[most, p]]
            rec.loose += lost
            for a, b in lost:
                self.say(f'  {rec.name}: the phone lost its place, and nothing ties {rec.t[a] - rec.t[0]:.0f} to {rec.t[b - 1] - rec.t[0]:.0f} s to the rest. That part is left out')

    def again(self):
        """Places that one recording came back to."""
        self.mend()
        for n, rec in enumerate(self.recs):
            pairs = self._meet(n, n)
            got = self._compare(pairs)
            self.links += got
            self.say(f'  {rec.name}: {len(got)} times the same place was seen again')
        self.stray()

    def join(self):
        """Bring recordings into common axes through pictures that both could have taken. Gives the groups that belong together."""
        groups, left, known = [[0]], list(range(1, len(self.recs))), {}
        placed = groups[0]
        while left:
            best = None
            for a in left:
                for b in placed:
                    # What is placed does not move again, so each pair is compared once.
                    if (a, b) not in known:
                        known[a, b] = self._bridge(a, b)
                    got = known[a, b]
                    if got and (best is None or got[1] > best[1]):
                        best = (*got, a, b)
            if best is None:
                # Go on with the rest, to say which recordings do belong together.
                groups.append([left[0]])
                placed = groups[-1]
                left.remove(placed[0])
                continue
            G, votes, a, b = best
            self.recs[a].T = G @ self.recs[a].T
            got = self._compare(self._meet(a, b, 14))
            self.links += got
            self.say(f'  {self.recs[a].name} joined to {self.recs[b].name}: {votes} pictures agree, then {len(got)} shared places')
            placed.append(a)
            left.remove(a)
        return groups

    def _bridge(self, a, b, few=250, most=400):
        """The move from one recording to another that most shared pictures agree on."""
        ka, kb = ([k for k in self.keys if k[0] == n and len(self.found[k][0]) > 40][::2] for n in (a, b))
        ka, kb = ka[::max(1, len(ka) // 250)], kb[::max(1, len(kb) // 400)]
        if not ka or not kb:
            return None

        # A quick look at the strongest marks finds the pictures worth comparing in full.
        def look(k):
            da = self.found[k][1][:few]
            return [len(pairs_of(da, self.found[q][1][:few])[0]) for q in kb]
        with ThreadPoolExecutor(workers()) as pool:
            alike = np.array(list(pool.map(look, ka)))
        order = np.argsort(-alike, axis=None)[:most]
        got = self._compare([(ka[i], kb[j]) for i, j in zip(*np.unravel_index(order, alike.shape))])
        moves = [(self.recs[b].T[q[1]] @ T @ np.linalg.inv(self.recs[a].T[k[1]]), len(x), k[1], q[1]) for k, q, x, y, T in got]
        moves = [m for m in moves if m[0][1, 1] > np.cos(np.radians(5))]  # Both know which way is up.
        if not moves:
            return None
        middle = self.recs[a].T[:, :3, 3].mean(0)
        angle, at = np.array([np.arctan2(G[0, 2], G[0, 0]) for G, *_ in moves]), np.array([move(G, middle) for G, *_ in moves])
        close = (np.abs(np.angle(np.exp(1j * (angle[:, None] - angle)))) < np.radians(8)) & (np.linalg.norm(at[:, None] - at, axis=2) < .7)
        own = close[close.sum(1).argmax()]
        # Several pictures from different moments must agree. One look-alike corner is not enough.
        times = {(m[2] // 30, m[3] // 30) for m, o in zip(moves, own) if o}
        if len(times) < 3:
            return None
        G = np.eye(4)
        turn = np.angle(np.exp(1j * angle[own]).mean())
        G[:3, :3] = Rotation.from_euler('y', turn).as_matrix()
        G[:3, 3] = np.median(at[own], 0) - G[:3, :3] @ middle
        return G, int(own.sum())


# Bending the path

class Bend:
    """Pieces of about a second, each free to turn and shift a little."""

    def __init__(self, recordings, links):
        self.recs = recordings
        total = sum(r.t[-1] - r.t[0] for r in recordings)
        each = max(1., total / MOST)
        self.nodes = [(n, i) for n, r in enumerate(recordings) for i in range(0, len(r), max(1, round(each / r.step)))]
        self.own = {n: np.array([i for m, i in self.nodes if m == n]) for n in range(len(recordings))}
        self.first = {n: next(k for k, q in enumerate(self.nodes) if q[0] == n) for n in self.own}
        self.c = np.array([recordings[n].T[i, :3, 3] for n, i in self.nodes])
        self.N = len(self.nodes)
        self.R, self.t = np.tile(np.eye(3), (self.N, 1, 1)), np.zeros((self.N, 3))
        self.links = [(self.node(*a), self.node(*b), move(recordings[a[0]].T[a[1]], x), move(recordings[b[0]].T[b[1]], y), a[0] != b[0]) for a, b, x, y, _ in links]
        self.links = [q for q in self.links if q[0] != q[1]]
        self.loose = np.array([any(a <= i < b for a, b in getattr(recordings[n], 'loose', [])) for n, i in self.nodes], bool)
        ups = [r.upright(self.own[n]) for n, r in enumerate(recordings)]
        self.up = np.concatenate([u if u is not None else np.tile([0, 1., 0], (len(self.own[n]), 1)) for n, u in enumerate(ups)])
        self.steady = np.concatenate([np.full(len(self.own[n]), .2 if u is None else 1.) for n, u in enumerate(ups)])
        self.soft = np.ones(self.N)
        for n, r in enumerate(recordings):
            for k in getattr(r, 'mended', []):
                self.soft[self.first[n] + max(0, np.searchsorted(self.own[n], k, side='right') - 1)] = 8
        with ThreadPoolExecutor(workers()) as pool:
            self.pieces = list(pool.map(self.piece, range(self.N)))
        self.trees = [cKDTree(p) if len(p) else None for p, _ in self.pieces]

    def node(self, n, i):
        return self.first[n] + int(np.abs(self.own[n] - i).argmin())

    def frames(self, k):
        """The pictures that belong to one piece."""
        n, i = self.nodes[k]
        r, own = self.recs[n], self.own[n]
        half = (own[1] - own[0]) // 2 if len(own) > 1 else 5
        return r, range(max(0, i - half), min(len(r), i + half + 1), max(1, round(.13 / r.step)))

    def piece(self, k, size=.045):
        """Flat surfaces seen in one second."""
        if self.loose[k]:
            return np.zeros((0, 3)), np.zeros((0, 3))
        r, frames = self.frames(k)
        got = [(move(r.T[i], p), n @ r.T[i, :3, :3].T) for i in frames for p, n in [r.surface(i, 3.4)]]
        p, n = np.concatenate([g[0] for g in got]), np.concatenate([g[1] for g in got])
        ok = np.abs(n).sum(1) > 0
        if ok.sum() < 200:
            return np.zeros((0, 3)), np.zeros((0, 3))
        p, n, _ = thin(p[ok], n[ok], size)
        long = np.linalg.norm(n, axis=1)
        flat = long > .97
        return p[flat], n[flat] / long[flat, None]

    def at(self, k, p):
        return (p - self.c[k]) @ self.R[k].T + self.c[k] + self.t[k]

    def misses(self, which):
        """How far apart the two looks at each place are, m."""
        return np.array([np.linalg.norm(np.median(self.at(a, x) - self.at(b, y), 0)) for (a, b, x, y, _), w in zip(self.links, which) if w])

    def _beside(self, k):
        """How two neighbouring pieces moved against each other, and how that changes."""
        a, b = k, k + 1
        v = self.R[a] @ (self.c[b] - self.c[a])
        off = np.r_[Rotation.from_matrix(self.R[b] @ self.R[a].T).as_rotvec(), self.c[b] + self.t[b] - self.c[a] - self.t[a] - v]
        J = np.zeros((6, 12))
        J[:3, :3], J[:3, 6:9], J[3:, :3], J[3:, 3:6], J[3:, 9:] = -np.eye(3), np.eye(3), cross(v)[0], -np.eye(3), np.eye(3)
        return off, J

    def _surfaces(self, pairs, W, M, reach):
        def one(q):
            a, b = q
            s = self.some[a]
            p = W[a][s]
            d, j = self.trees[b].query((p - self.c[b] - self.t[b]) @ self.R[b] + self.c[b], distance_upper_bound=reach)
            m = np.isfinite(d)
            m[m] &= (M[a][s[m]] * M[b][j[m]]).sum(1) > .85
            if m.sum() < 40:
                return None
            p, j = p[m], j[m]
            n, o = M[b][j], W[b][j]
            r = ((p - o) * n).sum(1)
            w = (1 / (1 + (r / max(.012, reach / 4)) ** 2)) ** 2 / .01 ** 2 * min(1, 40 / m.sum())
            J = np.hstack([np.cross(p - self.c[a] - self.t[a], n), n, -np.cross(o - self.c[b] - self.t[b], n), -n])
            return a, b, (J * w[:, None]).T @ J, (J * w[:, None]).T @ r, float(np.median(np.abs(r)))
        with ThreadPoolExecutor(workers()) as pool:
            return [g for g in pool.map(one, pairs, chunksize=16) if g]

    def solve(self, use, rounds=ROUNDS):
        N = self.N
        rng = np.random.default_rng(5)
        self.some = [rng.permutation(len(p))[:900] for p, _ in self.pieces]
        pairs, flat = None, 0.
        for turn, reach in enumerate(rounds):
            H, g = np.zeros((6 * N, 6 * N)), np.zeros(6 * N)

            def add(a, b, h, v):
                for i, x in ((a, 0), (b, 6)):
                    g[6 * i:6 * i + 6] += v[x:x + 6]
                    for j, y in ((a, 0), (b, 6)):
                        H[6 * i:6 * i + 6, 6 * j:6 * j + 6] += h[x:x + 6, y:y + 6]
            for k in range(N - 1):
                if self.nodes[k][0] == self.nodes[k + 1][0]:
                    off, J = self._beside(k)
                    w = np.repeat([1 / np.radians(.08 * self.soft[k]) ** 2, 1 / (.004 * self.soft[k]) ** 2], 3)
                    add(k, k + 1, (J * w[:, None]).T @ J, (J * w[:, None]).T @ off)
            v = np.einsum('nij,nj->ni', self.R, self.up)
            tilt = np.degrees(np.hypot(v[:, 0], v[:, 2]))
            w = 1 / np.radians(self.steady) ** 2 / (1 + (tilt / 2) ** 2)
            for k in range(N):
                # Up stays up: a turn about X moves it along Z, a turn about Z moves it along -X.
                H[6 * k, 6 * k] += w[k]
                H[6 * k + 2, 6 * k + 2] += w[k]
                g[6 * k] += w[k] * v[k, 2]
                g[6 * k + 2] -= w[k] * v[k, 0]
            H[1, 1] += 1e9
            H[3:6, 3:6] += np.eye(3) * 1e9
            for (a, b, x, y, over), ok in zip(self.links, use):
                if not ok:
                    continue
                p, q = self.at(a, x), self.at(b, y)
                r = p - q
                miss = np.linalg.norm(np.median(r, 0))
                w = (1 / (1 + (miss / (.15 if over and turn < 4 else .08 if turn < 4 else .035)) ** 2)) ** 2 / .015 ** 2 * min(1, 12 / len(x))
                J = np.zeros((len(x), 3, 12))
                J[:, :, :3], J[:, :, 3:6], J[:, :, 6:9], J[:, :, 9:] = -cross(p - self.c[a] - self.t[a]), np.eye(3), cross(q - self.c[b] - self.t[b]), -np.eye(3)
                J = J.reshape(-1, 12)
                add(a, b, J.T @ J * w, J.T @ r.ravel() * w)
            if reach:
                W, M = [self.at(k, p) for k, (p, _) in enumerate(self.pieces)], [n @ self.R[k].T for k, (_, n) in enumerate(self.pieces)]
                if pairs is None or turn % 4 == 0:
                    low, high = (np.array([f(w, 0) if len(w) else np.full(3, e) for w in W]) for f, e in ((np.min, 9e9), (np.max, -9e9)))
                    i, j = np.nonzero(np.triu((np.minimum(high[:, None], high) - np.maximum(low[:, None], low)).min(2) > .1, 1))
                    far = np.array([self.nodes[a][0] != self.nodes[b][0] for a, b in zip(i, j)], bool) | (j - i >= 3)
                    keep = (j - i == 1) | far & (rng.random(len(i)) < 14 * N / max(1, far.sum()))
                    pairs = list(zip(i[keep], j[keep]))
                got = self._surfaces(pairs, W, M, reach)
                for a, b, h, v, _ in got:
                    add(a, b, h, v)
                flat = float(np.median([q[4] for q in got])) if got else 0.
            H[np.diag_indices(6 * N)] += 1e-3
            d = -cho_solve(cho_factor(H, overwrite_a=True, check_finite=False), g, check_finite=False).reshape(N, 6)
            self.R = Rotation.from_rotvec(d[:, :3]).as_matrix() @ self.R
            self.t += d[:, 3:]
        return flat

    def run(self):
        """Bend the path. Gives how well places that were kept out of it now meet."""
        n = len(self.links)
        # Pictures a moment apart show nearly the same, so whole stretches are kept out together.
        group = [(a // 4, b // 4) for a, b, *_ in self.links]
        names = sorted(set(group))
        out = {names[i] for i in np.random.default_rng(1).permutation(len(names))[:round(len(names) * .25)]}
        held = np.array([q in out for q in group], bool)
        everything = np.ones(n, bool)
        told = dict(places=n, kept_out=int(held.sum()))
        self.before, self.after = self.misses(everything), np.zeros(0)
        if held.sum() >= 5 and (~held).sum() >= 5:
            self.solve(~held)
            self.after = self.misses(held)
            told['flat'] = round(self.solve(everything, ROUNDS[-4:]) * 100, 2)
        else:
            told['flat'] = round(self.solve(everything) * 100, 2)
        for r, at in zip(self.recs, range(len(self.recs))):
            before = r.T[:, :3, 3].copy()
            r.T = self.moved(at)
            told.setdefault('moved', {})[r.name] = round(float(np.linalg.norm(r.T[:, :3, 3] - before, axis=1).max()) * 100, 1)
        return told

    def moved(self, n):
        """Every pose of a recording, moved with the pieces before and after it."""
        T, own, k0 = self.recs[n].T, self.own[n], self.first[n]
        i = np.arange(len(T))
        a = np.clip(np.searchsorted(own, i, side='right') - 1, 0, len(own) - 1)
        b = np.minimum(a + 1, len(own) - 1)
        w = np.where(b > a, (i - own[a]) / np.maximum(own[b] - own[a], 1), 0)[:, None]
        go = lambda k: np.einsum('nij,nj->ni', self.R[k0 + k], T[:, :3, 3] - self.c[k0 + k]) + self.c[k0 + k] + self.t[k0 + k]
        turn = Rotation.from_matrix(self.R[k0:k0 + len(own)]).as_rotvec()
        out = T.copy()
        out[:, :3, 3] = (1 - w) * go(a) + w * go(b)
        out[:, :3, :3] = Rotation.from_rotvec((1 - w) * turn[a] + w * turn[b]).as_matrix() @ T[:, :3, :3]
        return out


def middle(v):
    """Typical and large miss, in cm."""
    return [round(float(q) * 100, 1) for q in np.percentile(v, (50, 90))] if len(v) else None


def thin(p, n, size):
    """One point for each small cube, with the mean of what fell into it, and how many that were."""
    cell = np.floor(p / size).astype(np.int64)
    cell -= cell.min(0)
    top = cell.max(0) + 1
    _, at, count = np.unique(cell[:, 0] * (top[1] * top[2]) + cell[:, 1] * top[2] + cell[:, 2], return_inverse=True, return_counts=True)
    at = at.ravel()
    mean = lambda v: np.stack([np.bincount(at, v[:, k], len(count)) for k in range(3)], 1) / count[:, None]
    return mean(p), mean(n), count

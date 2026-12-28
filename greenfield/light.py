"""Daylight on the sensor grids and sun through each window, hour by hour, with Radiance."""
import hashlib
import importlib.util
import math
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

from .house import HouseError
from .scene import rotation, scene

JOBS = str(max(1, min(8, (os.cpu_count() or 2) // 2)))
TRACE = f'-h -faf -n {JOBS} -I+ -ab 5 -ad RAYS -as 256 -lw 0.000025 -e MF:1 -f reinhart.cal -b rbin -bn 146 -m skymat'
PHOTOPIC = np.array([.265, .67, .065])


def slant(cosine, layers, solar=True):
    """Share of the straight-on light or heat that glass passes at a slant, from Fresnel's equations.

    Worked out for clear panes. Coated glass follows nearly the same curve once scaled to its own value.
    """
    c = np.clip(np.linspace(0, 1, 181), 1e-6, 1)
    s = np.sqrt(1 - c ** 2) / 1.526
    d = np.sqrt(1 - s ** 2)
    lost = np.exp(-(.0196 * 3.2 if solar else .003 * 3.2) / d)
    total = 0
    for r in (((c - 1.526 * d) / (c + 1.526 * d)) ** 2, ((d - 1.526 * c) / (d + 1.526 * c)) ** 2):
        r1, t1 = r * (1 + lost ** 2 * (1 - r) ** 2 / (1 - (r * lost) ** 2)), lost * (1 - r) ** 2 / (1 - (r * lost) ** 2)
        a1 = 1 - r1 - t1
        # Light up and down between panes, solved pane by pane from the inside out.
        behind, passed, warmth = np.zeros_like(c), np.ones_like(c), np.zeros_like(c)
        for i in range(layers):
            # Pane i counts from the room. Heat it absorbs drifts inwards more the closer it sits to the room.
            gap = 1 / (1 - r1 * behind)
            inward = 1 - (i + .3) / layers if layers > 1 else .28
            absorbed = a1 * (1 + t1 * behind * gap)
            passed, warmth = t1 * gap * passed, absorbed * inward + t1 * gap * warmth
            behind = r1 + t1 ** 2 * behind * gap
        total = total + (passed + warmth * solar) / 2
    return np.interp(cosine, np.linspace(0, 1, 181), total / total[-1])


def radiance():
    """Folder that holds Radiance bin and lib: RADIANCE, an installed pyradiance, or PATH."""
    options = []
    if os.environ.get('RADIANCE'):
        options.append(Path(os.environ['RADIANCE']).expanduser())
    spec = importlib.util.find_spec('pyradiance')
    if spec and spec.origin:
        options.append(Path(spec.origin).parent)
    found = shutil.which('rcontrib')
    if found:
        options.append(Path(found).resolve().parents[1])
    for path in options:
        if (path / 'bin' / 'rcontrib').exists() and (path / 'lib' / 'reinhart.cal').exists():
            return path.resolve()
    raise HouseError('Radiance was not found. Run "pip install pyradiance", or set RADIANCE to the folder with bin and lib')


class Tracer:
    def __init__(self, folder):
        self.folder, self.root = Path(folder), radiance()
        self.env = os.environ | dict(PATH=f'{self.root / "bin"}{os.pathsep}{os.environ["PATH"]}', RAYPATH=f'.{os.pathsep}{self.root / "lib"}')

    def run(self, command, data=None):
        done = subprocess.run(command.split(), input=data, cwd=self.folder, env=self.env, capture_output=True)
        if done.returncode:
            raise HouseError(f'Radiance {command.split()[0]} failed: {done.stderr.decode(errors="replace").strip()[-400:]}')
        return done.stdout

    def octree(self, name, text):
        (self.folder / f'{name}.rad').write_text(text, encoding='utf-8')
        (self.folder / f'{name}.oct').write_bytes(self.run(f'oconv {name}.rad'))

    @property
    def version(self):
        return self.run('rtrace -version').decode().strip()


def coefficients(tracer, house, points, cache=None, fresh=False, quick=False, say=print):
    """Response of each sensor to each patch of sky, plus the light tubes. The slow step, so it is kept."""
    lit, tubes = scene(house), scene(house, sky=False, tubes=True)
    top = max(points[:, 2].max(), *(s['points'][:, 2].max() for s in house.surfaces), *(b['max'][2] for b in house.boxes), *(n['base'] + n['height'] for n in house.neighbours), 5) + 10
    trace = TRACE.replace('RAYS', '4096' if quick else '16384')
    # The last point sits above everything, as a check on the sky itself.
    rays = ''.join(f'{x} {y} {z} 0 0 1\n' for x, y, z in [*points.tolist(), [0, 0, top]]).encode()
    key = hashlib.sha256((lit + tubes + trace + tracer.version).encode() + rays).hexdigest()
    kept = Path(cache) / f'{key}.npz' if cache else None
    if kept and kept.exists() and not fresh:
        with np.load(kept) as data:
            return data['sky'], data['tubes'], data['spread']
    say('Tracing the sky…')
    tracer.octree('dark', scene(house, blocked=house.glazing))
    dark = np.frombuffer(tracer.run(f'rtrace -h -faf -I+ -ab 1 -ad 512 -aa 0 -n {JOBS} dark.oct', rays), np.float32).reshape(-1, 3)[:, 1]
    if abs(dark[-1] - math.pi) > .08:
        raise HouseError('Sky check failed. The outdoor reference point is covered')
    leaks = [i for i in np.flatnonzero(dark[:-1] > 1e-4)]
    if leaks:
        rooms = sorted({house.sensors[i][0] for i in leaks})
        raise HouseError(f'Light gets in with every window covered, in {", ".join(rooms)}. Look for gaps between walls, ceilings and roof')
    tracer.octree('lit', lit)
    first, second = (np.frombuffer(tracer.run(f'rcontrib {trace} lit.oct', rays), np.float32).reshape(len(points) + 1, 146, 3)[:, :, 1] for _ in range(2))
    sky, spread = (first + second) / 2, (first - second)[:-1] / 2
    if abs(sky[-1].sum() - math.pi) > .08 or not np.isfinite(sky).all():
        raise HouseError('Sky check failed. The sky does not add up')
    share = np.zeros(len(points))
    if house.tubes:
        tracer.octree('tubes', tubes)
        share = np.frombuffer(tracer.run(f'rtrace -h -faf -I+ -ab 3 -ad 768 -as 64 -aa .08 -ar 120 -lw .00005 -n {JOBS} tubes.oct', rays),
                              np.float32).reshape(-1, 3)[:-1, 1] * 179 / 10000
    if kept:
        kept.parent.mkdir(parents=True, exist_ok=True)
        part = kept.with_suffix('.part.npz')
        np.savez(part, sky=sky, tubes=share, spread=spread)
        os.replace(part, kept)
    return sky, share, spread


def sees_sky(tracer, points, directions):
    """Whether each ray leaves through an opening and reaches the sky."""
    out = []
    for start in range(0, len(directions), 300):
        d = directions[start:start + 300]
        rays = np.empty((len(points), len(d), 6), np.float32)
        rays[:, :, :3], rays[:, :, 3:] = points[:, None], d
        hits = tracer.run(f'rtrace -h -ffa -om -n {JOBS} open.oct', rays.tobytes()).split()
        out.append((np.asarray(hits) == b'skymat').reshape(len(points), len(d)))
    return np.hstack(out)


def tree_factor(house, points, directions, months, clear):
    """Share of direct sun that passes the tree crowns, taking the densest crown on the way."""
    out = np.ones(clear.shape, np.float32)
    turn = rotation(house.site['bearing'])
    i, j = np.nonzero(clear)
    for t in house.trees:
        to = turn @ np.array(t['centre'], float) - points[i]
        ahead = np.einsum('ij,ij->i', to, directions[j])
        hit = (ahead > 0) & (np.einsum('ij,ij->i', to, to) - ahead ** 2 < t['radius'] ** 2)
        passed = np.where(np.isin(months[j[hit]], t['leaf_months']), t['in_leaf'], t['bare'])
        out[i[hit], j[hit]] = np.minimum(out[i[hit], j[hit]], passed)
    return out


def sky_patches():
    """Centres and sizes of the 145 sky patches, X east and Y north."""
    rays, size = [], []
    for i, n in enumerate([30, 30, 24, 24, 18, 12, 6, 1]):
        alt = math.radians(6 + 12 * i)
        for j in range(n):
            az = 2 * math.pi * j / n
            rays.append([math.sin(az) * math.cos(alt), math.cos(az) * math.cos(alt), math.sin(alt)])
            size.append(2 * math.pi / n * (math.sin(math.radians(min(90, (i + 1) * 12))) - math.sin(math.radians(i * 12))))
    return np.array(rays), np.array(size)


def hourly_sky(tracer, house, w):
    s = house.site
    text = (f'place site\nlatitude {s["latitude"]}\nlongitude {-s["longitude"]}\ntime_zone {-15 * w.offset}\n'
            f'site_elevation {s["elevation"]}\nweather_data_file_units 1\n')
    text += ''.join('%d %d %.1f %g %g\n' % row for row in zip(w.dates[:, 0], w.dates[:, 1], w.hour, w.direct_n, w.diffuse_h))
    (tracer.folder / 'sky.wea').write_text(text, encoding='utf-8')
    sky = np.frombuffer(tracer.run('gendaymtx -m 1 -s -h -of sky.wea'), np.float32).reshape(146, 8760, 3) @ PHOTOPIC
    sky[0] = 0
    return sky


def solve(tracer, house, w, cache=None, fresh=False, daylight=True, quick=False, say=print):
    """Hourly light on each sensor, sun heat through each window, and sun on each outside surface."""
    turn = rotation(house.site['bearing'])
    sky = hourly_sky(tracer, house, w)
    up = np.flatnonzero((w.sun[:, 2] > 0) & ((w.direct_lx > 0) | (w.direct_n > 0)))
    sun, months = w.sun[up], w.dates[up, 0]
    rays, size = sky_patches()
    flat = (size * rays[:, 2]) @ sky[1:]
    sky[1:, (flat < 1e-8) & (w.diffuse_h > 0)] = 1
    dome = sky[1:] * w.diffuse_h / np.maximum(1e-10, (size * rays[:, 2]) @ sky[1:])
    below = rays * [1, 1, -1]
    out = {}
    if daylight:
        points = np.array([s[1:] for s in house.sensors]) @ turn.T
        response, share, spread = coefficients(tracer, house, points, cache, fresh, quick, say)
        sky = np.where((response[-1] @ sky < 1e-8) & (w.diffuse_lx > 0), 1, sky)
        sky /= np.maximum(1e-12, response[-1] @ sky)
        scale = sky * w.diffuse_lx
        # Two half traces differ by chance. Their gap shows how far a result could move.
        out.update(diffuse=response[:-1] @ scale, tubes=share[:, None] * w.diffuse_lx, wobble=spread @ scale)
        say('Following the sun…')
        direct = np.zeros_like(out['diffuse'])
        for name in dict.fromkeys((o.glazing, tuple(np.round(o.normal, 4))) for o in house.windows):
            glazing, normal = name
            # Obscured glass scatters the beam, so it brings no direct sun to a work surface.
            if house.glazing[glazing]['obscured']:
                continue
            same = [o.id for o in house.windows if (o.glazing, tuple(np.round(o.normal, 4))) == name]
            tracer.octree('open', scene(house, empty=same, blocked=[o.id for o in house.openings if o.id not in same]))
            clear = sees_sky(tracer, points, sun)
            passed = house.glazing[glazing]['vt'] * slant(sun @ (turn @ normal), house.glazing[glazing]['layers'], solar=False)
            direct[:, up] += clear * w.direct_lx[up] * sun[:, 2] * passed * tree_factor(house, points, sun, months, clear)
        out['direct'] = direct

    gains = []
    if house.windows:
        samples = [o.samples() for o in house.windows]
        pts = np.vstack([[o.wall.point(u, z) for u, z, _ in s] for o, s in zip(house.windows, samples)]) @ turn.T
        tracer.octree('open', scene(house, empty=house.glazing))
        clear, sky_seen = sees_sky(tracer, pts, sun), sees_sky(tracer, pts, rays)
        shaded = clear * tree_factor(house, pts, sun, months, clear)
        tracer.octree('open', scene(house, empty=house.glazing, ground='sky'))
        ground_seen = sees_sky(tracer, pts, below)
        start = 0
        for o, s in zip(house.windows, samples):
            ids, part = slice(start, start + len(s)), s[:, 2] / s[:, 2].sum()
            start = ids.stop
            normal, glass = turn @ o.normal, house.glazing[o.glazing]

            def through(directions):
                cosine = np.maximum(0, directions @ normal)
                return cosine * slant(cosine, glass['layers'])
            scattered = ((part @ sky_seen[ids]) * size * through(rays)) @ dome
            scattered += w.global_h * house.site['ground_reflectance'] * ((part @ ground_seen[ids]) @ (size * through(below))) / np.pi
            beam = through(sun) * w.direct_n[up]
            bare, trees = scattered.copy(), scattered.copy()
            bare[up] += (part @ clear[ids]) * beam
            trees[up] += (part @ shaded[ids]) * beam
            area = s[:, 2].sum()
            k = area * glass['g'] / 1000
            gains.append(dict(id=o.id, room=o.rooms[0], normal=normal, glass_m2=area, kWh=trees * k, bare_kWh=bare * k))
    outer = {}
    for f in house.envelope['surfaces']:
        if f['normal'] is not None and f['sky'] and f['layers']:
            key = tuple(np.round(f['normal'], 4))
            if key not in outer:
                n = turn @ f['normal']
                outer[key] = (size * np.maximum(0, rays @ n)) @ dome + np.maximum(0, w.sun @ n) * w.direct_n * (w.sun[:, 2] > 0)
                outer[key] += w.global_h * house.site['ground_reflectance'] * (1 - n[2]) / 2
    return out | dict(gains=gains, outer=outer)

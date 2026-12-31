"""An invented house, and what a phone would record while someone walks through it. Every size is known exactly.

The recordings have the faults of real ones: a path that drifts, a jump in the tracking, a video that runs one picture late,
noise in the depth, furniture in front of the walls, and a second recording with its own idea of where zero is and which way is ahead.
"""
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial.transform import Rotation, Slerp

W, H, F = 384, 288, 247.5
FPS = 10
SENSOR = np.array([[0, -1, 0], [-1, 0, 0], [0, 0, -1.]])  # From the axes of the motion sensor to those of the camera.
UP = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0.]])  # From plan axes, Z up, to the axes of the recording, Y up.

# Inside faces of the rooms: west, south, east, north, floor, ceiling.
ROOMS = {'Hall': (0, 0, 2.4, 5, 0, 2.5), 'Kitchen': (2.52, 0, 6.52, 5, 0, 2.5), 'Studio': (0, 0, 6.52, 5, 2.75, 5.1)}
OUT = .4
# Holes in the walls: west, south, bottom, east, north, top.
DOOR = (2.3, 1.2, 0, 2.6, 2.05, 2.02)
WINDOWS = {'Kitchen window': (4, -.5, .9, 5.3, .1, 2.1), 'Hall window': (-.5, 3.2, 1, .1, 4.1, 2), 'Studio window': (2.6, 4.9, 3.6, 4.2, 5.5, 4.8)}
WELL = (.1, 3.3, 2.4, 1.3, 4.9, 2.8)  # The opening for the stairs.
FURNITURE = [(5.9, .4, 0, 6.52, 3.2, .9), (3.2, 4.4, 0, 4.4, 5, 2.0), (4.2, 2.2, .7, 5.2, 3.0, .75), (1.9, 3.6, 0, 2.4, 4.6, 1.1), (4.8, .3, 2.75, 6.2, 2.2, 3.25), (0, .5, 2.75, .5, 1.9, 4.6)]


def without(box, hole):
    """The pieces of a box that are left around a hole."""
    a, b = np.array(box[:3], float), np.array(box[3:], float)
    c, d = np.maximum(a, hole[:3]), np.minimum(b, hole[3:])
    if (c >= d).any():
        return [tuple(box)]
    out = []
    for k in range(3):
        for low, high in ((a[k], c[k]), (d[k], b[k])):
            if high - low > 1e-9:
                p, q = a.copy(), b.copy()
                p[k], q[k] = low, high
                out.append((*p, *q))
        a[k], b[k] = c[k], d[k]
    return out


def solids():
    x, y, top = 6.52, 5, 5.1
    boxes = [(-OUT, -OUT, 0, x + OUT, 0, top), (-OUT, y, 0, x + OUT, y + OUT, top), (-OUT, 0, 0, 0, y, top), (x, 0, 0, x + OUT, y, top), (2.4, 0, 0, 2.52, y, 2.5),
             (-OUT, -OUT, -.3, x + OUT, y + OUT, 0), (0, 0, 2.5, x, y, 2.75), (-OUT, -OUT, top, x + OUT, y + OUT, top + .3)]
    for hole in (DOOR, WELL, *WINDOWS.values()):
        boxes = [p for b in boxes for p in without(b, hole)]
    # Something to see outside each window, well behind it.
    return np.array(boxes + FURNITURE + [(-9, -9, -1, 15, -8, 8), (-9, 13, -1, 15, 14, 8), (-9, -9, -1, -8, 14, 8)], np.float32)


BOXES = solids()


def cast(eye, rays, boxes=BOXES):
    """Distance along each ray to the first surface, and which box and face it is."""
    best, which = np.full(len(rays), np.inf, np.float32), np.zeros(len(rays), int)
    with np.errstate(divide='ignore', invalid='ignore'):
        inv = 1 / rays
        for i, b in enumerate(boxes):
            p, q = (b[:3] - eye) * inv, (b[3:] - eye) * inv
            near, far = np.fmin(p, q), np.fmax(p, q)
            face = near.argmax(1)
            a, z = np.take_along_axis(near, face[:, None], 1)[:, 0], far.min(1)
            hit = (a < z) & (a > .02) & (a < best)
            best[hit], which[hit] = a[hit], i * 3 + face[hit]
    return best, which


def noise(p, which):
    """A pattern fixed to the surfaces: patches of several sizes, different everywhere."""
    out = np.zeros(len(p), np.float32)
    for size, part in ((.31, .35), (.11, .35), (.04, .3)):
        c = np.floor(p / size + 1e-3 * which[:, None]).astype(np.int64)
        v = (c[:, 0] * 73856093 ^ c[:, 1] * 19349663 ^ c[:, 2] * 83492791 ^ which * 2654435761) & 0xffffffff
        v = ((v ^ (v >> 13)) * 1274126177) & 0xffffffff
        out += part * ((v ^ (v >> 16)) & 1023) / 1023
    return out


def view(way, tilt=0.):
    """Axes of a camera that looks along a compass-free angle on the plan and up by some degrees."""
    a, b = np.radians(way), np.radians(tilt)
    ahead = np.array([np.cos(a) * np.cos(b), np.sin(a) * np.cos(b), np.sin(b)])
    right = np.array([np.sin(a), -np.cos(a), 0])
    return np.stack([right, np.cross(ahead, right), ahead], 1)


def walk(stops, speed=.55, turn=48):
    """Poses along stops of (x, y, height of the phone, way it looks, tilt), at a steady pace."""
    t = [0.]
    for a, b in zip(stops, stops[1:]):
        t.append(t[-1] + max(np.linalg.norm(np.subtract(b[:3], a[:3])) / speed, abs(b[3] - a[3]) / turn, abs(b[4] - a[4]) / 30, .1))
    s = np.arange(0, t[-1], 1 / FPS)
    at = np.stack([np.interp(s, t, [p[k] for p in stops]) for k in range(5)], 1)
    kernel = np.ones(5) / 5
    at = np.stack([np.convolve(np.pad(c, 2, mode='edge'), kernel, 'valid') for c in at.T], 1)
    T = np.tile(np.eye(4), (len(s), 1, 1))
    T[:, :3, 3], T[:, :3, :3] = at[:, :3], [view(a, b) for a, b in at[:, 3:]]
    return s, T


GROUND = [(1.2, .7, 1.5, 90, 0), (1.2, 2.6, 1.5, 90, 10), (1.2, 2.6, 1.5, 180, 0), (1.2, 2.6, 1.5, 270, -15), (1.2, 2.6, 1.5, 360, 0), (1.3, 1.6, 1.5, 360, -10), (3.4, 1.6, 1.5, 360, 0), (3.4, 1.6, 1.5, 450, 5),
          (3.4, 3.4, 1.5, 450, -20), (3.4, 3.4, 1.5, 360, 0), (5.3, 3.6, 1.5, 360, -20), (5.3, 3.6, 1.5, 270, 0), (5.3, 1.3, 1.5, 270, 15), (5.3, 1.3, 1.5, 180, 0), (5.3, 1.3, 1.5, 90, 0), (4.6, 1.6, 1.5, 180, 0), (3.4, 1.6, 1.5, 180, 0),
          (1.2, 1.6, 1.5, 180, 0), (1.2, 1.6, 1.5, 90, 10), (1.2, .7, 1.5, 90, 0), (1.2, .7, 1.5, 45, 0), (1.2, 2.6, 1.5, 90, 10), (1.2, 2.6, 1.5, 180, 0), (1.2, 2.6, 1.5, 270, 0)]
STAIRS = [(1.2, .9, 1.5, 90, 5), (1.2, 2.6, 1.5, 90, 10), (1.2, 2.6, 1.5, 180, 0), (1.2, 2.6, 1.5, 90, 20), (.7, 4.0, 1.6, 90, 25), (.7, 4.0, 2.6, 90, 10), (.7, 4.0, 4.2, 90, -10), (.7, 4.0, 4.2, 0, 0), (2.4, 3.6, 4.2, 0, 0), (2.4, 3.6, 4.2, 90, -10), (2.4, 3.6, 4.2, 180, -20), (2.4, 3.6, 4.2, 270, 0),
          (2.4, 1.6, 4.2, 270, 0), (2.4, 1.6, 4.2, 360, -10), (4.0, 1.6, 4.2, 360, 0), (4.0, 3.2, 4.2, 360, 10), (4.0, 3.2, 4.2, 450, 0), (4.0, 3.2, 4.2, 540, 0), (2.4, 3.2, 4.2, 540, 0), (2.4, 3.2, 4.2, 450, -10), (2.4, 3.2, 4.2, 360, 0), (2.4, 3.2, 4.2, 270, -10)]


def record(folder, stops, seed=1, start=((0, 0, 0), 0), drift=1., jump=None, late=1, sensor=True, boxes=BOXES, light=0):
    """Write one recording as the Stray Scanner app does. Gives the true poses, in plan axes, for comparison. Another light makes every surface look different."""
    folder, rng = Path(folder), np.random.default_rng(seed)
    for name in ('depth', 'confidence'):
        (folder / name).mkdir(parents=True, exist_ok=True)
    t, T = walk(stops)
    n = len(t)

    def rays(w, h):
        f = F * w / W
        u, v = np.meshgrid(np.arange(w), np.arange(h))
        return np.stack([(u - (w / 2 - .5)) / f, (v - (h / 2 - .5)) / f, np.ones(u.shape)], -1).reshape(-1, 3).astype(np.float32)
    wide, small = rays(W, H), rays(256, 192)

    def picture(i):
        eye, turn = T[i, :3, 3].astype(np.float32), T[i, :3, :3].T.astype(np.float32)
        d, _ = cast(eye, small @ turn, boxes)
        g = np.random.default_rng(seed * 100000 + i)
        seen = d < 5
        d = np.where(seen, d, 0)
        d = np.where(seen, d + g.normal(0, .004, len(d)) + .002 * d * g.normal(), 0)
        cv2.imwrite(str(folder / f'depth/{i:06d}.png'), np.round(d * 1000).astype(np.uint16).reshape(192, 256))
        cv2.imwrite(str(folder / f'confidence/{i:06d}.png'), (seen * 2).astype(np.uint8).reshape(192, 256))
        r = wide @ turn
        d, which = cast(eye, r, boxes)
        return (40 + 190 * noise(eye + r * np.minimum(d, 50)[:, None], which + 1000 * light)).astype(np.uint8).reshape(H, W)
    out = cv2.VideoWriter(str(folder / 'rgb.mp4'), cv2.VideoWriter_fourcc(*'mp4v'), FPS, (W, H))
    with ThreadPoolExecutor(6) as pool:
        pictures = list(pool.map(picture, range(n)))
    for i in range(n):
        out.write(cv2.cvtColor(pictures[min(n - 1, i + late)], cv2.COLOR_GRAY2BGR))
    out.release()

    # The phone's own idea of its path: every step a little wrong, always to the same side, and one step quite wrong.
    raw = [np.eye(4)]
    lean = np.array([.0, .014, .0]) * drift
    for i in range(1, n):
        step = np.linalg.inv(T[i - 1]) @ T[i]
        wrong = np.eye(4)
        wrong[:3, :3] = Rotation.from_euler('xyz', T[i, :3, :3].T @ UP.T @ lean + rng.normal(0, .004, 3) * drift, degrees=True).as_matrix()
        step[:3, 3] *= 1 + .006 * drift
        if i == jump:
            wrong[:3, :3] = Rotation.from_euler('xyz', (1, 5, 0), degrees=True).as_matrix()
            wrong[:3, 3] = .2, 0, .1
        raw.append(raw[-1] @ step @ wrong)
    first = np.eye(4)
    first[:3, :3], first[:3, 3] = Rotation.from_euler('y', start[1], degrees=True).as_matrix() @ UP @ T[0, :3, :3], start[0]
    raw = first @ np.array(raw)
    q = Rotation.from_matrix(raw[:, :3, :3]).as_quat()
    with open(folder / 'odometry.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow('timestamp, frame, x, y, z, qx, qy, qz, qw, fx, fy, cx, cy, distortion_center_x, distortion_center_y'.split(','))
        for i in range(n):
            w.writerow([f'{1000 + t[i]:.6f}', f' {i:06d}', *(f' {v:.7f}' for v in (*raw[i, :3, 3], *q[i], F, F, W / 2 - .5, H / 2 - .5)), ' ', ' '])
    (folder / 'camera_matrix.csv').write_text(f'{F}, 0.0, {W / 2 - .5}\n0.0, {F}, {H / 2 - .5}\n0.0, 0.0, 1.0\n')
    if sensor:
        s = np.arange(0, t[-1], .01)
        true = Slerp(t, Rotation.from_matrix(T[:, :3, :3]))
        now, soon = true(s), true(np.minimum(s + .01, t[-1]))
        turning = (now.inv() * soon).as_rotvec() / .01 @ SENSOR
        pull = now.inv().apply([0, 0, -1.]) @ SENSOR
        rows = np.c_[1000 + s, pull + rng.normal(0, .01, pull.shape), turning + rng.normal(0, .002, turning.shape)]
        np.savetxt(folder / 'imu.csv', rows, delimiter=',', fmt='%.7f', header='timestamp, a_x, a_y, a_z, alpha_x, alpha_y, alpha_z', comments='')
    return t, T


def house(folder):
    """Two recordings that overlap in the hall: the ground floor, and up the stairs."""
    folder = Path(folder)
    return {'ground': record(folder / 'ground', GROUND, 1, jump=310), 'stairs': record(folder / 'stairs', STAIRS, 2, ((3, .4, -2), 137), .8)}


# A second house: a cellar, a stair with a landing that goes up beside it, and a ground floor behind a door at the top.
RISE, GOING = 2.5 / 14, .25
TALL_ROOMS = {'Cellar': (2.12, 0, 5.4, 3, 0, 2.2), 'Hall': (2.12, 0, 4.6, 4.2, 2.5, 4.9), 'Room': (4.72, 0, 8, 4.2, 2.5, 4.9)}
FLIGHTS = [(0, .9, 0, .95, 2.4, 1.25, 'south'), (1.05, .9, 1.25, 2, 2.4, 2.5, 'north')]
LANDING = (0, 2.4, 1.05, 2, 3.4, 1.25)


def stair_house():
    X, Y, top = 8, 4.2, 4.9
    boxes = [(-OUT, -OUT, -.3, X + OUT, Y + OUT, 0), (-OUT, -OUT, top, X + OUT, Y + OUT, top + .3), (-OUT, -OUT, 0, X + OUT, 0, top), (-OUT, Y, 0, X + OUT, Y + OUT, top), (-OUT, 0, 0, 0, Y, top), (X, 0, 0, X + OUT, Y, top),
             (0, 3.4, 0, 2, Y, top), (2, 0, 0, 2.12, Y, top), (4.6, 0, 2.5, 4.72, Y, top), (2.12, 3, 0, X, Y, 2.2), (5.4, 0, 0, X, 3, 2.2), (2, 0, 2.2, X, Y, 2.5), (0, 0, 2.2, 2, .9, 2.5), (.95, .9, 0, 1.05, 2.4, 2.3), LANDING]
    for hole in ((1.9, .05, 0, 2.2, .85, 2), (1.9, .05, 2.5, 2.2, .85, 4.5), (4.5, 2.5, 2.5, 4.8, 3.4, 4.5)):
        boxes = [p for b in boxes for p in without(b, hole)]
    for k in range(1, 7):
        boxes += [(0, .9 + GOING * (k - 1), 0, .95, .9 + GOING * k, RISE * k), (1.05, 2.4 - GOING * k, 1.05 + RISE * k, 2, 2.4 - GOING * (k - 1), 1.25 + RISE * k)]
    return np.array(boxes + [(4.6, 2.2, 0, 5.4, 3, 1.4), (3.2, 0, 0, 4.2, .4, 1.8), (2.12, 3.6, 2.5, 3, 4.2, 3.6), (6.5, 0, 2.5, 8, .6, 4.5), (7, 2, 2.5, 8, 4, 3.0)], np.float32)


ABOVE = [(3.4, 2.6, 4.0, 180, -10), (3.4, 2.6, 4.0, 270, -10), (3.4, .9, 4.0, 270, 0), (3.4, .9, 4.0, 180, -10), (3.4, .9, 4.0, 90, -10), (3.4, 2.8, 4.0, 90, 5), (3.4, 2.9, 4.0, 0, 0), (5.6, 2.9, 4.0, 0, -15), (5.9, 2.6, 4.0, -90, -10), (5.9, 1.6, 4.0, -180, -10), (5.9, 2.4, 4.0, -270, 0), (5.9, 2.9, 4.0, -180, 0),
         (3.4, 2.9, 4.0, -180, 0), (3.4, 2.6, 4.0, -180, -10), (3.4, 2.6, 4.0, -90, -10), (3.4, 1.4, 4.0, -90, 0)]
BELOW = [(3.4, 1.5, 1.5, 0, -10), (3.4, 1.5, 1.5, 90, -10), (3.4, 1.5, 1.5, 180, 0), (3.4, 1.5, 1.5, 270, -10), (3.4, 1.5, 1.5, 360, 0), (3.4, 1.2, 1.5, 540, 0), (2.5, .45, 1.5, 540, 0), (1.2, .45, 1.5, 540, -10), (.5, .5, 1.5, 450, -25), (.5, .9, 1.6, 450, -30), (.5, 2.4, 2.75, 450, -25), (.6, 2.9, 2.75, 360, -20),
         (1.4, 2.9, 2.75, 270, -10), (1.5, 2.4, 2.9, 270, -10), (1.5, .9, 4.0, 270, -15), (1.4, .5, 4.0, 360, -5), (1.5, .5, 4.0, 380, 0), (1.5, .5, 4.0, 345, 0), (1.3, .5, 4.0, 270, 0), (1.4, .6, 4.0, 90, -35), (1.5, .9, 4.0, 90, -35), (1.5, 2.4, 2.75, 90, -20), (.6, 2.9, 2.75, 180, -20), (.5, 2.4, 2.7, 270, -30), (.5, .9, 1.5, 270, -20), (1.2, .45, 1.5, 360, 0), (3.2, .9, 1.5, 360, 0), (3.4, 1.5, 1.5, 360, -10)]


def tall_house(folder):
    """Two recordings that share no picture: the ground floor, and the cellar with the stair up to its open door."""
    folder, boxes = Path(folder), stair_house()
    return {'above': record(folder / 'above', ABOVE, 3, boxes=boxes), 'below': record(folder / 'below', BELOW, 4, ((1, .3, 2), 71), .8, boxes=boxes, light=1)}

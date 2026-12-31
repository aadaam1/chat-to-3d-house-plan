"""One recording of the Stray Scanner app: a video, depth pictures, the path of the phone and its motion sensor.

Needs OpenCV and SciPy, which the rest of the library does not: pip install opencv-python-headless scipy
"""
import csv
from pathlib import Path

import numpy as np

from .house import HouseError

try:
    import cv2
    from scipy.ndimage import median_filter
    from scipy.spatial.transform import Rotation, Slerp
except ImportError:
    cv2 = None

SENSOR = np.array([[0, -1, 0], [-1, 0, 0], [0, 0, -1.]])  # From the axes of the motion sensor to those of the camera.
PICTURE = .33  # Seconds between the pictures that are kept.


def ready():
    if cv2 is None:
        raise HouseError('scan: reading recordings needs two more packages. Install them with: pip install opencv-python-headless scipy')


def picture(file):
    """A picture with its own numbers, or None when it is not there."""
    return cv2.imread(str(file), -1) if file.exists() else None


def move(T, p):
    return p @ T[:3, :3].T + T[:3, 3]


class Recording:
    """Depth is in metres and poses go from the camera (x right, y down, z ahead) to the recording's own axes, with Y up."""

    def __init__(self, name, folder):
        ready()
        self.name, self.folder = name, Path(folder)
        try:
            with open(self.folder / 'odometry.csv', newline='', encoding='utf-8') as f:
                head, *rows = [[c.strip() for c in r] for r in csv.reader(f) if r]
        except (OSError, ValueError):
            raise HouseError(f'recording {name}: no odometry.csv in {self.folder}. Give the folder the Stray Scanner app made') from None
        col = {h: i for i, h in enumerate(head)}
        if missing := [h for h in ('timestamp', 'frame', 'x', 'y', 'z', 'qx', 'qy', 'qz', 'qw') if h not in col]:
            raise HouseError(f'recording {name}: odometry.csv has no column {", ".join(missing)}')
        try:
            get = lambda *names: np.array([[float(r[col[h]]) for h in names] for r in rows])
            self.t, self.frames = get('timestamp')[:, 0], get('frame')[:, 0].astype(int)
            place, turn = get('x', 'y', 'z'), get('qx', 'qy', 'qz', 'qw')
            try:
                self.lens = get('fx', 'fy', 'cx', 'cy')
            except (KeyError, ValueError, IndexError):
                k = np.loadtxt(self.folder / 'camera_matrix.csv', delimiter=',')
                self.lens = np.tile([k[0, 0], k[1, 1], k[0, 2], k[1, 2]], (len(rows), 1))
        except (ValueError, IndexError, OSError) as err:
            raise HouseError(f'recording {name}: odometry.csv or camera_matrix.csv cannot be read ({err})') from None
        if len(self.t) < 30 or (np.diff(self.t) <= 0).any():
            raise HouseError(f'recording {name}: too short, or its times do not run forwards')
        self.raw = np.tile(np.eye(4), (len(rows), 1, 1))
        self.raw[:, :3, :3], self.raw[:, :3, 3] = Rotation.from_quat(turn).as_matrix(), place
        self.T = self.raw.copy()
        self.step = float(np.median(np.diff(self.t)))
        video = cv2.VideoCapture(str(self.folder / 'rgb.mp4'))
        video.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        self.size = int(video.get(cv2.CAP_PROP_FRAME_WIDTH)), int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.pictures = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        video.release()
        first = next((d for i in range(20) if (d := picture(self.folder / f'depth/{self.frames[i]:06d}.png')) is not None), None)
        if not all(self.size) or first is None:
            raise HouseError(f'recording {name}: rgb.mp4 or the pictures in the depth folder are missing')
        self.high, self.wide = first.shape
        self.gyro = self.up = None
        self._sensor()

    def __len__(self):
        return len(self.t)

    # Reading

    def lens_at(self, i, width):
        """Focal lengths and centre for a picture of this width, with whole numbers in the middle of a dot."""
        s = width / self.size[0]
        f, g, x, y = self.lens[i]
        return f * s, g * s, (x + .5) * s - .5, (y + .5) * s - .5

    def depth(self, i, sure=2, far=4., edges=True):
        """Depth in metres, 0 where the phone was not sure. Without edges, dots that hang between two surfaces go too."""
        d = picture(self.folder / f'depth/{self.frames[i]:06d}.png')
        if d is None:
            return np.zeros((self.high, self.wide), np.float32)
        d = d.astype(np.float32) / 1000
        c = picture(self.folder / f'confidence/{self.frames[i]:06d}.png')
        ok = (d > .25) & (d < far)
        if c is not None:
            ok &= c >= sure
        if not edges:
            k = np.ones((3, 3), np.uint8)
            ok &= cv2.dilate(d, k) - cv2.erode(d, k) < .05 + .04 * d
        return np.where(ok, d, 0)

    def points(self, i, d, every=1):
        """Points in front of the camera, one for each dot with a depth."""
        f, g, x, y = self.lens_at(i, self.wide)
        v, u = np.nonzero(d[::every, ::every])
        z = d[::every, ::every][v, u]
        return np.stack([(u * every - x) / f * z, (v * every - y) / g * z, z], 1)

    def surface(self, i, far=3.6, every=2):
        """Points with the direction their surface faces, zero where that is not clear."""
        d = self.depth(i, 2, far)
        f, g, x, y = self.lens_at(i, self.wide)
        u, v = np.meshgrid(np.arange(self.wide, dtype=np.float32), np.arange(self.high, dtype=np.float32))
        seen = (d > 0).astype(np.float32)
        near = cv2.blur(seen, (5, 5))
        soft = cv2.blur(d, (5, 5)) / np.maximum(near, 1e-6)
        p = np.dstack([(u - x) / f * soft, (v - y) / g * soft, soft])
        a, b = np.zeros_like(p), np.zeros_like(p)
        a[:, 3:-3], b[3:-3] = p[:, 6:] - p[:, :-6], p[6:] - p[:-6]
        n = np.cross(b, a)
        size = np.linalg.norm(n, axis=2)
        k = np.ones((7, 7), np.uint8)
        flat = (cv2.dilate(d, k) - cv2.erode(np.where(seen > 0, d, 9).astype(np.float32), k) < .06 + .12 * d) & (near > .99) & (size > 1e-9)
        n = np.where(flat[..., None], n / np.maximum(size, 1e-9)[..., None], 0)
        m = np.zeros(d.shape, bool)
        m[::every, ::every] = d[::every, ::every] > 0
        q = np.stack([(u[m] - x) / f * d[m], (v[m] - y) / g * d[m], d[m]], 1)
        # A surface that is seen faces the camera.
        n = n[m] * -np.sign((n[m] * q).sum(1, keepdims=True))
        return q, n

    # The motion sensor

    def _sensor(self):
        try:
            a = np.genfromtxt(self.folder / 'imu.csv', delimiter=',', skip_header=1)
            a = a[np.isfinite(a).all(1)]
        except (OSError, ValueError):
            return
        if a.ndim != 2 or a.shape[1] < 7 or len(a) < 100 or a[0, 0] > self.t[-1] or a[-1, 0] < self.t[0]:
            return
        self.gyro = a[:, 0], a[:, 4:7] @ SENSOR.T
        self._pull = a[:, 0], a[:, 1:4] @ SENSOR.T

    def gyro_turn(self, i, j):
        """How the camera turned from one pose to another, by the motion sensor alone."""
        t, g = self.gyro
        inside = np.flatnonzero((t > self.t[i]) & (t < self.t[j]))
        q, now = Rotation.identity(), self.t[i]
        for k in inside:
            q, now = q * Rotation.from_rotvec(g[k] * (t[k] - now)), t[k]
        return q * Rotation.from_rotvec(g[min(np.searchsorted(t, self.t[j]), len(g) - 1)] * (self.t[j] - now))

    def upright(self, around):
        """Which way is up at some poses, by the motion sensor and in the recording's axes. None without a sensor that agrees with the path."""
        if self.gyro is None:
            return None
        t, a = self._pull
        m = (t > self.t[0]) & (t < self.t[-1])
        t = t[m]
        w = Slerp(self.t, Rotation.from_matrix(self.T[:, :3, :3]))(t).apply(a[m])
        total = np.r_[np.zeros((1, 3)), np.cumsum(w, 0)]
        low, high = np.searchsorted(t, self.t[around] - 1.5), np.searchsorted(t, self.t[around] + 1.5)
        up = -(total[high] - total[low]) / np.maximum(high - low, 1)[:, None]
        up /= np.maximum(np.linalg.norm(up, axis=1, keepdims=True), 1e-9)
        return up if np.median(up[:, 1]) > np.cos(np.radians(5)) else None

    # Faults

    def speeds(self):
        dt = np.diff(self.t)
        v = np.linalg.norm(np.diff(self.T[:, :3, 3], axis=0), axis=1) / dt
        q = Rotation.from_matrix(self.T[:, :3, :3])
        return v, np.degrees((q[:-1].inv() * q[1:]).magnitude()) / dt

    def jumps(self):
        """Steps where the phone's idea of its place jumped: far more than its neighbours, or than the motion sensor felt."""
        v, w = self.speeds()
        dt = np.diff(self.t)
        # A jump moves the path by centimetres at once, however many pictures there are in a second.
        bad = (v - median_filter(v, 11)) * dt > max(.023, .35 * self.step)
        if self.gyro is not None:
            t, g = self.gyro
            total = np.r_[0, np.cumsum(np.linalg.norm(g[:-1], axis=1) * np.diff(t))]
            felt = np.degrees(np.diff(np.interp(self.t, t, total)))
            inside = (self.t[:-1] > t[0]) & (self.t[1:] < t[-1])
            bad |= inside & (np.abs(w * dt - felt) > np.maximum(1.2 + 6 * self.step, .5 * felt))
        k = np.flatnonzero(bad)
        return [int(i) for i, before in zip(k, np.r_[-99, k[:-1]]) if i - before > 3]

    def repair(self):
        """Replace what happened in each jump: the turn from the motion sensor, the move from the steps around it."""
        found = self.jumps()
        rel = np.linalg.inv(self.T[:-1]) @ self.T[1:]
        reach = max(1, min(2, round(.07 / self.step)))
        for k in found:
            low, high = max(0, k - reach), min(len(rel), k + reach)
            if k + 1 > high:
                high = k + 1
            before, after = rel[max(0, low - 2)], rel[min(len(rel) - 1, high + 1)]
            for j in range(low, high + 1 if high < len(rel) else high):
                rel[j, :3, 3] = (before[:3, 3] + after[:3, 3]) / 2
                rel[j, :3, :3] = (self.gyro_turn(j, j + 1) if self.gyro is not None else Rotation.from_matrix([before[:3, :3], after[:3, :3]]).mean()).as_matrix()
        if found:
            for i in range(max(0, min(found) - 3), len(rel)):
                self.T[i + 1] = self.T[i] @ rel[i]
            self.T[:, :3, :3] = Rotation.from_matrix(self.T[:, :3, :3]).as_matrix()
        return found

    # The video

    def watch(self, folder, width=1280):
        """Go through the video once. Keeps a picture about three times a second, and finds by how many pictures the video runs late."""
        folder.mkdir(parents=True, exist_ok=True)
        every = max(1, round(PICTURE / self.step))
        width = min(width, self.size[0])
        note = folder / 'late.txt'
        if note.exists():
            late, had = (int(v) for v in note.read_text().split())
            if had == len(self):
                return late, every
        video = cv2.VideoCapture(str(self.folder / 'rgb.mp4'))
        video.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        small = []
        while True:
            ok, im = video.read()
            if not ok:
                break
            if len(small) % every == 0:
                cv2.imwrite(str(folder / f'{len(small):06d}.jpg'), cv2.resize(im, (width, round(width * im.shape[0] / im.shape[1])), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 90])
            small.append(cv2.cvtColor(cv2.resize(im, (self.wide // 2, self.high // 2), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY))
        video.release()
        if len(small) < len(self) * .9:
            raise HouseError(f'recording {self.name}: the video holds {len(small)} pictures for {len(self)} poses. Copy the recording again')
        late = self._late(small)
        note.write_text(f'{late} {len(self)}')
        return late, every

    def _late(self, small):
        """Edges in the depth and in the video lie on top of each other when both show the same moment. Only quick turns tell."""
        def edges(im):
            e = np.hypot(cv2.Sobel(im, cv2.CV_32F, 1, 0), cv2.Sobel(im, cv2.CV_32F, 0, 1))
            return e - e.mean()
        _, w = self.speeds()
        n = min(len(self), len(small))
        quick = np.flatnonzero((w[:n - 6] > 25)[5:]) + 5
        if len(quick) < 20:
            return 0
        score = np.zeros(9)
        for i in quick[::max(1, len(quick) // 250)]:
            d = cv2.resize(self.depth(i, 0, 9), (self.wide // 2, self.high // 2), interpolation=cv2.INTER_NEAREST)
            a = edges(np.log(d + 1))
            a = np.minimum(a, .5)
            for k in range(-4, 5):
                b = np.log1p(np.maximum(edges(small[min(n - 1, i + k)].astype(np.float32)), 0))
                b -= b.mean()
                score[k + 4] += (a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-9)
        return int(4 - score.argmax())

    def report(self):
        """What a person should know about this recording before trusting it."""
        v, w = self.speeds()
        sample = range(0, len(self), max(1, len(self) // 60))
        sure = float(np.median([(self.depth(i, 2, 5) > 0).mean() for i in sample]))
        gaps = int((np.diff(self.t) > 4 * self.step).sum())
        missing = sum(not (self.folder / f'depth/{f:06d}.png').exists() for f in self.frames)
        out = dict(name=self.name, seconds=round(float(self.t[-1] - self.t[0])), metres=round(float((v * np.diff(self.t)).sum()), 1), apart=round(float(np.linalg.norm(self.raw[-1, :3, 3] - self.raw[0, :3, 3])), 1),
                   quick=round(float((w > 90).mean()), 3), sure=round(sure, 2), jumps=[round(float(self.t[k] - self.t[0]), 1) for k in self.jumps()], gaps=gaps, missing=missing, sensor=self.gyro is not None, notes=[])
        say = out['notes'].append
        if out['apart'] > 1.5:
            say(f'It ends {out["apart"]:g} m from where it began. Drift shows best when a walk ends where it started')
        if out['quick'] > .08:
            say(f'The phone turned fast for {out["quick"]:.0%} of the time. Slow turns give sharper walls')
        if sure < .5:
            say(f'Only {sure:.0%} of the depth is sure. Dark, shiny or far surfaces do that. Come closer or bring light')
        if out['jumps']:
            say(f'The tracking jumped at {", ".join(f"{s:g} s" for s in out["jumps"])}. This will be repaired')
        if gaps or missing:
            say(f'{gaps} gaps in time and {missing} depth pictures missing')
        if not out['sensor']:
            say('No readings of the motion sensor, so jumps cannot be repaired as well')
        return out

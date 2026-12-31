"""Pictures of a scan, made to be read by an assistant or a person: plans from above, and every side of every room."""
import unicodedata

import numpy as np

from .recording import cv2
from .scan import scan_folder, side_of

DOT = 100  # Dots for a metre.
INK, PATH, LINE, SEEN, OPEN, HIDDEN, NOTHING, STEP = (40, 40, 40), (120, 170, 90), (0, 110, 235), (205, 214, 222), (110, 60, 20), (150, 150, 235), (240, 215, 170), (30, 140, 30)


def plain(text):
    """OpenCV writes the English alphabet only."""
    return unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode() or '?'


def write(im, text, at, size=.5, colour=INK, back=None, middle=False):
    text = plain(text)
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, size, 1)
    x, y = int(at[0] - w / 2 * middle), int(at[1] + h / 2 * middle)
    if back:
        cv2.rectangle(im, (x - 3, y - h - 3), (x + w + 3, y + 4), back, -1)
    cv2.putText(im, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, colour, 1, cv2.LINE_AA)


def plans(house, data, cloud, measured=None):
    """One picture from above for each level. Dark is wall height, light is lower, so furniture shows as light only."""
    out = []
    with np.load(scan_folder(house) / 'path.npz') as z:
        eyes = [z[f'T{i}'][:, :3, 3] for i in range(len(data['recordings']))]
    for n, v in enumerate(data['levels']):
        high = v['ceiling'] or v['floor'] + 2.4
        band = v['band'] or [v['floor'] + .55 * (high - v['floor']), high - .12]
        p = cloud.p[(cloud.p[:, 2] > v['floor'] + .12) & (cloud.p[:, 2] < high - .1) & (np.abs(cloud.n[:, 2]) < .35)]
        if not len(p):
            continue
        low, top = np.percentile(p[:, :2], .2, axis=0) - .6, np.percentile(p[:, :2], 99.8, axis=0) + .6
        w, h = (np.ceil((top - low) * DOT)).astype(int)
        at = lambda q: ((np.asarray(q, float)[..., 0] - low[0]) * DOT, (top[1] - np.asarray(q, float)[..., 1]) * DOT)
        im = np.full((h, w, 3), 255, np.uint8)
        x, y = at(p)
        for part, colour in (((p[:, 2] < band[0]), np.array([225, 200, 165.])), ((p[:, 2] >= band[0]) & (p[:, 2] <= band[1]), np.array([30, 30, 30.]))):
            d, _, _ = np.histogram2d(y[part], x[part], bins=(h, w), range=((0, h), (0, w)))
            strong = np.percentile(d[d > 0], 80) if (d > 0).any() else 1
            a = np.clip(d / strong, 0, 1)[..., None] * (d > 1)[..., None]
            im = (im * (1 - a) + colour * a).astype(np.uint8)
        for k in range(int(np.ceil(low[0] * 2)), int(top[0] * 2) + 1):
            g = int(at([k / 2, 0])[0])
            im[:, g:g + 1] = (im[:, g:g + 1] * .75 + np.array([60, 60, 230 if k % 2 == 0 else 60]) * .25 * (1 if k % 2 == 0 else .9)).astype(np.uint8)
            if k % 2 == 0:
                write(im, f'x {k // 2}', (g + 3, 14), .45, (60, 60, 200), (255, 255, 255))
        for k in range(int(np.ceil(low[1] * 2)), int(top[1] * 2) + 1):
            g = int(at([0, k / 2])[1])
            im[g:g + 1] = (im[g:g + 1] * .75 + np.array([60, 60, 230 if k % 2 == 0 else 60]) * .25 * (1 if k % 2 == 0 else .9)).astype(np.uint8)
            if k % 2 == 0:
                write(im, f'y {k // 2}', (3, g - 4), .45, (60, 60, 200), (255, 255, 255))
        for e in eyes:
            on = (e[:, 2] > v['floor'] + .6) & (e[:, 2] < v['floor'] + 2.2)
            for a, b in zip(np.flatnonzero(on)[:-1:3], np.flatnonzero(on)[3::3]):
                if b - a < 9:
                    cv2.line(im, tuple(int(q) for q in at(e[a])), tuple(int(q) for q in at(e[b])), PATH, 1, cv2.LINE_AA)
        for s in measured['stairs'] if measured else []:
            for f in s['flights'] if v['id'] in (s['from'], s['to']) else []:
                a, b = np.array(f['min'][:2]), np.array(f['max'][:2])
                axis, up = (0 if f['faces'] in ('west', 'east') else 1), f['faces'] in ('west', 'south')
                for k in range(f['steps']):
                    p, q = a.copy(), b.copy()
                    p[axis] = q[axis] = a[axis] + (b[axis] - a[axis]) * k / (f['steps'] - 1)
                    cv2.line(im, tuple(int(c) for c in at(p)), tuple(int(c) for c in at(q)), STEP, 2, cv2.LINE_AA)
                p, q = (a + b) / 2, (a + b) / 2
                p[axis], q[axis] = (a[axis], b[axis]) if up else (b[axis], a[axis])
                cv2.arrowedLine(im, tuple(int(c) for c in at(p)), tuple(int(c) for c in at(q)), STEP, 2, cv2.LINE_AA, tipLength=.12)
                write(im, f'{f["steps"]} up', at((a + b) / 2), .45, STEP, (255, 255, 255), True)
        rooms = next((m['rooms'] for m in measured['levels'] if m['id'] == v['id']), []) if measured else v['rooms']
        for r in rooms:
            c = r['corners']
            pts = [tuple(int(q) for q in at(q)) for q in c]
            for i in range(len(c)):
                a, u, long, o = side_of(c, i)
                how = r['sides'][i]['how'] if measured else 'given'
                cv2.line(im, pts[i], pts[(i + 1) % len(c)], LINE if how == 'measured' and not r['sides'][i]['doubt'] else (200, 60, 200), 2, cv2.LINE_AA)
                write(im, f'{i + 1}' + (f': {long:.2f}' if measured else ''), at(a + u * long / 2 - o * .16), .42, (0, 70, 180), (255, 255, 255), True)
            write(im, r['id'] + (f' {r["area"]:.1f} m2' if measured else ''), at(np.mean(c, 0)), .55, (0, 70, 180), (255, 255, 255), True)
        name = scan_folder(house) / f'{n + 1} {plain(v["id"])}{" measured" if measured else ""}.png'
        cv2.imwrite(str(name), im)
        out.append(name)
    return out


def _photo(look, folder, a, u, long, out, low, high, corners):
    """The kept picture that shows most of one side, the right way up."""
    best = None
    for m, r in enumerate(look.recs):
        T = look.T[m]
        for f in (folder / 'pictures' / r.name).glob('*.jpg'):
            i = int(f.stem) + int(look.late[m])
            if not 0 <= i < len(T):
                continue
            e, way = T[i, :3, 3], T[i, :3, :3]
            away = (a - e[:2]) @ out
            if not (.5 < away < 5 and way[:2, 2] @ out > .6 and low < e[2] < high + .3 and -.6 < (e[:2] - a) @ u < long + .6 and look.within(corners, e[None])[0]):
                continue
            spots = np.array([[*(a + u * long * s), z] for s in np.linspace(.05, .95, 7) for z in np.linspace(low + .2, high - .2, 5)])
            p = (spots - e) @ way
            fx, fy, x, y = r.lens_at(i, r.wide)
            with np.errstate(divide='ignore', invalid='ignore'):
                s, t = p[:, 0] / p[:, 2] * fx + x, p[:, 1] / p[:, 2] * fy + y
            seen = ((p[:, 2] > .2) & (s > 0) & (s < r.wide) & (t > 0) & (t < r.high)).mean() + .15 * way[:2, 2] @ out
            if best is None or seen > best[0]:
                best = seen, f, way
    if best is None:
        return None
    im, up = cv2.imread(str(best[1])), best[2].T @ [0, 0, 1.]
    turn = round(np.degrees(np.arctan2(up[0], -up[1])) / 90) % 4
    return np.rot90(im, turn) if turn else im


def sides(house, measured, grids, look):
    """For each room, its sides as seen from inside: where wall was seen, where one looks through, and a photo beside it."""
    out, folder = [], scan_folder(house)
    for v in measured['levels']:
        for r in v['rooms']:
            rows, low = [], v['floor'] - .12
            for i in range(len(r['corners'])):
                g = grids.get((r['id'], i + 1))
                if g is None:
                    continue
                a, u, long, o = side_of(r['corners'], i)
                total = np.maximum(g.sum(0), 1)
                im = np.full((*total.shape, 3), 255, np.uint8)
                some = g.sum(0) > 1
                mix = sum(q[..., None] * np.array(c, float) for q, c in zip(g, (SEEN, OPEN, HIDDEN, NOTHING))) / total[..., None]
                im[some] = mix[some]
                im = im[::-1]
                h, w = im.shape[:2]
                ccw = o @ [u[1], -u[0]] > 0
                # Seen from inside, a room whose corners go against the clock has its distances running from right to left.
                im = np.ascontiguousarray(im[:, ::-1] if ccw else im)
                at = lambda s: (w - (s + .15) * 100) if ccw else (s + .15) * 100
                for k in range(int(long * 2) + 1):
                    x = int(at(k / 2))
                    cv2.line(im, (x, 0), (x, h), (190, 190, 190), 1)
                    write(im, f'{k / 2:g}', (x + 2, h - 3), .38, (60, 60, 200))
                for k in range(0, int((h / 100 - .12) * 2) + 1):
                    y = int(h - (k / 2 + .12) * 100)
                    cv2.line(im, (0, y), (w, y), (190, 190, 190), 1)
                    write(im, f'{k / 2:g}', (2, y - 2), .38, (60, 60, 200))
                for e in r['openings']:
                    if e['side'] == i + 1:
                        x, y = sorted((int(at(e['from'])), int(at(e['to'])))), [int(h - (e[k] - low) * 100) for k in ('head', 'sill')]
                        cv2.rectangle(im, (x[0], y[0]), (x[1], y[1]), LINE, 2)
                        write(im, e['id'] or e['kind'], (x[0] + 4, y[0] + 14), .42, (0, 70, 180), (255, 255, 255))
                photo = _photo(look, folder, a, u, long, o, v['floor'], v['ceiling'] or v['floor'] + 2.4, r['corners'])
                strip = [im]
                if photo is not None:
                    strip.append(cv2.resize(photo, (max(1, round(photo.shape[1] * h / photo.shape[0])), h), interpolation=cv2.INTER_AREA))
                s = r['sides'][i]
                body = np.full((h + 24, sum(q.shape[1] for q in strip) + 12 * len(strip), 3), 255, np.uint8)
                x = 0
                for q in strip:
                    body[24:24 + h, x:x + q.shape[1]] = q
                    x += q.shape[1] + 12
                told = f'Side {i + 1}: {s["m"]:.2f} m, {s["how"]}' + (f' +-{s["sure"] * 100:.1f} cm' if 'sure' in s else '') + (f', only {s["cover"]:.0%} of it seen' if s.get('cover', 1) < .2 else '') + (f', more surfaces at {s["others"]}' if s.get('others') else '')
                write(body, told, (2, 16), .5)
                rows.append(body)
            if not rows:
                continue
            wide = max(q.shape[1] for q in rows)
            sheet = np.vstack([cv2.copyMakeBorder(q, 0, 14, 0, wide - q.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for q in rows])
            name = folder / f'room {plain(r["id"])}.png'
            cv2.imwrite(str(name), sheet)
            out.append(name)
    return out

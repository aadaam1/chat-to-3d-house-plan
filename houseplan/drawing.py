"""Plans, elevations and sections as SVG, drawn to scale from the simulated geometry.

Sizes on paper are millimetres. Sections show the layers of every wall, and so do plans at 1:75 or larger.
"""
import hashlib
import html
import math
import re

import numpy as np

from .fabric import construction
from .furniture import blocks, front, hinge, places, solid, spots, stairwell
from .house import inside
from .model import COLOURS, buildings, colour, finish, levels, make_up, name_point, roof_layers, shade, shapes, sun_table
from .scene import block, outside, prism, rotation
from .units import feet

INK, MID, LIGHT, LINE, PAPER, WHITE = '#203c37', '#46625a', '#9caea3', '#a2afa1', '#fcfbf6', '#fffef9'
RUST, OAK, EDGE, BLUE, MINT, MOSS, STONE, CREAM = '#a04426', '#e8ca9e', '#917758', '#286580', '#e5eee9', '#64815f', '#eee5d5', '#faf6eb'
WARM = '#e3cb8a'  # insulation where it is cut
FONT = "Arial,'Helvetica Neue',Helvetica,sans-serif"
# Surfaces drawn with lines: ground colour, line colour, width, opacity, and sets of lines as (angle, gap, start) in mm on paper.
# They are real lines. A browser turns an SVG pattern into a coarse picture when it prints.
MARKED = dict(
    soft=('#ecd9a0', '#b99a4b', .13, 1, [(-45, 1.1, 0)]),
    clay=('#b56641', '#dba283', .16, 1, [(-45, 1.1, 0)]),
    earth=(None, EDGE, .16, 1, [(-45, 3, .5), (-45, 3, 1.1)]),
    slabs=('#eee7da', '#d7ccbc', .13, 1, [(0, 7, 0), (90, 11, 0)]),
    plank=('#faf6eb', '#ece4d4', .13, 1, [(0, 2.6, 0)]),
    tiles=('#e5eee9', '#d6e2dc', .13, 1, [(0, 5, 0), (90, 5, 0)]),
    stone=('#eee5d5', '#e2d7c4', .13, 1, [(0, 6, 0), (90, 6, 0)]),
    boards=(None, '#7a5a33', .14, .28, [(90, 1.6, 0)]),
    seams=(None, '#ffffff', .2, .17, [(90, 4.5, 0)]))
EARTHY = {'rammed_earth', 'brick', 'hollow_brick', 'clay_block', 'adobe', 'cob', 'compressed_earth'}
SOFT_LAYERS = {'wood_fibre', 'cellulose', 'mineral_wool', 'framed_insulation', 'eps', 'xps', 'pir', 'phenolic', 'foam_glass', 'foam_glass_gravel', 'straw', 'hemp', 'hempcrete', 'sheep_wool', 'cork'}
NAMES = ['North', 'North-east', 'East', 'South-east', 'South', 'South-west', 'West', 'North-west']


def compass(house, way):
    """Name of the real direction of a vector in house axes."""
    x, y, _ = rotation(house.site['bearing']) @ np.array([*way[:2], 0.])
    return NAMES[round(math.degrees(math.atan2(x, y)) / 45) % 8]


def tags(house):
    """A number for every window and door, as W1 or D1, used alike on plans, elevations, the schedule and in the BIM file."""
    out, count = {}, dict(window=0, door=0)
    for o in sorted(house.openings, key=lambda o: (round(o.wall.base / 1.5), not o.exterior)):
        if o.kind in count and o.rooms:
            count[o.kind] += 1
            out[o.id] = f'{o.kind[0].upper()}{count[o.kind]}'
    return out


def hatch(ring, holes, kind):
    """Lines that mark a material or a surface, clipped to its outline, as an SVG path in mm on paper."""
    ring = np.asarray(ring, float)
    if kind == 'soft' and len(ring) == 4 and not holes:
        # Insulation runs to and fro between the two long sides of its layer.
        sides = np.linalg.norm(np.roll(ring, -1, 0) - ring, axis=1)
        a, b, c, d = ring if sides[0] + sides[2] >= sides[1] + sides[3] else np.roll(ring, -1, 0)
        long, thick = np.linalg.norm((a + d) - (b + c)) / 2, np.linalg.norm((a + b) - (c + d)) / 2
        if thick < .5:
            return ''
        n = max(2, round(long / min(max(thick * .55, .8), 2)))
        t = np.linspace(0, 1, n + 1)[:, None]
        path = np.where(np.arange(n + 1)[:, None] % 2, a + (b - a) * t, d + (c - d) * t)
        return 'M' + 'L'.join(f'{x:.2f} {y:.2f}' for x, y in path)
    # Everything else gets straight lines, clipped to its outline.
    rings = [ring, *(np.asarray(h, float) for h in holes)]
    p, q = np.vstack(rings), np.vstack([np.roll(r, -1, 0) for r in rings])
    out = []
    for turn, gap, start in MARKED[kind][4]:
        along = np.array([math.cos(math.radians(turn)), math.sin(math.radians(turn))])
        across = np.array([-along[1], along[0]])
        u, v, a, b = p @ across, q @ across, p @ along, q @ along
        for s in np.arange(math.ceil((u.min() - start) / gap), math.floor((u.max() - start) / gap) + 1) * gap + start:
            hit = (u > s) != (v > s)
            at = np.sort(a[hit] + (b[hit] - a[hit]) * (s - u[hit]) / (v[hit] - u[hit]))
            out += ['M{:.2f} {:.2f}L{:.2f} {:.2f}'.format(*(across * s + along * i), *(across * s + along * j)) for i, j in zip(at[::2], at[1::2]) if j - i > .05]
    return ''.join(out)


class Paper:
    """Collects SVG marks. Points are metres on the drawing, sizes and lines are millimetres."""

    us = False

    def __init__(self, low, high, scale):
        self.k, self.x, self.y = 1000 / scale, low[0], high[1]
        self.size = [(h - l) * self.k for l, h in zip(low, high)]
        self.out = []

    def at(self, p):
        return (p[0] - self.x) * self.k, (self.y - p[1]) * self.k

    def path(self, rings, close=True):
        return ''.join('M' + 'L'.join('{:.2f} {:.2f}'.format(*self.at(p)) for p in r) + ('Z' if close else '') for r in rings)

    def area(self, points, fill, stroke='none', width=.13, more='', holes=()):
        if fill in MARKED:
            ground, line, thin, fade, _ = MARKED[fill]
            if ground or stroke != 'none':
                self.area(points, ground or 'none', stroke, width, more, holes)
            lines = hatch([self.at(p) for p in points], [[self.at(p) for p in h] for h in holes], fill)
            if lines:
                faded = f' opacity="{fade}"' if fade < 1 else ''
                self.out.append(f'<path d="{lines}" fill="none" stroke="{line}" stroke-width="{thin}" stroke-linejoin="round"{faded}/>')
            return
        self.out.append(f'<path d="{self.path([points, *holes])}" fill="{fill}" fill-rule="evenodd" stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round" {more}/>')

    def line(self, a, b, stroke=INK, width=.13, dash=''):
        self.out.append(f'<path d="{self.path([[a, b]], False)}" fill="none" stroke="{stroke}" stroke-width="{width}"' + (f' stroke-dasharray="{dash}"' if dash else '') + '/>')

    def trace(self, points, stroke=INK, width=.13):
        self.out.append(f'<path d="{self.path([points], False)}" fill="none" stroke="{stroke}" stroke-width="{width}"/>')

    def text(self, p, words, size=2.9, colour=INK, weight=400, anchor='middle', dx=0, dy=0, turn=0, halo=True):
        x, y = self.at(p)
        x, y = x + dx, y + dy
        ring = f' stroke="{PAPER}" stroke-width="{size * .32:.2f}" stroke-linejoin="round" paint-order="stroke"' if halo else ''
        self.out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size:.2f}" fill="{colour}" font-weight="{weight}" text-anchor="{anchor}"{ring}'
                        + (f' transform="rotate({turn} {x:.2f} {y:.2f})"' if turn else '') + f'>{html.escape(str(words))}</text>')

    def tag(self, p, words, size=2, dx=0, dy=0):
        """A number in a small rounded frame."""
        x, y = self.at(p)
        wide = len(words) * size * .6 + 1.3
        self.out.append(f'<rect x="{x + dx - wide / 2:.2f}" y="{y + dy - size * .72:.2f}" width="{wide:.2f}" height="{size * 1.44:.2f}" rx="{size * .72:.2f}" fill="{WHITE}" stroke="{INK}" stroke-width=".16"/>')
        self.text(p, words, size, INK, 700, dx=dx, dy=dy + size * .36, halo=False)

    def shaded(self, face, holes, shapes, opacity=.2):
        """Shadows that fall on one face. They share one tone, however many things throw them."""
        ring, dark = self.path([face, *holes]), ''.join(f'<path d="{self.path([p, *own])}" fill-rule="evenodd"/>' for p, own in shapes)
        name = 'c' + hashlib.sha1((ring + dark).encode()).hexdigest()[:10]
        self.out.append(f'<clipPath id="{name}"><path d="{ring}" clip-rule="evenodd"/></clipPath><g clip-path="url(#{name})"><g fill="{INK}" opacity="{opacity}">{dark}</g></g>')

    def poche(self, pieces):
        """Cut material. Pieces are (order, points, fill). Joins between pieces of one fill do not show."""
        for _, points, fill in sorted(pieces, key=lambda p: p[0]):
            self.area(points, fill, fill if fill[0] == '#' else 'none', .05)

    def svg(self, title, more=''):
        w, h = self.size
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.2f} {h:.2f}" width="{w:.2f}mm" height="{h:.2f}mm" role="img" aria-label="{html.escape(title)}" '
                f'font-family="{html.escape(FONT)}" {more}>{"".join(self.out)}</svg>')


def solid_runs(w, z):
    """Stretches of a wall that are solid at a height."""
    out = []
    for q in w.solids:
        (a, l), (b, m), (_, n), (_, h) = q
        if min(l, m) < z < max(n, h):
            if out and abs(out[-1][1] - a) < 1e-6:
                out[-1][1] = b
            else:
                out.append([a, b])
    return out


def bends(house):
    """Slant of each wall end where two walls meet end to end: metres along the wall for each metre to its left."""
    out = {}
    for v in house.walls:
        for w in house.walls:
            if v is w:
                continue
            for end, p, d in ((0, v.a, -v.along), (1, v.b, v.along)):
                for q, e in ((w.a, -w.along), (w.b, w.along)):
                    turn = d[0] * e[1] - d[1] * e[0]
                    if np.linalg.norm(p - q) <= .02 and abs(turn) >= .05:
                        out[v.id, end] = math.tan(math.acos(np.clip(-d @ e, -1, 1)) / 2) * np.sign(turn)
    return out


def corners(house):
    """Where two walls of like thickness end on each other: the end of each wall on its centreline, and its slant there."""
    out, pairs = {}, []
    for i, v in enumerate(house.walls):
        for w in house.walls[:i]:
            turn = v.along[0] * w.along[1] - v.along[1] * w.along[0]
            if abs(turn) < .05 or min(v.thickness, w.thickness) < .7 * max(v.thickness, w.thickness) or min(max(q for _, q in v.profile), max(q for _, q in w.profile)) <= max(v.base, w.base):
                continue
            gap = w.a - v.a
            s, t = (gap[0] * w.along[1] - gap[1] * w.along[0]) / turn, (gap[0] * v.along[1] - gap[1] * v.along[0]) / turn
            near = (w.thickness + v.thickness) / 2 * .55 + .02
            ends = [min(((abs(at - q), k) for k, q in ((0, 0), (1, wall.length)))) for at, wall in ((s, v), (t, w))]
            if max(ends)[0] <= near:
                pairs.append((-(v.thickness + w.thickness), ends[0][0] + ends[1][0], i, v, w, s, t, ends[0][1], ends[1][1]))
    for _, _, _, v, w, s, t, m, n in sorted(pairs, key=lambda p: p[:3]):
        if (v.id, m) in out or (w.id, n) in out:
            continue
        # Into the corner along each wall. The left face of one carries on in the right face of the other.
        d, e = v.along * (1 if m else -1), w.along * (1 if n else -1)
        k = np.linalg.solve(np.array([d, -e]).T, np.array([e[1], -e[0]]) * w.thickness / 2 - np.array([-d[1], d[0]]) * v.thickness / 2)
        out[v.id, m], out[w.id, n] = (s, k[0] / (v.thickness / 2)), (t, -k[1] / (w.thickness / 2))
    return out


def filling(material):
    """How a material looks where it is cut."""
    return ('soft' if material in SOFT_LAYERS else 'clay' if material in EARTHY else '#cfa877' if material in ('wood', 'clt', 'osb', 'plywood', 'hardwood') else '#f4ead6' if material == 'rafters' else BLUE if material == 'glass' else '#cbbfa9' if material == 'paving'
            else '#e9e4d8' if material in ('plasterboard', 'gypsum_plaster', 'gypsum_fibre', 'clay_plaster', 'clay_board', 'lime_render', 'cement_render') else INK)


def cut_walls(house, z, layered=False):
    """Walls cut at a height, as (order, plan points, fill). Layered shows what each is made of, from the inside out."""
    out, mitre, met = [], bends(house), corners(house) if layered else {}
    for w in house.walls:
        if not w.base <= z < max(h for _, h in w.profile):
            continue
        layers, side = make_up(house, w)
        core = max(layers, key=lambda q: q[1])[0]
        clay = not side and core in EARTHY
        half = w.thickness / 2
        edges = np.cumsum([0, *(share * w.thickness for _, share in layers)]) - half
        for a, b in solid_runs(w, z):
            k, m = mitre.get((w.id, 0), 0) if a < 1e-6 else 0, mitre.get((w.id, 1), 0) if b > w.length - 1e-6 else 0
            if a < 1e-6 and (w.id, 0) in met:
                a, k = met[w.id, 0]
            if b > w.length - 1e-6 and (w.id, 1) in met:
                b, m = met[w.id, 1]
            out.append((1 if clay else 0, [w.point(a - k * half, 0, -half)[:2], w.point(b - m * half, 0, -half)[:2], w.point(b + m * half, 0, half)[:2], w.point(a + k * half, 0, half)[:2]],
                        'clay' if clay else INK))
            for (material, _), near, far in zip(layers, edges, edges[1:]) if layered and not clay else ():
                d, e = (near, far) if (side or 1) > 0 else (-far, -near)
                out.append((2, [w.point(a + k * d, 0, d)[:2], w.point(b + m * d, 0, d)[:2], w.point(b + m * e, 0, e)[:2], w.point(a + k * e, 0, e)[:2]], filling(material)))
    return out


def drawn_furniture(paper, house, b, plain=False):
    """The plan symbol for a piece of furniture. Its back is at the top before it is turned."""
    k = paper.k
    (x, y, _), (X, Y, _) = b['min'], b['max']
    way = front(house, b)
    w, d = ((Y - y), (X - x)) if way in ('east', 'west') else ((X - x), (Y - y))
    cx, cy = paper.at(((x + X) / 2, (y + Y) / 2))
    out = [f'<g transform="translate({cx:.2f} {cy:.2f}) rotate({dict(south=0, north=180, east=-90, west=90)[way]}) translate({-w * k / 2:.2f} {-d * k / 2:.2f})">']

    def r(u, v, wide, deep, fill=OAK, edge=EDGE, line=.24, soft=.03):
        if wide > 0 and deep > 0:
            out.append(f'<rect x="{u * k:.2f}" y="{v * k:.2f}" width="{wide * k:.2f}" height="{deep * k:.2f}" rx="{soft * k:.2f}" fill="{"#f1f1ec" if plain else fill}" stroke="{LINE if plain else edge}" stroke-width="{line}"/>')

    def c(u, v, size, fill='none', edge=MID, line=.22):
        out.append(f'<circle cx="{u * k:.2f}" cy="{v * k:.2f}" r="{size * k:.2f}" fill="{"none" if plain else fill}" stroke="{LINE if plain else edge}" stroke-width="{line}"/>')

    def l(u, v, p, q, edge=EDGE, line=.19):
        out.append(f'<path d="M{u * k:.2f} {v * k:.2f}L{p * k:.2f} {q * k:.2f}" stroke="{LINE if plain else edge}" stroke-width="{line}" fill="none"/>')

    def seat(u, v, up):
        r(u - .22, v - .22, .44, .44, '#f1dfbf', EDGE, .24, .095)
        l(u - .16, v + (-.15 if up else .15), u + .16, v + (-.15 if up else .15), EDGE, .35)

    def sink(u, v, wide=.54, deep=.4):
        r(u - wide / 2, v - deep / 2, wide, deep, WHITE, MID, .23, .055)
        r(u - wide / 2 + .06, v - deep / 2 + .07, wide - .12, deep - .13, MINT, MID, .19, .12)
        c(u, v - deep / 2 + .15, .026, MID)
    kind = b['kind']
    if kind == 'bed':
        n = 1 if w < 1.3 else 2
        r(0, 0, w, d, '#ebe5d6', EDGE, .24, .055)
        for i in range(n):
            r(w * i / n + .08, .08, w / n - .16, .42, WHITE, EDGE, .2, .08)
        r(0, .58, w, d - .58, '#cddbd1', MID, .22, .07)
        l(0, .75, w, .75, MID)
        r(0, d - .6, w, .42, '#dccd9f', MID, .18, .03)
    elif kind == 'bedside table':
        r(0, 0, w, d)
        c(w / 2, d / 2, min(w, d) * .3, '#fff3d2', EDGE)
    elif kind in ('sofa', 'armchair'):
        n = max(1, round((w - .3) / .75))
        r(0, 0, w, d, '#dccd9f', EDGE, .24, .09)
        for i in range(n):
            r(.13 + (w - .26) * i / n, .2, (w - .26) / n - .015, d - .27, '#f8f2e6', EDGE, .22, .07)
        for i in ((0, w - .42) if n > 1 else ()):
            r(.18 + i * .92, .27, .34, .2, '#cddbd1' if not i else '#c98a6b', EDGE, .18, .06)
    elif kind == 'rug':
        r(0, 0, w, d, '#efe4c8', '#dccd9f', .3, .03)
    elif kind == 'coffee table':
        r(0, 0, w, d, '#edd3a5', EDGE, .24, .04)
        r(w * .2, d * .28, w * .2, d * .44, '#bc714e', EDGE, .15, .01)
        c(w * .66 + .06, d * .38 + .06, .06, WHITE)
    elif kind == 'tv':
        r(0, 0, w, d)
        l(w * .5 - .62, .075, w * .5 + .62, .075, INK, .55)
    elif kind == 'lamp':
        c(w / 2, d / 2, w / 2, '#fff3d2', EDGE)
        c(w / 2, d / 2, .03, EDGE)
    elif kind == 'plant':
        for i in range(6):
            a = i * math.pi / 3
            c(w / 2 + math.cos(a) * w * .24, d / 2 + math.sin(a) * d * .24, min(w, d) * .25, '#a9c09b', MOSS, .16)
        c(w / 2, d / 2, min(w, d) * .2, '#8fae80', MOSS, .16)
    elif kind in ('bench', 'coats'):
        r(0, 0, w, d)
        if kind == 'coats':
            l(0, .05, w, .05, INK, .35)
            for i in range(max(2, round(w / .22))):
                l(w * (i + .5) / max(2, round(w / .22)), .05, w * (i + .5) / max(2, round(w / .22)), .2, MID, .3)
    elif kind == 'wall units':
        out.append(f'<rect width="{w * k:.2f}" height="{d * k:.2f}" fill="none" stroke="{LINE if plain else EDGE}" stroke-width=".22" stroke-dasharray="1 .7"/>')
    elif kind == 'round table':
        for a in range(4):
            seat(w / 2 + (w / 2 + .12) * (a - 1) * (a % 2 == 0), d / 2 + (d / 2 + .12) * (a - 2) * (a % 2), a == 1)
        c(w / 2, d / 2, min(w, d) / 2, OAK, EDGE, .24)
        c(w / 2, d / 2, .1, '#cddbd1', EDGE, .18)
    elif kind in ('table', 'island'):
        n = max(1, int(w / .65))
        if kind == 'table':
            for u, side in places(w, d):
                seat(u, -.14 if side < 0 else d + .14, side < 0)
        else:
            for i in range(n):
                c(w * (i + .5) / n, d + .12, .17, OAK, EDGE, .24)
        r(0, 0, w, d, '#f4dfbb' if kind == 'island' else OAK)
        if kind == 'table':
            for i in (.22, .5, .78):
                l(.05, d * i, w - .05, d * i, '#c79f6a')
    elif kind == 'desk':
        r(0, 0, w, d)
        r(w * .2, .09, w * .6, .06, INK, INK, .1, .01)
        r(w * .28, .28, w * .44, .16, WHITE, EDGE, .17, .03)
        seat(w / 2, d + .2, False)
    elif kind == 'kitchen':
        r(0, 0, w, d)
        if w > 1.5:
            tap, hob = spots(house, b)
            sink(tap, d * .48)
            r(hob - .29, .06, .58, d - .12, INK, INK, .2, .02)
            for i in (-.15, .15):
                for j in (.3, .68):
                    c(hob + i, d * j, .085, 'none', WHITE, .19)
            join = w * (.45 if tap < hob else .55)
            l(join, .08, join, d - .08)
    elif kind in ('cupboard', 'shelves'):
        r(0, 0, w, d)
        n = max(1, round(w / .55))
        if kind == 'cupboard':
            for i in range(1, n):
                l(w * i / n, 0, w * i / n, d)
        else:
            for i in range(int(w * .55 / .055)):
                r(.04 + i * .055, .02, .044, d - .05, (MOSS, EDGE, '#bc714e', '#f8f2e6')[i % 4], EDGE, .1, 0)
    elif kind == 'fridge':
        r(0, 0, w, d, '#cbcfc7', EDGE)
        l(w * .06, d - .04, w * .94, d - .04, MID, .3)
        # The door as it stands open, so that one sees where it is in the way.
        at, far = (0, w) if hinge(house, b) == 'left' else (w, 0)
        l(at, d, at, d + w, MID, .25)
        out.append(f'<path d="M{far * k:.2f} {d * k:.2f}A{w * k:.2f} {w * k:.2f} 0 0 {1 if far else 0} {at * k:.2f} {(d + w) * k:.2f}" stroke="{LINE if plain else MID}" stroke-width=".13" stroke-dasharray=".7 .6" fill="none"/>')
    elif kind == 'washer':
        r(0, 0, w, d, WHITE, MID)
        c(w / 2, d * .54, min(w, d) * .32, '#cfe0e2')
        c(w / 2, d * .54, min(w, d) * .2, 'none')
    elif kind == 'tank':
        c(w / 2, d / 2, min(w, d) / 2, WHITE)
    elif kind == 'bath':
        r(0, 0, w, d, WHITE, MID, .23, .055)
        r(.07, .07, w - .14, d - .14, MINT, MID, .19, .2)
        c(.24, d / 2, .035, MID)
    elif kind == 'shower':
        r(0, 0, w, d, WHITE, MID, .23, .02)
        l(0, 0, w, d, LIGHT)
        l(w, 0, 0, d, LIGHT)
        c(w / 2, d / 2, .04, WHITE)
    elif kind == 'toilet':
        r(0, .1, w, d - .1, WHITE, MID, .27, w * .46)
        r(-.03, 0, w + .06, .16, WHITE, MID, .24, .03)
        r(w * .2, .24, w * .6, d - .34, MINT, MID, .18, w * .3)
    elif kind == 'basin':
        r(0, 0, w, d)
        sink(w / 2, d * .52, min(.5, w - .1), min(.36, d - .08))
    elif kind == 'stairs':
        n = b['steps'] - 1 if b['steps'] else max(3, round((b['max'][2] - b['min'][2]) / .185))
        r(0, 0, w, d, WHITE, MID, .25, 0)
        for i in range(1, n):
            l(0, d * i / n, w, d * i / n, MID)
        l(w / 2, d - .1, w / 2, .15, RUST, .3)
        l(w / 2, .15, w / 2 - .12, .35, RUST, .3)
        l(w / 2, .15, w / 2 + .12, .35, RUST, .3)
    elif kind == 'stove':
        r(0, 0, w, d, INK, INK, .24, .04)
        r(.08, d - .06, w - .16, .05, RUST, RUST, .1, .01)
        c(w / 2, d / 2, .075, MID, WHITE, .2)
    out.append('</g>')
    paper.out.append(''.join(out))


def floor_fill(house, r):
    return dict(wood='plank', tiles='tiles', stone='stone')[finish(house, r)]


def door_marks(paper, house, o, z):
    w, (a, b) = o.wall, o.sides
    doors = [sum(r['id'] in q.rooms and q.kind == 'door' for q in house.openings) for r in house.rooms]
    if a >= 0 and b >= 0:
        side = 1 if doors[a] < doors[b] or doors[a] == doors[b] and house.rooms[a]['area'] >= house.rooms[b]['area'] else -1
    else:
        side = 1 if a >= 0 else -1
    face, width = side * w.thickness / 2, o.right - o.left
    leaves = [(o.left, 1, width)] if width < 1.4 else [(o.left, 1, width / 2), (o.right, -1, width / 2)]
    for hinge, way, size in leaves:
        arc = [w.point(hinge + way * size * math.cos(t), 0, face + side * size * math.sin(t))[:2] for t in np.linspace(0, math.pi / 2, 13)]
        paper.trace(arc, LIGHT, .22)
        paper.line(w.point(hinge, 0, face)[:2], arc[-1], MID, .5)


def chain(paper, marks, line, along, size=2.7):
    """A row of dimensions. marks run along one axis, line is the position on the other."""
    marks = sorted(marks)
    keep = [m for i, m in enumerate(marks) if not i or m - marks[i - 1] > .04]
    if len(keep) < 2:
        return

    def p(m):
        return (m, line) if along == 'x' else (line, m)
    paper.line(p(keep[0]), p(keep[-1]), MID, .18)
    tick = 1 / paper.k
    for m in keep:
        x, y = p(m)
        paper.line((x - tick, y - tick), (x + tick, y + tick), MID, .28)
    for i, (a, b) in enumerate(zip(keep, keep[1:])):
        words = feet(b - a) if paper.us else f'{b - a:.2f}'
        room = (b - a) * paper.k
        small = size if room > len(words) * size * .56 + .8 else 2.2
        if room < len(words) * small * .54:
            continue
        if along == 'x':
            paper.text(p((a + b) / 2), words, small, MID, dy=-1.1, halo=False)
        else:
            paper.text(p((a + b) / 2), words, small, MID, dx=-1.1, turn=-90, halo=False)


def dimensions(paper, house, z, low, high, first=5):
    """Openings and corners in a first row on each side, and the overall size in a second."""
    walls = [w for w in house.walls if w.base <= z < max(h for _, h in w.profile) and make_up(house, w)[1]]
    for along, axis, way, edge in (('x', 0, (0, -1), low[1]), ('x', 0, (0, 1), high[1]), ('y', 1, (-1, 0), low[0]), ('y', 1, (1, 0), high[0])):
        marks, ends = [], []
        for w in walls:
            half = w.left * w.thickness / 2
            for u in (0, w.length):
                ends += [float((w.a + w.along * u + s * half)[axis]) for s in (1, -1)]
            if np.dot(w.left * make_up(house, w)[1], way) < .9:
                continue
            marks += [float((w.a + w.along * u)[axis]) for u in (0, w.length)]
            for o in w.openings:
                if min(q[1] for q in o.outline) < z + .7 and max(q[1] for q in o.outline) > z:
                    marks += [float((w.a + w.along * u)[axis]) for u in (o.left, o.right)]
        if not ends:
            continue
        sign = 1 if way[1 - axis] > 0 else -1
        rows = [marks + [min(ends), max(ends)], [min(ends), max(ends)]]
        if len({round(m, 2) for m in rows[0]}) <= 2:
            rows = rows[1:]
        for i, row in enumerate(rows):
            # Below and to the right the numbers sit on the side of the house, so they need more room there.
            near = first + (3 if first > 5 and (way[0] > 0 or way[1] < 0) else 0)
            chain(paper, row, edge + sign * (near + 6 * i) / paper.k, along)


def spread(house, z=None):
    """Plan limits of the walls, and of any paving close to them."""
    walls = [w for w in house.walls if z is None or w.base <= z < max(h for _, h in w.profile)] or house.walls
    p = np.vstack([w.point(u, 0, d)[:2] for w in walls for u in (0, w.length) for d in (-w.thickness / 2, w.thickness / 2)])
    return p.min(0), p.max(0)


def curve(paper, points):
    """A way as a smooth path."""
    from .walk import smooth
    p = smooth(points, 14)
    p = np.vstack([p[:-1:3], p[-1:]])
    xy = [paper.at(q) for q in p]
    if len(xy) < 3:
        return 'M' + 'L'.join(f'{x:.2f} {y:.2f}' for x, y in xy)
    out = f'M{xy[0][0]:.2f} {xy[0][1]:.2f}'
    for (a, b), (c, d) in zip(xy[1:-1], xy[2:]):
        out += f'Q{a:.2f} {b:.2f} {(a + c) / 2:.2f} {(b + d) / 2:.2f}'
    return out + f'L{xy[-1][0]:.2f} {xy[-1][1]:.2f}'


def walked(paper, house, found, level):
    """The ways through a storey, the everyday trips, and a mark with the width where a way gets narrow."""
    paper.out.append('<g class="ways">')
    ways = [curve(paper, w['points']) for w in found['ways'] if w['level'] == level and len(w['points']) > 2]
    band = .62 * paper.k
    if ways:
        paper.out.append(f'<g fill="none" stroke-linecap="round" stroke-linejoin="round"><g opacity=".26"><path d="{"".join(ways)}" stroke="{MOSS}" stroke-width="{band:.2f}"/></g>'
                         f'<path d="{"".join(ways)}" stroke="{MOSS}" stroke-width=".6"/></g>')
    for t in found['trips']:
        if t['level'] == level and t['kind'] == 'night' and len(t['points']) > 2:
            paper.out.append(f'<path d="{curve(paper, t["points"])}" fill="none" stroke="{BLUE}" stroke-width=".5" stroke-dasharray="1.5 1.1" stroke-linecap="round"/>')
    entry = found['entrance']
    if entry is not None and not level:
        w, side = entry.wall, -1 if entry.sides[0] >= 0 else 1
        tip, tail = (np.array(w.point((entry.left + entry.right) / 2, 0, side * (w.thickness / 2 + d))[:2]) for d in (.08, .85))
        (x, y), (u, v) = paper.at(tip), paper.at(tail)
        n = np.array([u - x, v - y]) / math.hypot(u - x, v - y)
        a, b = np.array([x, y]) + n * 3 + np.array([-n[1], n[0]]) * 1.5, np.array([x, y]) + n * 3 - np.array([-n[1], n[0]]) * 1.5
        paper.out.append(f'<path d="M{u:.2f} {v:.2f}L{x + n[0] * 2:.2f} {y + n[1] * 2:.2f}" stroke="{MOSS}" stroke-width="1"/><path d="M{x:.2f} {y:.2f}L{a[0]:.2f} {a[1]:.2f}L{b[0]:.2f} {b[1]:.2f}Z" fill="{MOSS}"/>')
    for p in found['pinches']:
        if p['level'] != level:
            continue
        (x, y), (u, v) = (paper.at(q) for q in p['ends'])
        n = np.array([-(v - y), u - x]) / max(1e-6, math.hypot(u - x, v - y)) * 1.1
        paper.out.append(f'<path d="M{x:.2f} {y:.2f}L{u:.2f} {v:.2f}M{x - n[0]:.2f} {y - n[1]:.2f}L{x + n[0]:.2f} {y + n[1]:.2f}M{u - n[0]:.2f} {v - n[1]:.2f}L{u + n[0]:.2f} {v + n[1]:.2f}" stroke="{RUST}" stroke-width=".55" fill="none"/>')
        paper.text(np.mean(p['ends'], 0), f'{p["width"]:.2f}', 2.5, RUST, 700, dy=-1.4)
    paper.out.append('</g>')


def numbered(paper, house, z, names):
    """Tags beside the windows and doors of a plan, outside the house where there is an outside."""
    for w in house.walls:
        if w.base > z or max(h for _, h in w.profile) <= z:
            continue
        for o in w.openings:
            if o.id not in names or min(q[1] for q in o.outline) > z + 1.6:
                continue
            side = (-1 if o.sides[0] >= 0 else 1) if o.exterior else -1
            if o.kind == 'door' and not o.exterior:
                from .rooms import door_side
                side = -door_side(house, o)
            # Clear of the wall by its own half width, which counts for more on upright walls.
            away = 1.9 + 1.5 * abs(w.left[0])
            paper.tag(w.point((o.left + o.right) / 2, 0, side * (w.thickness / 2 + away / paper.k))[:2], names[o.id])


def cut_marks(paper, lines, low, high):
    """Where the sections are cut and which way they look."""
    for name, c in zip('ABCDEFGH', lines):
        axis = 'xy'.index(c['across'])
        for end, sign in ((low, -1), (high, 1)):
            p = np.zeros(2)
            p[axis], p[1 - axis] = c['at'], end[1 - axis]
            out, look = np.zeros(2), np.zeros(2)
            out[1 - axis], look[axis] = sign / paper.k, c['look'] / paper.k
            paper.line(p + out * .4, p + out * 5.4, INK, .6)
            tip = p + out * 3.8
            paper.area([tip - out * 1.6, tip + out * 1.6, tip + look * 2.2], INK)
            paper.text(tip + look * 4, name, 3.2, INK, 700, dy=1.15)


def clear_size(house, r):
    """Width by depth between the walls of a plain rectangular room."""
    p = np.array(r['outline'], float)
    w, d = np.ptp(p, 0)
    if len(p) != 4 or abs(w * d - r['area']) > .01:
        return ''
    return f'{feet(w)} × {feet(d)}' if house.us else f'{w:.2f} × {d:.2f}'


def plan(house, level=0, scale=100, dims=True, reach=None, hours=None, live=False, ways=None, names=None, lines=()):
    """One storey from above. Light points can be shaded by share of hours at goal, or rooms by hours too warm.

    names numbers the windows and doors, and lines marks where sections are cut.
    """
    floor, members = levels(house)[level]
    z = floor + 1.2
    low, high = spread(house, z)
    paving = [s for s in house.surfaces if not s['roof'] and abs(s['normal'][2]) > .9 and floor - 1 < s['points'][:, 2].mean() < floor + .5]
    for s in paving:
        low, high = np.minimum(low, s['points'][:, :2].min(0)), np.maximum(high, s['points'][:, :2].max(0))
    for s in house.surfaces:
        # Leave the eaves inside the dimension lines.
        if s['roof'] and s['points'][:, 2].max() > z and (dims or ways and not live):
            low, high = np.minimum(low, s['points'][:, :2].min(0)), np.maximum(high, s['points'][:, :2].max(0))
    k = 1000 / scale
    edge = ((17 if lines else 16) if dims else 6) / k
    paper = Paper(low - edge - np.array([0, 8 / k if dims else 0]), high + edge, scale)
    paper.us = house.us
    shown = reach is None and hours is None
    for s in paving:
        paper.area(s['points'][:, :2], 'slabs', LINE, .25)
    for t in house.trees if shown and not level else ():
        if (np.array(t['centre'][:2]) > low - edge).all() and (np.array(t['centre'][:2]) < high + edge).all():
            crown(paper, t['centre'][:2], t['radius'], '#dfe7d3', '#b9c8a9')
    for i in members:
        r = house.rooms[i]
        paper.area(r['outline'], mix('#c2410c', min(1, (hours[i] / 500) ** .5), PAPER) if hours is not None else floor_fill(house, r) if shown else PAPER)
    for n in house.neighbours if not level else ():
        if (np.max(n['outline'], 0) > low).all() and (np.min(n['outline'], 0) < high).all():
            paper.area(n['outline'], '#e6e8e1', LINE, .24)
    well = stairwell(house, floor)
    for b in sorted(house.boxes, key=lambda b: (b['kind'] != 'rug', b['max'][2])):
        (x, y, z0), (X, Y, _) = b['min'], b['max']
        if z0 >= z or z0 < floor - 1 and not any(b is q for q in well) or X < low[0] or x > high[0] or Y < low[1] or y > high[1]:
            continue
        if b['kind']:
            drawn_furniture(paper, house, b, not shown)
        elif max(X - x, Y - y) < .6 and house.room_at((x + X) / 2, (y + Y) / 2, floor + .5) < 0:
            # A post or pier outdoors.
            paper.area([(x, y), (X, y), (X, Y), (x, Y)], STONE, MID, .8)
        else:
            paper.area([(x, y), (X, y), (X, Y), (x, Y)], OAK if shown and b['material'] == 'wood' else '#eceeea', EDGE if shown and b['material'] == 'wood' else LINE, .24)
    if reach is not None:
        names = {house.rooms[i]['id'] for i in members}
        for (name, x, y, sz), share in zip(house.sensors, reach):
            if name in names or floor <= sz < z + .3:
                cx, cy = paper.at((x, y))
                paper.out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{.11 * k:.2f}" fill="{mix("#e0a93a", share, "#35475a")}"/>')
    if ways:
        walked(paper, house, ways, level)
    layered = scale <= 75 and shown
    cut = cut_walls(house, z, layered)
    if layered:
        # Heavy edges first, then the layers inside them. Thin walls stop at the face of thick ones.
        wide = lambda c: min(np.linalg.norm(np.subtract(c[1][0], c[1][3])), np.linalg.norm(np.subtract(c[1][0], c[1][1])))
        solid, i = [], 0
        while i < len(cut):
            j = i + 1
            while j < len(cut) and cut[j][0] == 2:
                j += 1
            solid.append(cut[i:j])
            i = j
        thin = [g for g in solid if wide(g[0]) < .18]
        for group in (thin, [g for g in solid if g not in thin]):
            for g in group:
                paper.area(g[0][1], INK, INK, .6)
            for g in group:
                for _, points, fill in g[1:]:
                    paper.area(points, fill, INK, .1)
    else:
        paper.poche([c for c in cut if c[2] == INK])
    for order, points, fill in cut:
        if order == 1:
            paper.area(points, fill, RUST, .26)
    for w in house.walls:
        if w.base > z or max(h for _, h in w.profile) <= z:
            continue
        half = w.thickness / 2
        for o in w.openings:
            bottom, top = min(q[1] for q in o.outline), max(q[1] for q in o.outline)
            box = [w.point(u, 0, d)[:2] for u, d in ((o.left, -half), (o.right, -half), (o.right, half), (o.left, half))]
            if top <= z:
                continue
            if bottom >= z + .7:
                # High above the cut, so only its outline shows.
                paper.area(box, 'none', LIGHT, .25, 'stroke-dasharray="1.2 .9"')
                continue
            paper.area(box, PAPER, PAPER, .1)
            if o.kind == 'window':
                near = min(half * .32, .07)
                for d in (-near, near):
                    paper.line(w.point(o.left, 0, d)[:2], w.point(o.right, 0, d)[:2], BLUE, .36)
                for u in [o.left + .02, *((a + b) / 2 for a, b in o.bars), o.right - .02]:
                    paper.line(w.point(u, 0, -near * 1.5)[:2], w.point(u, 0, near * 1.5)[:2], BLUE, .42)
            elif o.kind == 'door':
                door_marks(paper, house, o, z)
            else:
                for d in (-half, half):
                    paper.line(w.point(o.left, 0, d)[:2], w.point(o.right, 0, d)[:2], LIGHT, .2, '1 .8')
    if shown:
        for s in house.surfaces:
            if s['roof'] and s['points'][:, 2].max() > z:
                paper.area(s['points'][:, :2], 'none', MID, .2, 'stroke-dasharray="2 1.25"')
        for t in house.tubes:
            if inside(np.vstack([(low[0], low[1]), (high[0], low[1]), high, (low[0], high[1])]), *t['centre'][:2]):
                cx, cy = paper.at(t['centre'][:2])
                paper.out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{t["diameter"] / 2 * k:.2f}" fill="#fcf2c2" stroke="{RUST}" stroke-width=".3"/>')
    key = labels(paper, house, members, {i: f'{house.rooms[i]["area"]:.1f} m²' if hours is None else f'{hours[i]:,.0f} h' for i in members}, z, {i: clear_size(house, house.rooms[i]) for i in members} if dims and shown and not live else {}, [w['points'] for w in ways['ways'] + ways['trips'] if w['level'] == level] if ways and not live else ())
    if key:
        words = '   '.join(f'{n}  {name}' for n, name in key)
        paper.text((low[0] + ((5 * k + 10) / k if dims else 0), low[1] - edge - (6 if dims else -1.5) / k), words, 2.7, INK, anchor='start')
    if names:
        numbered(paper, house, z, names)
    if dims:
        dimensions(paper, house, z, low, high, 6.6 if lines else 5)
        cut_marks(paper, lines, low, high)
    north(paper, house, (high[0] + edge - 5 / k, high[1] + edge - 11 / k))
    if dims:
        bar(paper, (low[0], low[1] - edge - 6 / k))
    if live:
        paper.out.append(hits(paper, house, members, z))
    return paper.svg(f'Plan of {house.name}', f'data-k="{paper.k}" data-x="{paper.x}" data-y="{paper.y}"' if live else '')


def wrapped(words):
    """A name on one line, and broken in two where that makes it narrower."""
    parts = words.split(' ')
    ways = [[words]]
    if len(parts) > 1:
        ways.append(min(([' '.join(parts[:i]), ' '.join(parts[i:])] for i in range(1, len(parts))), key=lambda w: max(map(len, w))))
    return ways


def labels(paper, house, members, second, z, third={}, ways=()):
    """Room names at one steady size, clear of each other and of furniture where there is space.

    A room too small for its name gets a number. Returns those as (number, name).
    """
    k, placed, key = paper.k, [], []
    things = [(*b['min'][:2], *b['max'][:2]) for b in house.boxes if b['kind'] != 'rug' and b['min'][2] < z and b['max'][2] > z - 1.3]
    for o in house.openings:
        if o.kind == 'door' and min(q[1] for q in o.outline) < z:
            p = np.array([o.wall.point(u, 0, d)[:2] for u in (o.left, o.right) for d in (-.8, .8)])
            things.append((*p.min(0), *p.max(0)))
    # Names keep off the ways people walk, too.
    things += [(*(q - .22), *(q + .22)) for way in ways for q in np.asarray(way, float)[::4]]
    things = np.array(things or [(1e6, 1e6, 1e6, 1e6)], float)
    for i in sorted(members, key=lambda i: house.rooms[i]['area']):
        r = house.rooms[i]
        p = np.array(r['outline'], float)
        x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a, b, 40)[1:-1] for a, b in zip(p.min(0), p.max(0)))))
        best = None
        for size in (3.1, 2.7, 2.4):
            for lines in wrapped(r['id']):
                for more in (2, 1, 0) if third.get(i) else (1, 0):
                    wide = max(max(len(n) * .56 for n in lines) * size, len(second[i]) * .5 * size * .88 if more else 0, len(third[i]) * .5 * size * .8 if more > 1 else 0) / k / 2
                    tall = (len(lines) + .95 * more) * size * 1.12 / k / 2
                    fits = np.all([inside(p, x + a * (wide + 1 / k), y + b * tall) for a in (-1, 0, 1) for b in (-1, 1)], 0)
                    for a, b, c, d in placed:
                        fits &= (x + wide < a) | (x - wide > c) | (y + tall < b) | (y - tall > d)
                    if not fits.any():
                        continue
                    u, v = x[fits], y[fits]
                    over = np.clip(np.minimum(u[:, None] + wide, things[:, 2]) - np.maximum(u[:, None] - wide, things[:, 0]), 0, None) * np.clip(np.minimum(v[:, None] + tall, things[:, 3]) - np.maximum(v[:, None] - tall, things[:, 1]), 0, None)
                    cost = np.minimum(1, over.sum(1) / (4 * wide * tall)) + .03 * np.hypot(u - p[:, 0].mean(), v - p[:, 1].mean())
                    j = int(cost.argmin())
                    worth = cost[j] + (3.1 - size) * .35 + .06 * (len(lines) - 1) + (0 if more else .3) + (.1 if more == 1 and third.get(i) else 0)
                    if best is None or worth < best[0] - 1e-9:
                        best = (worth, u[j], v[j], wide, tall, size, lines, more)
        if best is None:
            q = name_point(house, r)
            key.append((len(key) + 1, r['id']))
            cx, cy = paper.at(q)
            paper.out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="2.1" fill="{WHITE}" stroke="{INK}" stroke-width=".25"/>')
            paper.text(q, str(len(key)), 2.7, INK, 700, dy=.95, halo=False)
            placed.append((q[0] - 2.2 / k, q[1] - 2.2 / k, q[0] + 2.2 / k, q[1] + 2.2 / k))
            continue
        _, u, v, wide, tall, size, lines, more = best
        placed.append((u - wide, v - tall, u + wide, v + tall))
        for n, line in enumerate(lines):
            paper.text((u, v + tall), line, size, INK, 700, dy=size * (.85 + 1.12 * n))
        if more:
            paper.text((u, v + tall), second[i], size * .88, INK, 400, dy=size * (.85 + 1.12 * len(lines)))
        if more > 1:
            paper.text((u, v + tall), third[i], size * .8, MID, 400, dy=size * (.8 + 1.12 * (len(lines) + .95)))
    return key


def shadow_light(house, half=30):
    """The way sunlight falls at three in the afternoon on 21 March, or None when the sun is too low."""
    sun = np.array(sun_table(house)[2][half], float)
    return -sun if sun[2] > .12 else None


def site_plan(house, scale=200, outline=None, sun=True, close=False):
    """Everything on the plot from above: roofs, trees, paving, boundary, distances and where the sun rises and sets."""
    pts = [w.point(u, 0)[:2] for w in house.walls for u in (0, w.length)] + [q[:2] for s in house.surfaces for q in s['points']]
    pts += [np.array(t['centre'][:2]) + d for t in house.trees for d in (-t['radius'], t['radius'])]
    if close:
        pts = [w.point(u, 0)[:2] for w in house.walls for u in (0, w.length)]
    elif outline is not None:
        pts += [np.array(q, float) for q in outline]
    pts = np.array(pts, float)
    low, high, k = pts.min(0), pts.max(0), 1000 / scale
    if house.neighbours and not close:
        # Room for what stands next door, but not for a tower far away.
        near = np.vstack([n['outline'] for n in house.neighbours])
        low, high = np.minimum(low, np.maximum(near.min(0), low - 9)), np.maximum(high, np.minimum(near.max(0), high + 9))
    # Space around the house for the sun's directions.
    walls = np.array([w.point(u, 0)[:2] for i in buildings(house)[0] for w in house.walls if house.rooms[i]['id'] and any(i in pair for pair in w.faces) for u in (0, w.length)] or [low, high], float)
    middle, reach = (walls.min(0) + walls.max(0)) / 2, float(np.linalg.norm(np.ptp(walls, 0))) / 2 + 9 / k
    if sun:
        low, high = np.minimum(low, middle - reach), np.maximum(high, middle + reach)
    # Side margins hold the words at sunrise and sunset.
    low, high = low - np.array([24, 12]) / k, high + np.array([24, 12]) / k
    if close:
        high = high + [0, 2]
    paper = Paper(low - np.array([0, 9 / k]), high, scale)
    paper.us = house.us
    if outline is not None:
        paper.area(outline, '#f1f3e6')
    for s in house.surfaces:
        if not s['roof'] and abs(s['normal'][2]) > .9 and s['points'][:, 2].mean() < 1:
            paper.area(s['points'][:, :2], 'slabs', LINE, .25)
    for t in house.trees:
        crown(paper, t['centre'][:2], t['radius'], '#dfe7d3', '#b9c8a9')
    light = shadow_light(house)
    things = outdoors(house, scenery(house)) + [['neighbour', n['id'], '', np.array(q, float), []] for n in house.neighbours for _, q in outside(n)]
    if light is not None:
        things = Throwers(things)
        floor = ['ground', '', '', np.array([(*low, 0), (high[0], low[1], 0), (*high, 0), (low[0], high[1], 0)]) + [0, 0, house.site['ground_level']], []]
        dark = [(q[:, :2], [h[:, :2] for h in own]) for q, own in thrown(things, floor, light)]
        for t in house.trees:
            # A crown throws an oval. Its trunk is left out.
            turn = np.linspace(0, 2 * math.pi, 25)[:-1]
            way = light[:2] / max(1e-9, np.linalg.norm(light[:2]))
            long = t['radius'] / math.sin(math.atan2(-light[2], np.linalg.norm(light[:2])))
            middle_at = np.array(t['centre'][:2]) + light[:2] / -light[2] * (t['centre'][2] - house.site['ground_level'])
            dark.append((np.array([middle_at + way * long * math.cos(a) + np.array([-way[1], way[0]]) * t['radius'] * math.sin(a) for a in turn]), []))
        paper.shaded(floor[3][:, :2], [], dark, .13)
    for month, tint in ((5, '#c98a1b'), (11, BLUE)):
        up = [v for v in sun_table(house)[month] if v[2] > 0]
        if not sun or not 0 < len(up) < 48:
            continue
        a, b = (math.atan2(v[1], v[0]) for v in (up[0], up[-1]))
        noon = max(up, key=lambda v: v[2])
        turn = (b - a) % (2 * math.pi)
        if abs(((a + turn / 2 - math.atan2(noon[1], noon[0]) + math.pi) % (2 * math.pi)) - math.pi) > math.pi / 2:
            turn -= 2 * math.pi
        r = reach * (1 if month == 5 else .93)
        arc = [middle + r * np.array([math.cos(t), math.sin(t)]) for t in np.linspace(a, a + turn, 60)]
        paper.out.append(f'<path d="{paper.path([arc], False)}" fill="none" stroke="{tint}" stroke-width=".55"/>')
        for t, words in ((a, 'sunrise'), (a + turn, 'sunset')):
            d = np.array([math.cos(t), math.sin(t)])
            paper.line(middle + d * r * .96, middle + d * r * 1.04, tint, .8)
            paper.text(middle + d * (r * 1.04 + 1.2 / k), f'{"June" if month == 5 else "December"} {words}', 2.6, MID, anchor='start' if d[0] > .2 else 'end' if d[0] < -.2 else 'middle', dy=.9 - 1.6 * d[1])
    for n in house.neighbours:
        roof = [q for part, q in outside(n) if part == 'roof']
        paper.area(n['outline'], '#dcdfd6', LINE, .3)
        if len(roof) > 1:
            ridge = [q for q in roof[1] if q[2] > n['base'] + n['height'] - .01]
            paper.line(ridge[0][:2], ridge[1][:2], LINE, .3)
        p = np.array(n['outline'])
        if (p.max(0) > low).all() and (p.min(0) < high).all():
            at = np.clip((p.min(0) + p.max(0)) / 2, low + 9 / k, high - 9 / k)
            if inside(p, *at):
                paper.text(at, n['id'], 2.7, INK, dy=-1.4)
                paper.text(at, feet(n['height']) if paper.us else f'{n["height"]:.1f} m', 2.5, MID, dy=2.4)
    roofs = [s for s in house.surfaces if s['roof']]
    top = colour(house, 'roof')
    for s in sorted(roofs, key=lambda s: s['points'][:, 2].mean()):
        n = s['normal'] if s['normal'][2] > 0 else -np.array(s['normal'])
        paper.area(s['points'][:, :2], shade(top, 1.12 + .55 * float(n[:2] @ [-.5, .8])), PAPER, .3)
        lifted = np.array(s['points'], float) + [0, 0, sum(d for _, d in roof_layers(house, s)) / n[2] + .02]
        dark = [(q[:, :2], [h[:, :2] for h in own]) for q, own in thrown(things, ['roof', '', '', lifted, []], light)] if light is not None else ()
        if dark:
            paper.shaded(s['points'][:, :2], [], dark, .3)
    for w in house.walls:
        if not roofs or w.base < 1:
            half = w.thickness / 2
            paper.area([w.point(u, 0, d)[:2] for u, d in ((0, -half), (w.length, -half), (w.length, half), (0, half))], 'none', PAPER if roofs else INK, .12, 'stroke-dasharray=".8 .8"')
    groups = buildings(house)
    limits = []
    for own in groups if sun or outline is None else ():
        p = np.vstack([house.rooms[i]['outline'] for i in own])
        limits.append((p.min(0), p.max(0)))
        names = [house.name] if own is groups[0] else [' and '.join([house.rooms[i]['id'] for i in own][:2])]
        # On the largest roof face over this building, clear of the ridge.
        own_roofs = [s for s in roofs if inside(np.array([limits[-1][0], (limits[-1][1][0], limits[-1][0][1]), limits[-1][1], (limits[-1][0][0], limits[-1][1][1])]), *s['points'][:, :2].mean(0)[:, None]).all()]
        spot = max(own_roofs, key=lambda s: np.prod(np.ptp(s['points'][:, :2], 0)))['points'][:, :2] if own_roofs else p
        for n, line in enumerate(names):
            paper.text((spot.min(0) + spot.max(0)) / 2, line, 3.1, WHITE if roofs else INK, 700, dy=3.7 * (n - (len(names) - 1) / 2) + 1, halo=False)
    if outline is not None:
        ring = np.array(outline, float)
        paper.out.append(f'<path d="{paper.path([ring])}" fill="none" stroke="{RUST}" stroke-width=".6" stroke-dasharray="5 1.4 1 1.4"/>')
        outer = [np.array(w.point(u, 0, s * w.thickness / 2)[:2]) for w in house.walls if any(min(p) < 0 for p in w.faces) for u in np.linspace(0, w.length, max(2, int(w.length / .5))) for s in (1, -1)]
        sides = {}
        for a, b in zip(ring, np.roll(ring, -1, 0)):
            d = (b - a) / max(1e-9, np.linalg.norm(b - a))
            best = min(((float(np.linalg.norm(p - q)), p, q) for p in outer for q in [a + d * np.clip((p - a) @ d, 0, np.linalg.norm(b - a))]), key=lambda v: v[0])
            # Corners a few degrees apart belong to one side of the plot.
            way = round(math.atan2(d[1], d[0]) / (math.pi / 4)) % 8
            if way not in sides or best[0] < sides[way][0]:
                sides[way] = best
        for best in sides.values():
            if sun and best[0] * k > 7 and all(low[i] - 5 / k < best[2][i] < high[i] for i in (0, 1)):
                paper.line(best[1], best[2], RUST, .25)
                paper.text((best[1] + best[2]) / 2, feet(best[0]) if paper.us else f'{best[0]:.1f} m', 2.7, RUST, 700, dy=-.8)
    north(paper, house, (high[0] - 6 / k, high[1] - 11 / k))
    bar(paper, (low[0] + 4 / k, low[1] - 5 / k), 10)
    return paper.svg(f'Site of {house.name}')


def hits(paper, house, members, z):
    """Clear shapes over a plan that tell the editor what is under the pointer."""
    out = ['<g fill="transparent" stroke="none">']

    def add(kind, name, points):
        out.append(f'<path class="hit" data-{kind}="{html.escape(name, True)}" d="{paper.path([points])}"/>')
    for i in members:
        add('room', house.rooms[i]['id'], house.rooms[i]['outline'])
    for b in house.boxes:
        (x, y, z0), (X, Y, _) = b['min'], b['max']
        if z0 < z:
            add('box', b['id'], [(x, y), (X, y), (X, Y), (x, Y)])
    for w in house.walls:
        if w.base <= z < max(h for _, h in w.profile):
            half = max(w.thickness / 2, .1)
            add('wall', w.id, [w.point(u, 0, d)[:2] for u, d in ((0, -half), (w.length, -half), (w.length, half), (0, half))])
    for w in house.walls:
        if w.base <= z < max(h for _, h in w.profile):
            half = max(w.thickness / 2, .12)
            for o in w.openings:
                add('opening', o.id, [w.point(u, 0, d)[:2] for u, d in ((o.left, -half), (o.right, -half), (o.right, half), (o.left, half))])
    return ''.join(out) + '</g>'


def mix(a, share, b='#ffffff'):
    """share of colour a over colour b."""
    p, q = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return '#' + ''.join(f'{round(x * share + y * (1 - share)):02x}' for x, y in zip(p, q))


def north(paper, house, p):
    x, y = paper.at(p)
    paper.out.append(f'<g transform="translate({x:.2f} {y:.2f}) rotate({-house.site["bearing"]:.0f})"><path d="M0-4.9 2.4 4.4 0 2-2.4 4.4Z" fill="{INK}"/><path d="M0-4.9 2.4 4.4 0 2Z" fill="{MOSS}"/>'
                     f'<text y="-6" font-size="3.2" font-weight="700" text-anchor="middle" fill="{INK}">N</text></g>')


def bar(paper, p, metres=5):
    x, y = paper.at(p)
    if paper.us:
        step = 5 * .3048 * paper.k
        paper.out.append(f'<g transform="translate({x:.2f} {y:.2f})">' + ''.join(f'<rect x="{i * step:.2f}" y="-1.1" width="{step:.2f}" height="1.1" fill="{INK if i % 2 == 0 else WHITE}" stroke="{INK}" stroke-width=".12"/>' for i in range(4))
                         + f'<text y="-2.4" font-size="2.6" fill="{INK}">0</text><text x="{4 * step:.2f}" y="-2.4" font-size="2.6" text-anchor="end" fill="{INK}">20′</text></g>')
        return
    out = [f'<g transform="translate({x:.2f} {y:.2f})">']
    for i in range(metres):
        out.append(f'<rect x="{i * paper.k:.2f}" y="-1.1" width="{paper.k:.2f}" height="1.1" fill="{INK if i % 2 == 0 else WHITE}" stroke="{INK}" stroke-width=".12"/>')
    out.append(f'<text y="-2.4" font-size="2.6" fill="{INK}">0</text><text x="{metres * paper.k:.2f}" y="-2.4" font-size="2.6" text-anchor="end" fill="{INK}">{metres} m</text></g>')
    paper.out.append(''.join(out))


def crown(paper, p, radius, fill, edge, more=''):
    """A tree as a soft, lobed outline."""
    cx, cy = paper.at(p)
    r, n = radius * paper.k, max(9, int(radius * 6))
    a = np.linspace(0, 2 * math.pi, n + 1)
    q = [(cx + r * .9 * math.cos(t), cy + r * .9 * math.sin(t)) for t in a]
    d = f'M{q[0][0]:.2f} {q[0][1]:.2f}' + ''.join(f'A{r * 3.2 / n:.2f} {r * 3.2 / n:.2f} 0 0 1 {x:.2f} {y:.2f}' for x, y in q[1:]) + 'Z'
    paper.out.append(f'<path d="{d}" fill="{fill}" stroke="{edge}" stroke-width=".2" {more}/>')


# Looking at the house from the side

def clip(points, axis, at, keep):
    """The part of a flat polygon on one side of an upright plane."""
    p, out = [np.asarray(q, float) for q in points], []
    for a, b in zip(p, p[1:] + p[:1]):
        s, t = keep * (a[axis] - at), keep * (b[axis] - at)
        if s >= 0:
            out.append(a)
        if (s > 0) != (t > 0) and s != t and not (s == 0 or t == 0):
            out.append(a + (b - a) * s / (s - t))
    return out


def scenery(house):
    """Faces for a side view as (kind, owner, colour, points, holes). Each side of a wall is one face with holes, so no joins show."""
    out = []
    ground = house.site['ground_level']
    done = set()
    for s in shapes(house):
        if s.kind in ('base', 'neighbour'):
            continue
        out.append([s.kind, s.owner, s.colour, np.asarray(s.points, float), []])
    keep = []
    walls = {w.id: w for w in house.walls}
    for f in out:
        # Drop the pieces of a wall's two sides. They come back whole below.
        w = walls.get(f[1]) if f[0] == 'wall' else None
        if w is not None:
            across = (f[3][:, :2] - w.a) @ w.left
            if np.ptp(across) < 1e-6 and abs(abs(across[0]) - w.thickness / 2) < 1e-6:
                done.add((w.id, float(np.sign(across[0])), f[2]))
                continue
            f[1] = ''
        keep.append(f)
    for name, side, c in sorted(done):
        w = walls[name]
        base = ground - .02 if ground <= w.base <= ground + .5 else w.base
        rim = [(0, base), (w.length, base), *reversed(w.profile)]
        keep.append(['wall', name, c, np.array([w.point(u, z, side * w.thickness / 2) for u, z in rim]),
                     [np.array([w.point(u, z, side * w.thickness / 2) for u, z in o.outline]) for o in w.openings]])
    return keep


def ahead_of(points, value):
    """The part of an outline where a value given at each corner is above zero."""
    out = []
    for a, b, s, t in zip(points, np.roll(points, -1, 0), value, np.roll(value, -1)):
        if s > 0:
            out.append(a)
        if (s > 0) != (t > 0):
            out.append(a + (b - a) * s / (s - t))
    return np.array(out)


def outdoors(house, items):
    """The faces that matter for shadows outside: all but the furniture in the rooms."""
    within = {b['id'] for b in house.boxes if any(inside(r['outline'], *(np.add(b['min'][:2], b['max'][:2]) / 2)) for r in house.rooms)}
    return [i for i in items if i[0] not in ('trim', 'glow', 'tube') and not (i[0] == 'box' and i[1] in within)]


class Throwers:
    """Faces that can throw a shadow, with their corners in one table so that most can be ruled out at once."""

    def __init__(self, items):
        self.items = [i for i in items if i[0] != 'glass']
        self.corners = np.vstack([i[3] for i in self.items]) if self.items else np.zeros((0, 3))
        self.starts = np.cumsum([0, *(len(i[3]) for i in self.items)])[:-1]


def thrown(throwers, face, light):
    """Shadows of other faces on the plane of one face, in space, as (outline, holes)."""
    p = face[3]
    normal = np.cross(p, np.roll(p, -1, 0)).sum(0)
    normal /= np.linalg.norm(normal)
    fall, level = float(light @ normal), float(p[0] @ normal)
    if abs(fall) < 1e-6 or not throwers.items:
        return []
    axis = int(np.argmax(np.abs(normal)))
    keep = [i for i in range(3) if i != axis]
    low, high = p.min(0)[keep], p.max(0)[keep]
    ahead = (level - throwers.corners @ normal) / fall
    landed = (throwers.corners + light * ahead[:, None])[:, keep]
    first, last = np.minimum.reduceat(ahead, throwers.starts), np.maximum.reduceat(ahead, throwers.starts)
    beside = (np.maximum.reduceat(landed, throwers.starts) < low).any(1) | (np.minimum.reduceat(landed, throwers.starts) > high).any(1)
    out = []
    # A face that reaches behind the plane is cut first, so its corners say nothing yet.
    for i in np.flatnonzero((last >= .004) & (~beside | (first < .004))):
        other = throwers.items[i]
        if other is face:
            continue
        rings = []
        for q in (other[3], *other[4]):
            away = (level - q @ normal) / fall
            if away.max() < .004:
                break
            q = ahead_of(q, away - .004) if away.min() < .004 else q
            if len(q) < 3:
                continue
            q = q + light * ((level - q @ normal) / fall)[:, None]
            if not rings and ((q.max(0)[keep] < low).any() or (q.min(0)[keep] > high).any()):
                break
            rings.append(q)
        if rings and np.linalg.norm(np.cross(rings[0], np.roll(rings[0], -1, 0)).sum(0)) > 1e-4:
            out.append((rings[0], rings[1:]))
    return out


def side_view(paper, items, forward, step=.05, light=None, throwers=None):
    """Draw faces from back to front as seen along a level direction, leaving out what is hidden. A light throws true shadows."""
    f = np.array([*forward, 0.])
    right = np.array([forward[1], -forward[0], 0.])
    seen, cells = [], []
    flat, solid = [], []
    for item in items:
        kind, owner, c, p, holes = item
        normal = np.cross(p, np.roll(p, -1, 0)).sum(0)
        size = np.linalg.norm(normal)
        if size < 1e-9 or abs(normal @ f) / size < .02:
            continue
        solid.append(item)
        flat.append((kind, owner, c, np.c_[p @ right, p[:, 2]], [np.c_[h @ right, h[:, 2]] for h in holes], normal / size, float(p[0] @ normal / size)))
    if not flat:
        return
    low = np.min([q[3].min(0) for q in flat], 0)
    span = np.max([q[3].max(0) for q in flat], 0) - low
    wide = int(span[0] / step) + 2
    for i, (kind, _, _, p, holes, n, c) in enumerate(flat):
        a, b = np.floor((p.min(0) - low) / step).astype(int), np.ceil((p.max(0) - low) / step).astype(int) + 1
        gx, gz = np.meshgrid(np.arange(a[0], b[0]), np.arange(a[1], b[1]))
        x, z = low[0] + (gx + .5) * step, low[1] + (gz + .5) * step
        hit = inside(p, x, z)
        for h in holes:
            hit &= ~inside(h, x, z)
        x, z = x[hit], z[hit]
        depth = (c - n[2] * z - (n @ right) * x) / (n @ f)
        # On a tie the whole side of a wall wins over the odd end of another.
        cells.append(np.c_[gz[hit] * wide + gx[hit], depth - (.004 if holes or len(p) > 4 else 0) - (.002 if kind in ('glass', 'frame', 'door') else 0), np.full(hit.sum(), i)])
    cells = np.vstack(cells)
    cells = cells[np.lexsort((cells[:, 1], cells[:, 0]))]
    first = np.r_[True, cells[1:, 0] != cells[:-1, 0]]
    visible, count = np.unique(cells[first, 2].astype(int), return_counts=True)
    visible = {int(v) for v, n in zip(visible, count) if n > 1 or flat[v][0] == 'frame'} | {i for i, q in enumerate(flat) if q[0] == 'frame'}
    cells = cells[np.isin(cells[:, 2], list(visible))]
    same = cells[1:, 0] == cells[:-1, 0]
    # Each pair says that one face lies directly behind another somewhere.
    pairs = {(int(b), int(a)) for a, b in np.unique(np.c_[cells[:-1, 2][same], cells[1:, 2][same]], axis=0) if a != b}
    far = {i: float(np.median(cells[cells[:, 2] == i, 1])) if (cells[:, 2] == i).any() else np.inf for i in visible}
    after, waiting = {}, {i: 0 for i in visible}
    for back, front in pairs:
        if (front, back) in pairs and far[front] > far[back]:
            continue
        after.setdefault(back, []).append(front)
        waiting[front] += 1
    left, order = set(visible), []
    while left:
        ready = [i for i in left if waiting[i] <= 0] or [max(left, key=lambda i: far[i])]
        i = max(ready, key=lambda i: far[i])
        left.remove(i)
        order.append(i)
        for j in after.get(i, []):
            waiting[j] -= 1
    for i in order:
        kind, owner, c, p, holes, n, _ = flat[i]
        # A little light from above and from the left gives slopes and side faces their own tone.
        tone = .93 + .07 * abs(n @ f) + (.05 * n[2] if kind == 'roof' else 0)
        edge, width = dict(frame=(EDGE, .12), glass=(BLUE, .3), box=(EDGE, .16), roof=(INK, .25), door=(EDGE, .25)).get(kind, (EDGE, .18))
        paper.area(p, shade(c, tone), edge, width, holes=holes)
        if kind == 'wall' and c == COLOURS['wood'] and len(p) > 3:
            paper.area(p, 'boards', holes=holes)
        if kind == 'roof' and c == COLOURS['roof'] and abs(n[2]) > .1:
            paper.area(p, 'seams')
        if kind == 'glass' and np.ptp(p[:, 0]) > .5:
            x, y = p[:, 0].min() + np.ptp(p[:, 0]) * .3, p[:, 1].min() + np.ptp(p[:, 1]) * .45
            size = min(.35, np.ptp(p[:, 1]) * .25)
            for d in (0, .13):
                paper.line((x + d, y), (x + d + size, y + size), WHITE, .35)
        if light is not None and kind in ('wall', 'glass', 'door', 'frame') and abs(n @ f) > .3:
            toward = n if n @ f < 0 else -n
            if light @ toward > -.02:
                paper.area(p, INK, holes=holes, more='fill-opacity=".2"')
            else:
                dark = [(q @ np.c_[right, [0, 0, 1]], [h @ np.c_[right, [0, 0, 1]] for h in own]) for q, own in thrown(throwers, solid[i], light)]
                if dark:
                    paper.shaded(p, holes, dark)


def heights(paper, house, x, levels_, ground):
    """Level marks beside a side view, spread so that none overlap."""
    last = -np.inf
    for z in sorted({round(v, 2) for v in levels_}):
        y = max(z, last + 3.7 / paper.k)
        last = y
        paper.line((x, z), (x + 3 / paper.k, z), MID, .18)
        paper.line((x + 3 / paper.k, z), (x + 5 / paper.k, y), MID, .18)
        paper.text((x + 5.6 / paper.k, y), (('+' if z > 0 else '') + feet(z) if house.us else f'{z:+.2f}') if abs(z) > .004 else '±0', 2.5, MID, anchor='start', dy=.85, halo=False)


def roof_top(house):
    return max([z for w in house.walls for _, z in w.profile] + [float(s['points'][:, 2].max() + sum(d for _, d in roof_layers(house, s))) for s in house.surfaces if s['roof']])


def frame_side(house, forward, scale):
    right = np.array([forward[1], -forward[0]])
    pts = [np.array(w.point(u, 0, d)[:2]) @ right for w in house.walls for u in (0, w.length) for d in (-w.thickness / 2, w.thickness / 2)]
    pts += [q @ right for s in house.surfaces for q in s['points'][:, :2]]
    ground, k = house.site['ground_level'], 1000 / scale
    low, high = min(pts), max(pts)
    return low, high, ground, Paper((low - 6 / k, ground - 8 / k), (high + 17 / k, roof_top(house) + 6 / k), scale)


def earth(paper, low, high, ground, cut=False):
    k = paper.k
    paper.area([(low - 8 / k, ground), (high + 20 / k, ground), (high + 20 / k, ground - 8 / k), (low - 8 / k, ground - 8 / k)], PAPER)
    if cut:
        paper.area([(low - 5 / k, ground), (high + 1 / k, ground), (high + 1 / k, ground - 4 / k), (low - 5 / k, ground - 4 / k)], 'earth')
    paper.line((low - 5 / k, ground), (high + 1 / k, ground), INK if cut else EDGE, .7)


def person(paper, x, z, tall=1.7, tint=MID):
    """Someone standing there, for size."""
    side = [(.0, .0), (.055, .0), (.06, .06), (.1, .47), (.115, .5), (.105, .62), (.125, .8), (.095, .845), (.035, .865)]
    body = [(x + a * tall * .9, z + b * tall) for a, b in side] + [(x - a * tall * .8, z + b * tall) for a, b in side[::-1]]
    paper.area(body, tint, more='fill-opacity=".8"')
    cx, cy = paper.at((x + .01, z + tall * .935))
    paper.out.append(f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{.047 * tall * paper.k:.2f}" ry="{.063 * tall * paper.k:.2f}" fill="{tint}" fill-opacity=".8"/>')


def pitches(paper, house, right):
    """The slope of each roof seen from its end, written above it."""
    done = set()
    for s in house.surfaces:
        n = np.array(s['normal']) * (1 if s['normal'][2] > 0 else -1)
        run = float(n[:2] @ right)
        # Only slopes that rise or fall across the drawing can be read from it.
        if not s['roof'] or n[2] < .1 or np.linalg.norm(n[:2]) < .015 or abs(run) < .95 * np.linalg.norm(n[:2]):
            continue
        slope = math.degrees(math.atan2(np.linalg.norm(n[:2]), n[2]))
        x, z = s['points'][:, :2] @ right, s['points'][:, 2] + sum(d for _, d in roof_layers(house, s))
        a, b = np.array([x.min(), z[x.argmin()]]), np.array([x.max(), z[x.argmax()]])
        key = round(slope), round(float(a[0] + b[0])), round(float(a[1] + b[1]))
        if key in done or np.linalg.norm(b - a) * paper.k < 18:
            continue
        done.add(key)
        up = b - a if b[1] > a[1] else a - b
        paper.text((a + b) / 2, f'{slope:.0f}°' if slope >= 9.5 or abs(slope - round(slope)) < .05 else f'{slope:.1f}°', 2.6, MID, dy=-1.6, turn=-math.degrees(math.atan2(*(b - a)[::-1])))


def trees(paper, house, forward):
    right = np.array([forward[1], -forward[0]])
    limits = sorted((np.array(w.point(u, 0)[:2]) @ right) for w in house.walls for u in (0, w.length))
    for t in house.trees:
        x, z, r = float(np.array(t['centre'][:2]) @ right), t['centre'][2], t['radius']
        if limits[0] - 2 < x < limits[-1] + 2:
            paper.line((x, z), (x, house.site['ground_level']), '#e3ddcf', 1.2)
            crown(paper, (x, z), r, '#f0f3e8', '#dde5d0')


def elevations(house):
    """The four sides as (name, viewing direction). Names follow the real compass."""
    ways = [(0, 1), (-1, 0), (0, -1), (1, 0)]
    return [(compass(house, (-x, -y)), (x, y)) for x, y in ways]


def elevation(house, forward, scale=100, names=None):
    """One side of the house. Shadows follow the drawing convention: light over the left shoulder, 45° across and 45° down."""
    low, high, ground, paper = frame_side(house, forward, scale)
    trees(paper, house, forward)
    f = np.array([*forward, 0.])
    right = np.array([forward[1], -forward[0], 0.])
    items = scenery(house)
    side_view(paper, items, forward, light=f + right - [0, 0, 1], throwers=Throwers(outdoors(house, items)))
    earth(paper, low, high, ground)
    limits = [np.array(w.point(u, 0)[:2]) @ right[:2] for w in house.walls for u in (0, w.length)]
    # Beside the house, or in front of its left end when there is no space.
    spot = min(limits) - .8
    person(paper, spot if (spot - low) * paper.k > -2 else low + .1, ground)
    pitches(paper, house, right[:2])
    for w in house.walls if names else ():
        side = make_up(house, w)[1]
        for o in w.openings:
            if side and o.id in names and side * float(w.left @ np.array(forward)) < -.3:
                q = np.array(o.outline)
                u = (o.left + o.right) / 2
                x = float(np.array(w.point(u, 0, side * w.thickness / 2)[:2]) @ right[:2])
                paper.tag((x, q[:, 1].min()), names[o.id], dy=2.4 if q[:, 1].min() > ground + .5 else -2.2)
    tops = [z for w in house.walls if make_up(house, w)[1] for _, z in w.profile]
    heights(paper, house, high + 1 / paper.k, [ground, 0, min(tops), roof_top(house)], ground)
    return paper.svg(f'{compass(house, [-forward[0], -forward[1]])} elevation of {house.name}')


def cuts(house):
    """Where to cut: lines from the house file, or one each way through the largest room."""
    if house.sections:
        return [dict(c) for c in house.sections]
    r = max(house.rooms, key=lambda r: r['area'])
    out = []
    for axis in (0, 1):
        # Through the widest window of the room when there is one, since that says most about the light.
        own = [o for o in house.windows if r['id'] in o.rooms and abs(o.wall.along[axis]) > .9]
        p = np.array(r['outline'])
        at = float(np.mean([p[:, axis].min(), p[:, axis].max()]))
        if own:
            o = max(own, key=lambda o: o.area)
            at = o.wall.point(sum(o.panes[len(o.panes) // 2]) / 2, 0)[axis]
        out.append(dict(across='xy'[axis], at=round(clear_of_walls(house, axis, float(at), p[:, axis].min(), p[:, axis].max()), 2), look=1))
    return out


def clear_of_walls(house, axis, at, low, high):
    """The nearest place where the cut does not run along inside a wall, on any storey."""
    bands = [(float(w.a[axis]) - w.thickness / 2 - .1, float(w.a[axis]) + w.thickness / 2 + .1) for w in house.walls if abs(w.along[axis]) < .1]
    spots = [at] + [at + s * d for d in np.arange(.1, 3, .1) for s in (1, -1)]
    return float(next((v for v in spots if low + .2 < v < high - .2 and not any(a < v < b for a, b in bands)), at))


def slice_solid(loops, axis, at):
    """Cross-section of a convex solid given by its faces."""
    points = []
    for loop in loops:
        p = [np.asarray(q, float) for q in loop]
        for a, b in zip(p, p[1:] + p[:1]):
            s, t = a[axis] - at, b[axis] - at
            if (s > 0) != (t > 0):
                points.append(a + (b - a) * s / (s - t))
    if len(points) < 3:
        return None
    q = np.unique(np.round(points, 5), axis=0)[:, [1 - axis, 2]]
    q = q[np.argsort(np.arctan2(*(q - q.mean(0)).T[::-1]))]
    return q if len(q) > 2 else None


def crossings(outline, axis, at):
    """Stretches of a plan outline crossed by a cut line."""
    hit = []
    p = np.asarray(outline, float)
    for a, b in zip(p, np.roll(p, -1, 0)):
        s, t = a[axis] - at, b[axis] - at
        if (s > 0) != (t > 0):
            hit.append(float((a + (b - a) * s / (s - t))[1 - axis]))
    hit.sort()
    return list(zip(hit[::2], hit[1::2]))


def section(house, cut, scale=100):
    axis, at, look = 'xy'.index(cut['across']), cut['at'] + 1.3e-4, cut['look']
    forward = (look, 0) if axis == 0 else (0, look)
    low, high, ground, paper = frame_side(house, forward, scale)
    flip = -look if axis == 0 else look
    beyond = []
    for kind, owner, c, p, holes in scenery(house):
        q = clip(p, axis, at, look)
        if len(q) > 2:
            beyond.append([kind, owner, c, np.array(q), [np.array(h) for h in (clip(h, axis, at, look) for h in holes) if len(h) > 2]])
    trees(paper, house, forward)
    side_view(paper, beyond, forward)
    # Fade what lies beyond, so that the cut stands out.
    x0, x1 = paper.x, paper.x + paper.size[0] / paper.k
    paper.area([(x0, ground - 1), (x1, ground - 1), (x1, paper.y), (x0, paper.y)], PAPER, more='fill-opacity=".25"')
    earth(paper, low, high, ground, True)
    pieces = []

    def add(order, points, material, exact=None):
        if points is not None:
            fill = exact or filling(material)
            pieces.append((order, [(flip * x, z) for x, z in points], fill))
    for r in house.rooms:
        made = construction(house, r['floor_construction'] or ('floor' if r['floor'] <= ground + .6 else 'inner floor'), 'floor')['layers']
        for a, b in crossings(r['outline'], axis, at):
            z = r['floor']
            whole = [(a, b)]
            for q in stairwell(house, z, .1):
                if q['min'][axis] < at < q['max'][axis]:
                    whole = [(s, e) for p, o in whole for s, e in ((p, min(o, q['min'][1 - axis])), (max(p, q['max'][1 - axis]), o)) if e - s > .01]
            for m, d, *_ in made or [('wood', .2)]:
                for s, e in whole:
                    add(0, [(s, z), (e, z), (e, z - d), (s, z - d)], m)
                z -= d
            if not r['open_to_roof']:
                top, layers = r['floor'] + r['height'], construction(house, r['roof_construction'] or 'roof', 'roof')['layers'] or [('wood', .2)]
                s = np.linspace(a, b, max(3, int((b - a) / .02)))
                line = (np.full(len(s), at), s) if axis == 0 else (s, np.full(len(s), at))
                if (house.room_at(*line, top + .5) >= 0).mean() > .5:
                    continue
                under, start = house.roof_height(*line, r['floor']), np.full(len(s), top)
                for m, d, *_ in layers:
                    end = np.minimum(start + d, np.maximum(start, under))
                    if (end - start).max() > .002:
                        add(1, [*zip(s, start), *zip(s[::-1], end[::-1])], m)
                    start = end
    for s in house.surfaces:
        for a, b in crossings(s['points'][:, :2], axis, at):
            n, p = s['normal'], s['points'][0]

            def height(v):
                x, y = (at, v) if axis == 0 else (v, at)
                return p[2] - ((x - p[0]) * n[0] + (y - p[1]) * n[1]) / n[2]
            if abs(n[2]) < .05:
                continue
            # A terrace lies on the ground, so it is drawn down to it.
            down = float(s['points'][:, 2].min()) - ground
            layers = roof_layers(house, s) if s['roof'] else [(s['material'], -down if 0 < down < .35 else -.06)]
            lift, total = 0, sum(d for _, d in layers)
            for m, d in layers:
                add(2, [(a, height(a) + lift), (b, height(b) + lift), (b, height(b) + lift + d), (a, height(a) + lift + d)], m)
                lift += d
            if s['roof'] and len(layers) > 2:
                # Above flat ceilings and overhangs the same roof is only rafters.
                v = np.linspace(a, b, max(2, int((b - a) / .05)) + 1)
                mid = (v[1:] + v[:-1]) / 2
                line = (np.full(len(mid), at), mid) if axis == 0 else (mid, np.full(len(mid), at))
                own = house.room_at(*line, height(mid) - .1)
                bare = np.array([i < 0 or not house.rooms[i]['open_to_roof'] for i in own])
                # Walls under the roof belong with the room beside them.
                for i in np.flatnonzero(bare):
                    near = [j for j in range(max(0, i - 11), min(len(bare), i + 12)) if not own[j] < 0 and house.rooms[own[j]]['open_to_roof']]
                    if near and house.room_at(*(np.array([q[i]]) for q in line), .5)[0] < 0:
                        bare[i] = False
                i = 0
                while i < len(bare):
                    j = i
                    while j < len(bare) and bare[j]:
                        j += 1
                    if j > i:
                        p0, p1, top = v[i], v[j], total - layers[-1][1]
                        add(2.5, [(p0, height(p0)), (p1, height(p1)), (p1, height(p1) + top), (p0, height(p0) + top)], 'rafters')
                    i = j + 1
    for w in house.walls:
        layers, side = make_up(house, w)
        t = w.thickness
        edges = np.cumsum([0, *(share * t for _, share in layers)])
        for (m, _), near, far in zip(layers, edges, edges[1:]):
            d = sorted((near - t / 2, far - t / 2)) if (side or 1) > 0 else sorted((t / 2 - near, t / 2 - far))
            for q in w.solids:
                add(3, slice_solid([p for _, p in prism(w, q, *d)], axis, at), m)
        for o in w.openings:
            if o.kind == 'window':
                depth = min(t, o.frame_depth) / 2
                for i in range(len(o.outline)):
                    j = (i + 1) % len(o.outline)
                    if o.frame:
                        add(4, slice_solid([p for _, p in prism(w, [o.outline[i], o.outline[j], o.inner[j], o.inner[i]], -depth, depth)], axis, at), o.material, EDGE)
                add(5, slice_solid([p for _, p in prism(w, o.inner, -.012, .012)], axis, at), 'glass')
            elif o.kind == 'door':
                add(4, slice_solid([p for _, p in prism(w, o.outline, -.025, .025)], axis, at), o.material, EDGE)
    for b in house.boxes:
        for l, h, c, form in blocks(house, b):
            if l[axis] < at < h[axis]:
                add(-1, slice_solid(solid(l, h, form), axis, at), b['material'], c or OAK)
    paper.poche(pieces)
    # A fine line between layers, and the pitch of the roof.
    for order, points, _ in pieces:
        if order in (0, 1, 2, 3):
            paper.area(points, 'none', INK, .1)
    right = np.array([forward[1], -forward[0]], float)
    pitches(paper, house, right)
    marks = [ground, 0, roof_top(house)]
    for r in house.rooms:
        for a, b in crossings(r['outline'], axis, at):
            if b - a < 1:
                continue
            v = np.linspace(a + .05, b - .05, 30)
            tall = house.roof_height(*((np.full(30, at), v) if axis == 0 else (v, np.full(30, at))), r['floor']) if r['open_to_roof'] else np.full(30, r['floor'] + r['height'])
            if r['height'] and r['floor'] < 1.5:
                marks.append(r['floor'] + r['height'])
            if tall.min() - r['floor'] > 1.6:
                high_as = f'{tall.min() - r["floor"]:.2f} m high' if np.ptp(tall) < .05 else f'{tall.min() - r["floor"]:.2f} to {tall.max() - r["floor"]:.2f} m high'
                room = (b - a) * paper.k * .92
                fit = [(size, lines) for size in (3.1, 2.7, 2.4) for lines in wrapped(r['id']) if max(map(len, lines)) * size * .56 < room]
                if fit:
                    size, lines = fit[0]
                    # Under the ceiling, clear of what stands in the room.
                    under = float(np.interp((a + b) / 2, v, tall)) - min(.35, np.ptp(tall) / 6)
                    spot = (flip * (a + b) / 2, under - size * (1.12 * len(lines) + 1) / paper.k)
                    for n, line in enumerate(lines):
                        paper.text(spot, line, size, INK, 700, dy=size * 1.12 * (n + 1 - len(lines)))
                    if len(high_as) * size * .44 < room:
                        paper.text(spot, high_as, size * .88, INK, dy=size * 1.12)
    heights(paper, house, high + 1 / paper.k, marks, ground)
    return paper.svg(f'Section through {house.name}')

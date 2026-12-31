"""Furniture as a few simple solids. The 3D view, sections and plans draw the same pieces, and light studies use the outer box."""
import math

import numpy as np

CLOTH, LINEN, WHITE, STEEL, DARK, OAK, SAGE = '#b9cdc1', '#efe7d8', '#f8f6ef', '#b4bdba', '#2c3a37', '#d9b27c', '#d3c08a'
CREAM, WARM, LEAF, CLAY, BRASS, WATER = '#e9dfca', '#ffe3ad', '#6f8f63', '#b0694a', '#b59256', '#cfe0e2'


# Each kind takes width, depth and height, with the back at depth 0, and gives solids as
# (left, back, bottom, right, front, top, colour) with an optional shape: soft, round, ball or glow.
def legs(w, d, h, colour=OAK, size=.045, edge=.04):
    return [(x, y, 0, x + size, y + size, h, colour) for x in (edge, w - edge - size) for y in (edge, d - edge - size)]


def chair(x, y, turn=1):
    """A chair at (x, y). Its back is away from the table when turn is 1."""
    s, back = .21, (y + .17, y + .21) if turn > 0 else (y - .21, y - .17)
    return [(x - s, y - s, .43, x + s, y + s, .475, CREAM, 'soft'), (x - s, back[0], .62, x + s, back[1], .82, OAK, 'soft'),
            *((a, b, 0, a + .032, b + .032, .82 if (b > y) == (turn > 0) else .43, OAK) for a in (x - s, x + s - .032) for b in (y - s, y + s - .032))]


def stool(x, y):
    return [(x - .17, y - .17, .62, x + .17, y + .17, .665, OAK, 'round'), (x - .13, y - .13, .22, x + .13, y + .13, .235, DARK, 'round'),
            *((a - .012, b - .012, 0, a + .012, b + .012, .62, DARK) for a in (x - .12, x + .12) for b in (y - .12, y + .12))]


def bed(w, d, h):
    top = max(h, .3)
    out = [*legs(w, d, .14, OAK, .06, .06), (0, 0, .12, w, d, top * .6, OAK), (0, 0, .12, w, .06, max(.95, h), OAK, 'soft'), (.04, .07, top * .55, w - .04, d - .03, top, LINEN, 'soft'),
           (.02, .72, top * .62, w - .02, d - .01, top + .05, CLOTH, 'soft'), (.015, .62, top - .06, w - .015, .86, top + .07, WHITE, 'soft'),
           (.0, d - .62, top * .66, w, d - .16, top + .075, SAGE, 'soft')]
    n = 1 if w < 1.3 else 2
    return out + [(w * i / n + .09, .11, top - .01, w * (i + 1) / n - .09, .55, top + .13, WHITE, 'soft') for i in range(n)]


def sofa(w, d, h):
    seat, n, arm = min(.44, h * .58), max(1, round((w - .3) / .75)), .16
    step = (w - 2 * arm) / n
    out = [*legs(w, d, .1, DARK, .04, .06), (0, 0, .09, w, d - .02, seat - .13, CREAM, 'soft'), (0, 0, .09, w, .2, h - .06, CREAM, 'soft'),
           (0, 0, .09, arm, d, seat + .17, CREAM, 'soft'), (w - arm, 0, .09, w, d, seat + .17, CREAM, 'soft')]
    for i in range(n):
        x = arm + step * i
        out += [(x + .006, .17, seat - .15, x + step - .006, d + .01, seat + .02, LINEN, 'soft'), (x + .02, .16, seat, x + step - .02, .34, h + .02, LINEN, 'soft')]
    return out + ([(arm + .03, .3, seat + .01, arm + .4, .45, seat + .33, CLOTH, 'soft'), (w - arm - .42, .3, seat + .01, w - arm - .06, .43, seat + .3, CLAY, 'soft')] if n > 1 else [])


def places(w, d):
    """Chairs along both long sides, and one at each end when the table is long enough."""
    n = max(1, int(w / .62))
    return [(w * (i + .5) / n, side) for i in range(n) for side in (-1, 1)]


def table(w, d, h):
    out = [(0, 0, h - .035, w, d, h, OAK, 'soft'), (.08, .08, h - .1, w - .08, d - .08, h - .035, OAK), *legs(w, d, h - .035, OAK, .06, .06),
           (w / 2 - .11, d / 2 - .11, h, w / 2 + .11, d / 2 + .11, h + .06, CLOTH, 'round')]
    for x, side in places(w, d):
        out += chair(x, -.12, -1) if side < 0 else chair(x, d + .12)
    return out


def round_table(w, d, h):
    out = [(0, 0, h - .035, w, d, h, OAK, 'round'), (w / 2 - .05, d / 2 - .05, .03, w / 2 + .05, d / 2 + .05, h - .03, OAK, 'round'), (w * .28, d * .28, 0, w * .72, d * .72, .03, OAK, 'round')]
    return out + chair(w / 2, -.1, -1) + chair(w / 2, d + .1) + side_chair(-.1, d / 2, -1) + side_chair(w + .1, d / 2, 1)


def side_chair(x, y, turn):
    """A chair whose back is to the left or the right of the table."""
    return turned(chair(0, 0), x, y, turn)


def turned(solids, x, y, turn):
    out = []
    for l, k, b, r, f, t, c, *more in solids:
        a, z = (k, f) if turn > 0 else (-f, -k)
        out.append((x + a, y + l, b, x + z, y + r, t, c, *more))
    return out


def coffee_table(w, d, h):
    return [(0, 0, h - .035, w, d, h, OAK, 'soft'), *legs(w, d, h - .03, OAK, .04, .05), (.07, .06, h * .35, w - .07, d - .06, h * .35 + .02, OAK),
            (w * .18, d * .25, h, w * .42, d * .72, h + .035, CLAY), (w * .2, d * .3, h + .035, w * .4, d * .7, h + .06, LINEN), (w * .66, d * .38, h, w * .66 + .12, d * .38 + .12, h + .14, WHITE, 'round')]


def desk(w, d, h):
    return [(0, 0, h - .035, w, d, h, OAK, 'soft'), *legs(w, d, h - .035, DARK, .035, .03), (w - .45, .06, h - .16, w - .06, d - .05, h - .035, OAK),
            (w * .28, .13, h + .13, w * .72, .15, h + .45, DARK), (w * .5 - .1, .08, h, w * .5 + .1, .24, h + .012, STEEL), (w * .5 - .02, .1, h, w * .5 + .02, .13, h + .2, STEEL),
            (w * .33, .34, h, w * .67, .47, h + .018, WHITE), (w * .08, .1, h, w * .08 + .11, .21, h + .02, DARK, 'round'), (w * .08 + .045, .145, h, w * .08 + .065, .165, h + .36, DARK),
            (w * .08, .12, h + .34, w * .08 + .17, .22, h + .43, WARM, 'glow'), *chair(w / 2, d + .1)]


def units(w, d, h, front=WHITE):
    """Base cupboards with a recessed plinth, doors and slim handles."""
    n = max(1, round(w / .6))
    out = [(.02, 0, 0, w - .02, d - .07, .1, DARK), (0, 0, .1, w, d - .025, h - .04, CREAM)]
    for i in range(n):
        a, b = w * i / n + .003, w * (i + 1) / n - .003
        out += [(a, d - .025, .105, b, d - .005, h - .045, front), (a + .1, d - .005, h - .1, b - .1, d + .012, h - .085, BRASS)]
    return out


def kitchen(w, d, h):
    out = [*units(w, d, h, '#c9d6cc'), (0, 0, h - .035, w, d + .01, h, OAK), (0, 0, h, w, .015, h + .08, OAK)]
    if w > 1.5:
        s, c = sink_at(w), hob_at(w)
        out += [(s - .27, .1, h, s + .27, d - .09, h + .004, STEEL), (s - .22, .15, h + .004, s + .22, d - .13, h + .006, '#8d9895'), (s - .015, .05, h, s + .015, .08, h + .3, BRASS, 'round'),
                (s - .012, .05, h + .27, s + .012, .24, h + .295, BRASS), (c - .29, .07, h, c + .29, d - .06, h + .008, DARK), (c - .27, d - .004, .16, c + .27, d + .004, h - .14, DARK),
                (c - .24, d + .004, h - .2, c + .24, d + .022, h - .185, STEEL)]
        out += [(c + a - .085, y - .085, h + .008, c + a + .085, y + .085, h + .011, '#566560', 'round') for a in (-.14, .14) for y in (d * .32, d * .68)]
        out += [(w * .45, .08, h, w * .45 + .1, .18, h + .19, WHITE, 'round'), (w * .45 + .13, .07, h, w * .45 + .22, .16, h + .13, CLAY, 'round')]
    return out


def sink_at(w):
    """Middle of the sink along a kitchen run, m from its left end."""
    return max(.45, w * .2)


def hob_at(w):
    return min(w - .45, w * .72)


def island(w, d, h):
    out = [*units(w, d - .22, h, '#c9d6cc'), (0, 0, h - .04, w, d, h, OAK, 'soft')]
    n = max(1, int(w / .65))
    for i in range(n):
        out += stool(w * (i + .5) / n, d + .12)
    return out + [(w * .5 - .15, d * .4 - .15, h, w * .5 + .15, d * .4 + .15, h + .08, LINEN, 'round')]


def wall_units(w, d, h):
    n = max(1, round(w / .6))
    return [(0, 0, 0, w, d - .02, h, CREAM), *((w * i / n + .003, d - .02, .003, w * (i + 1) / n - .003, d, h - .003, WHITE) for i in range(n)), (.05, d - .12, -.012, w - .05, d - .09, 0, WARM, 'glow')]


def cupboard(w, d, h):
    n = max(1, round(w / .55))
    out = [(.01, 0, 0, w - .01, d - .06, .07, DARK), (0, 0, .07, w, d - .022, h, OAK)]
    for i in range(n):
        a, b = w * i / n + .003, w * (i + 1) / n - .003
        x = b - .05 if i % 2 == 0 else a + .035
        out += [(a, d - .022, .075, b, d, h - .005, WHITE), (x, d, h * .42, x + .015, d + .018, h * .42 + .25, BRASS)]
    return out


def shelves(w, d, h):
    n, across = max(1, round(h / .36)), max(1, round(w / .8))
    out = [(0, 0, 0, w, .015, h, OAK), (0, 0, h - .025, w, d, h, OAK), *((w * i / across - (.025 if i else 0), 0, 0, w * i / across + (0 if i else .025), d, h, OAK) for i in range(across + 1))]
    for i in range(n):
        z = h * i / n
        out.append((0, 0, z, w, d - .005, z + .025, OAK))
        for j in range(across):
            x, end, k = w * j / across + .04, w * (j + 1) / across - .04, i * 5 + j * 3
            stop = x + (end - x) * (.55 + .4 * ((k * .37) % 1))
            while x < stop:
                wide = .022 + .02 * ((k * .618) % 1)
                out.append((x, .03, z + .025, min(end, x + wide), .03 + min(d - .06, .15 + .05 * ((k * .41) % 1)), z + .025 + min(h / n - .06, .19 + .08 * ((k * .73) % 1)),
                            (CLOTH, CLAY, LINEN, SAGE, '#46625a', WHITE)[k % 6]))
                x, k = x + wide + .002, k + 1
            if i % 2 and end - stop > .16:
                out.append((end - .14, .06, z + .025, end - .02, .18, z + .025 + .14, CREAM, 'round'))
    return out


def tv(w, d, h):
    low = min(.45, h * .4)
    n = max(2, round(w / .6))
    return [(.02, .02, 0, w - .02, d - .04, .06, DARK), (0, 0, .06, w, d - .02, low, OAK), *((w * i / n + .003, d - .02, .065, w * (i + 1) / n - .003, d, low - .02, WHITE) for i in range(n)),
            (w * .5 - .62, .06, low + .08, w * .5 + .62, .09, max(h, low + .78), DARK), (w * .5 - .15, .05, low, w * .5 + .15, .2, low + .015, DARK), (w * .5 - .03, .06, low, w * .5 + .03, .08, low + .1, DARK),
            (.08, d * .3, low, .22, d * .3 + .14, low + .2, CLOTH, 'round')]


def bath(w, d, h):
    rim = h - .03
    return [(.02, .02, 0, w - .02, d - .02, rim, WHITE), (0, 0, rim, w, .07, h, WHITE, 'soft'), (0, d - .07, rim, w, d, h, WHITE, 'soft'), (0, 0, rim, .08, d, h, WHITE, 'soft'), (w - .08, 0, rim, w, d, h, WHITE, 'soft'),
            (.07, .06, rim - .01, w - .07, d - .06, rim + .002, WATER), (.11, d / 2 - .015, h, .14, d / 2 + .015, h + .17, BRASS, 'round'), (.11, d / 2 - .012, h + .15, .27, d / 2 + .012, h + .172, BRASS)]


def shower(w, d, h):
    return [(0, 0, 0, w, d, .035, WHITE), (.05, .05, .035, w - .05, d - .05, .04, WATER), (w / 2 - .012, .02, .95, w / 2 + .012, .045, 2.1, BRASS), (w / 2 - .012, .02, 2.08, w / 2 + .012, .3, 2.1, BRASS),
            (w / 2 - .12, .18, 2.05, w / 2 + .12, .42, 2.075, BRASS, 'round'), (0, d - .012, .035, w * .45, d, 2.0, '#dbe8e8')]


def toilet(w, d, h):
    return [(0, 0, 0, w, .15, max(h, .82), WHITE, 'soft'), (.06, .12, 0, w - .06, d - .12, .3, WHITE, 'round'), (.01, .13, .28, w - .01, d, .41, WHITE, 'round'), (.0, .14, .41, w, d, .435, CREAM, 'round'),
            (w / 2 - .09, .04, max(h, .82), w / 2 + .09, .1, max(h, .82) + .008, STEEL)]


def basin(w, d, h):
    return [(.02, 0, .32, w - .02, d - .03, h - .12, OAK), (.024, d - .03, .325, w / 2 - .002, d - .012, h - .125, OAK), (w / 2 + .002, d - .03, .325, w - .024, d - .012, h - .125, OAK), (0, 0, h - .12, w, d, h - .02, WHITE, 'soft'),
            (w / 2 - .22, .1, h - .02, w / 2 + .22, d - .04, h + .05, WHITE, 'round'), (w / 2 - .19, .13, h + .05, w / 2 + .19, d - .07, h + .053, WATER, 'round'), (w / 2 - .012, .04, h - .02, w / 2 + .012, .065, h + .19, BRASS),
            (w / 2 - .012, .04, h + .17, w / 2 + .012, .17, h + .19, BRASS), (w / 2 - .28, .0, h + .3, w / 2 + .28, .02, h + 1.05, '#dfe9ea', 'soft')]


def stove(w, d, h):
    return [(.04, .04, 0, w - .04, d - .04, .08, DARK), (0, 0, .08, w, d, h, DARK, 'soft'), (.06, d, h * .34, w - .06, d + .012, h * .82, '#1b2422'), (.1, d + .012, h * .38, w - .1, d + .016, h * .72, '#ffb35c', 'glow'),
            (w / 2 - .075, d / 2 - .075, h, w / 2 + .075, d / 2 + .075, max(2.4, h), DARK, 'round')]


def rug(w, d, h):
    top = max(.012, h)
    return [(0, 0, 0, w, d, top, '#e6d8b8'), (.09, .09, top, w - .09, d - .09, top + .002, '#f0e6cd'), (.17, .17, top + .002, w - .17, d - .17, top + .003, '#e2d3b0')]


def fridge(w, d, h):
    # Hung on the left, with its handles on the right.
    return [(0, 0, 0, w, d - .04, h, STEEL), (.003, d - .04, .05, w - .003, d, h * .36, '#d5dad7', 'soft'), (.003, d - .04, h * .365, w - .003, d, h - .004, '#d5dad7', 'soft'),
            (w - .07, d, h * .42, w - .05, d + .025, h * .66, STEEL), (w - .07, d, h * .2, w - .05, d + .025, h * .34, STEEL)]


def washer(w, d, h):
    return [(0, 0, 0, w, d - .01, h, WHITE, 'soft'), (.04, d - .012, h - .12, w - .04, d - .004, h - .03, STEEL), (w * .2, d - .012, h * .2, w * .8, d + .004, h * .74, STEEL, 'disc'), (w * .27, d + .002, h * .27, w * .73, d + .012, h * .67, '#3e4d4b', 'disc')]


def tank(w, d, h):
    return [(0, 0, .05, w, d, h - .05, WHITE, 'round'), (.04, .04, 0, w - .04, d - .04, h, STEEL, 'round')]


def bedside(w, d, h):
    return [*legs(w, d, .14, OAK, .03, .03), (0, 0, .13, w, d, h, OAK, 'soft'), (.02, d, .17, w - .02, d + .012, h - .03, WHITE), (w / 2 - .06, d / 2 - .06, h, w / 2 + .06, d / 2 + .06, h + .015, BRASS, 'round'),
            (w / 2 - .01, d / 2 - .01, h, w / 2 + .01, d / 2 + .01, h + .22, BRASS), (w / 2 - .1, d / 2 - .1, h + .18, w / 2 + .1, d / 2 + .1, h + .36, WARM, 'glow')]


def lamp(w, d, h):
    x, y = w / 2, d / 2
    return [(x - .13, y - .13, 0, x + .13, y + .13, .02, DARK, 'round'), (x - .011, y - .011, 0, x + .011, y + .011, h - .2, DARK), (0, 0, h - .28, w, d, h, WARM, 'glow')]


def plant(w, d, h):
    pot, x, y, r = min(.32, h * .3), w / 2, d / 2, min(w, d) / 2
    out = [(x - r * .5, y - r * .5, 0, x + r * .5, y + r * .5, pot, CLAY, 'round'), (x - .015, y - .015, pot, x + .015, y + .015, h * .7, '#8d7a62')]
    for i in range(6):
        a, up = i * 2.4, pot + (h - pot) * (.25 + .11 * i)
        size = r * (.62 - .05 * i)
        cx, cy = x + math.cos(a) * (r - size) * .95, y + math.sin(a) * (r - size) * .95
        out.append((cx - size, cy - size, up - size * .7, cx + size, cy + size, min(h, up + size * .9), LEAF if i % 2 else '#84a274', 'ball'))
    return out


def bench(w, d, h):
    return [(0, 0, h - .05, w, d, h, OAK, 'soft'), *legs(w, d, h - .04, OAK, .05, .05), (.06, .05, h * .3, w - .06, d - .05, h * .3 + .02, OAK)]


def coats(w, d, h):
    """Hooks on a rail above a bench with room for shoes."""
    n = max(2, round(w / .22))
    out = [*bench(w, d, .45), (0, 0, 1.6, w, .025, 1.72, OAK), (0, 0, h - .03, w, d * .6, h, OAK)]
    for i in range(n):
        x = w * (i + .5) / n
        out.append((x - .01, .025, 1.64, x + .01, .08, 1.66, BRASS))
        if i % 3 != 2:
            out.append((x - .1, .03, .85, x + .1, .15, 1.64, (CLOTH, '#46625a', CLAY)[i % 3], 'soft'))
    return out


def stairs(w, d, h, steps=None):
    """Straight steps that rise from the front to the back. When they were counted, the last one is the floor or landing above."""
    if steps:
        n = steps - 1
        out = [(0, d * i / n, max(0, h * (n - i) / steps - .3), w, d * (i + 1) / n + .02, h * (n - i) / steps - .03, WHITE) for i in range(n)]
        out += [(0, d * i / n, h * (n - i) / steps - .03, w, d * (i + 1) / n + .03, h * (n - i) / steps, OAK) for i in range(n)]
        return out + [(0, 0, h * n / steps, w, .02, h, WHITE)]
    n = max(3, round(h / .185))
    out = [(0, d * i / n, max(0, h * (1 - i / n) - .3), w, d * (i + 1) / n + .02, h * (1 - i / n) - .03, WHITE) for i in range(n)]
    return out + [(0, d * i / n, h * (1 - i / n) - .03, w, d * (i + 1) / n + .03, h * (1 - i / n), OAK) for i in range(n)]


KINDS = {'bed': (bed, (1.6, 2.05, .5)), 'bedside table': (bedside, (.45, .4, .5)), 'cupboard': (cupboard, (1.2, .6, 2.2)), 'sofa': (sofa, (2.1, .9, .8)), 'armchair': (sofa, (.85, .85, .8)),
         'coffee table': (coffee_table, (1.1, .6, .4)), 'tv': (tv, (1.6, .4, 1.25)), 'shelves': (shelves, (1.2, .3, 2.0)), 'table': (table, (1.8, .9, .75)), 'round table': (round_table, (1.1, 1.1, .75)),
         'desk': (desk, (1.4, .7, .74)), 'kitchen': (kitchen, (2.4, .6, .9)), 'wall units': (wall_units, (1.8, .35, .7)), 'island': (island, (2.4, 1.0, .92)), 'fridge': (fridge, (.6, .65, 1.9)),
         'washer': (washer, (.6, .6, .86)), 'bath': (bath, (1.7, .75, .55)), 'shower': (shower, (.9, .9, 2.1)), 'toilet': (toilet, (.38, .6, .8)), 'basin': (basin, (.7, .46, .85)),
         'coats': (coats, (1.2, .4, 1.95)), 'bench': (bench, (1.2, .4, .45)), 'stairs': (stairs, (.95, 3.8, 2.9)), 'stove': (stove, (.55, .45, 1.0)), 'tank': (tank, (.7, .7, 1.8)),
         'rug': (rug, (2.4, 1.7, .012)), 'lamp': (lamp, (.42, .42, 1.6)), 'plant': (plant, (.6, .6, 1.3))}
# How high a kind hangs above the floor when it is added.
HANGS = {'wall units': 1.45}


def solid(low, high, shape=None):
    """Flat faces of one piece, facing outwards."""
    lo, hi = np.array(low, float), np.array(high, float)
    size, mid = hi - lo, (lo + hi) / 2
    if shape == 'soft':
        # A box with its edges and corners cut. Smooth shading then makes it read as rounded.
        r = min(.045, .3 * size.min())
        out = []
        for axis in range(3):
            u, v = [a for a in range(3) if a != axis]
            for end in (0, 1):
                face = []
                for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = np.empty(3)
                    p[axis], p[u], p[v] = (lo, hi)[end][axis], (lo[u] + r, hi[u] - r)[a], (lo[v] + r, hi[v] - r)[b]
                    face.append(p)
                out.append(face)
            # The four cut edges that run along this axis.
            for a in (0, 1):
                for b in (0, 1):
                    face = []
                    for w, first in ((lo[axis] + r, True), (hi[axis] - r, True), (hi[axis] - r, False), (lo[axis] + r, False)):
                        p = np.empty(3)
                        p[axis] = w
                        p[u] = (lo, hi)[a][u] if first else (lo[u] + r, hi[u] - r)[a]
                        p[v] = (lo[v] + r, hi[v] - r)[b] if first else (lo, hi)[b][v]
                        face.append(p)
                    out.append(face)
        for a in (0, 1):
            for b in (0, 1):
                for c in (0, 1):
                    edge, inner = np.array([(lo, hi)[e][i] for i, e in enumerate((a, b, c))]), np.array([(lo[i] + r, hi[i] - r)[e] for i, e in enumerate((a, b, c))])
                    out.append([np.where(np.arange(3) == i, edge, inner) for i in range(3)])
        return [outward(f, mid) for f in out]
    if shape in ('round', 'glow', 'disc'):
        axis = 1 if shape == 'disc' and size[1] < size[0] else 0 if shape == 'disc' else 2
        u, v = [a for a in range(3) if a != axis]
        t = np.linspace(0, 2 * math.pi, 17)[:-1]

        def ring(w, k=1.):
            p = np.empty((len(t), 3))
            p[:, axis], p[:, u], p[:, v] = w, mid[u] + k * size[u] / 2 * np.cos(t), mid[v] + k * size[v] / 2 * np.sin(t)
            return p
        a, b = ring(lo[axis]), ring(hi[axis], .8 if shape == 'glow' else 1)
        return [outward(list(f), mid) for f in [a, b, *([p, q, s, r] for p, q, s, r in zip(a, np.roll(a, -1, 0), np.roll(b, -1, 0), b))]]
    if shape == 'ball':
        t, s = np.linspace(0, 2 * math.pi, 11)[:-1], np.linspace(-math.pi / 2, math.pi / 2, 6)
        rings = [mid + size / 2 * np.column_stack([np.cos(e) * np.cos(t), np.cos(e) * np.sin(t), np.full(len(t), np.sin(e))]) for e in s]
        out = []
        for i, (a, b) in enumerate(zip(rings, rings[1:])):
            for p, q, r, k in zip(a, np.roll(a, -1, 0), np.roll(b, -1, 0), b):
                out.append(outward([p, q, r] if i == len(s) - 2 else [p, r, k] if not i else [p, q, r, k], mid))
        return out
    (x, y, z), (X, Y, Z) = lo, hi
    return ([(x, y, z), (x, Y, z), (X, Y, z), (X, y, z)], [(x, y, Z), (X, y, Z), (X, Y, Z), (x, Y, Z)],
            [(x, y, z), (X, y, z), (X, y, Z), (x, y, Z)], [(x, Y, z), (x, Y, Z), (X, Y, Z), (X, Y, z)],
            [(x, y, z), (x, y, Z), (x, Y, Z), (x, Y, z)], [(X, y, z), (X, Y, z), (X, Y, Z), (X, y, Z)])


def outward(face, middle):
    # Written out, since this runs for every face of every piece in every drawing.
    n = [0., 0., 0.]
    for (a, b, c), (d, e, f) in zip(face, [*face[1:], face[0]]):
        n[0] += b * f - c * e
        n[1] += c * d - a * f
        n[2] += a * e - b * d
    k = len(face)
    return face if sum(n[i] * (sum(p[i] for p in face) / k - middle[i]) for i in range(3)) >= 0 else face[::-1]


def stairwell(house, z, near=.4):
    """The boxes a floor stays open above: stairs that arrive at it, and the landings and flights before them that leave too little room for a head."""
    apart = lambda b, c: max(max(b['min'][i] - c['max'][i], c['min'][i] - b['max'][i]) for i in (0, 1))
    thin = lambda b: b['kind'] is None and b['max'][2] - b['min'][2] < .35

    def before(found):
        for b in found:
            start = b['min'][2] if b['kind'] == 'stairs' else b['max'][2]
            found += [c for c in house.boxes if (c['kind'] == 'stairs' or thin(c)) and not any(c is q for q in found) and apart(b, c) < .1 and z - 2.1 < c['max'][2] < start + .02 and c['max'][2] > start - .3]
        return found
    arrive = [b for b in house.boxes if b['kind'] == 'stairs' and abs(b['max'][2] - z) < near]
    if arrive:
        return before(arrive)
    # Steps that turn at the top are plain boards. One of them alone is a shelf.
    last = [b for b in house.boxes if thin(b) and .1 < z - b['max'][2] < .27]
    return next((w for w in (before([b]) for b in last) if any(b['kind'] == 'stairs' for b in w)), [])


def front(house, b):
    """The way a piece of furniture faces. Without a choice, its back goes to the nearest wall."""
    if b['faces']:
        return b['faces']
    (x, y, z), (X, Y, _) = b['min'], b['max']
    wide = X - x >= Y - y
    # A bed's head and a toilet's cistern are on a short side. Everything else has its back on a long one.
    if b['kind'] in ('bed', 'toilet', 'stairs'):
        wide = not wide
    best = None
    for name, p in (dict(south=((x + X) / 2, Y), north=((x + X) / 2, y)) if wide else dict(west=(X, (y + Y) / 2), east=(x, (y + Y) / 2))).items():
        for w in house.walls:
            d = np.array(p) - w.a
            if -.1 < d @ w.along < w.length + .1 and w.base < z + 1:
                gap = abs(abs(d @ w.left) - w.thickness / 2)
                if best is None or gap < best[0] - .01:
                    best = (gap, name)
    return best[1] if best else 'south'


def right_of(house, b):
    """The way to the right for someone who stands in front of a piece and looks at it."""
    return np.array(dict(south=(1, 0), north=(-1, 0), east=(0, 1), west=(0, -1))[front(house, b)], float)


def hinge(house, b):
    """The side a fridge door hangs on, as seen from in front: left or right.

    Without a choice it opens away from the worktop, so that you can put down what you take out and the open door is not in your way.
    """
    if b['hinge']:
        return b['hinge']
    right, mid = right_of(house, b), np.add(b['min'][:2], b['max'][:2]) / 2
    runs = [((np.maximum(0, np.maximum(np.subtract(b['min'][:2], c['max'][:2]), np.subtract(c['min'][:2], b['max'][:2]))) ** 2).sum(), i, c) for i, c in enumerate(house.boxes) if c['kind'] in ('kitchen', 'island') and abs(c['min'][2] - b['min'][2]) < 1]
    for far, _, c in sorted(runs, key=lambda v: v[:2]):
        side = float((np.add(c['min'][:2], c['max'][:2]) / 2 - mid) @ right)
        if far < 9 and abs(side) > .3:
            return 'left' if side > 0 else 'right'
    return 'right'


def under_glass(house, b, at):
    """The window behind a place along a worktop, given in m from its left end, or None."""
    right, low, high = right_of(house, b), np.array(b['min'][:2], float), np.array(b['max'][:2], float)
    wide = abs((high - low) @ right)
    p = (low + high) / 2 + right * (at - wide / 2)
    for o in house.windows:
        q = p - o.wall.a
        if o.left - .05 < q @ o.wall.along < o.right + .05 and abs(q @ o.wall.left) < o.wall.thickness / 2 + .75 and abs(o.wall.along @ right) > .9 and min(z for _, z in o.outline) < b['max'][2] + .8 and max(z for _, z in o.outline) > b['max'][2]:
            return o
    return None


def spots(house, b):
    """Middle of the sink and of the hob along a worktop, m from its left end. Without a choice the sink gets the window and the hob the wall."""
    right, low, high = right_of(house, b), np.array(b['min'][:2], float), np.array(b['max'][:2], float)
    w = float(abs((high - low) @ right))
    left, other = (sink_at(w), hob_at(w)), (w - sink_at(w), w - hob_at(w))
    if b['sink']:
        return left if b['sink'] == 'left' else other
    worth = [bool(under_glass(house, b, s)) - 2 * bool(under_glass(house, b, h)) for s, h in (left, other)]
    return other if worth[1] > worth[0] else left


def flue(house, b):
    """How high a stove pipe goes: through the roof above it and a little further."""
    x, y = np.add(b['min'][:2], b['max'][:2]) / 2
    roof = float(house.roof_height(x, y, b['max'][2]))
    return roof + .9 - b['min'][2] if math.isfinite(roof) else None


def blocks(house, b):
    """A box from the house file as (low corner, high corner, colour, shape), in house axes. Colour is None for a plain box."""
    (x, y, z), (X, Y, Z) = b['min'], b['max']
    if b['kind'] is None:
        return [((x, y, z), (X, Y, Z), None, None)]
    way = front(house, b)
    turned = way in ('east', 'west')
    w, d = (Y - y, X - x) if turned else (X - x, Y - y)
    out = []
    pieces = stairs(w, d, Z - z, b['steps']) if b['kind'] == 'stairs' else KINDS[b['kind']][0](w, d, Z - z)
    if b['kind'] == 'fridge' and hinge(house, b) == 'right' or b['kind'] == 'kitchen' and w > 1.5 and spots(house, b)[0] > w / 2:
        pieces = [(w - r, k, bottom, w - l, *rest) for l, k, bottom, r, *rest in pieces]
    if b['kind'] == 'stove' and flue(house, b):
        pieces[-1] = (*pieces[-1][:5], flue(house, b), *pieces[-1][6:])
    for l, k, bottom, r, f, top, colour, *more in pieces:
        # Depth runs from the back to the front, so it is measured from the side opposite to the way it faces.
        if way == 'south':
            p, q = (x + l, Y - f), (x + r, Y - k)
        elif way == 'north':
            p, q = (X - r, y + k), (X - l, y + f)
        elif way == 'east':
            p, q = (x + k, y + l), (x + f, y + r)
        else:
            p, q = (X - f, Y - r), (X - k, Y - l)
        out.append(((*p, z + bottom), (*q, z + top), colour, more[0] if more else None))
    return out

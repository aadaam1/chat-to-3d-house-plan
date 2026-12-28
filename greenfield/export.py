"""Files other programs can open: plans as DXF for CAD, and the whole house as OBJ for 3D programs. Both in metres."""
import math
import re

import numpy as np

from .drawing import Paper, cut_marks, cut_walls, cuts, dimensions, door_marks, numbered, spread, tags
from .model import levels, name_point, shapes

LAYERS = dict(WALLS=7, INNER_WALLS=30, WINDOWS=5, DOORS=3, ROOMS=8, NAMES=7, FURNITURE=9, ROOF=4, DIMENSIONS=8, NUMBERS=1, SECTIONS=1, TERRACE=9, WALL_LAYERS=8, NEIGHBOURS=8)
DASHED = ('ROOF',)


def plain(text):
    """DXF R12 is ASCII. Other letters are written as codes that CAD programs show correctly."""
    return ''.join(c if 31 < ord(c) < 127 else f'\\U+{ord(c):04X}' if ord(c) < 65536 else '?' for c in str(text))


class Cad(Paper):
    """Takes the same marks as a drawing on paper, and keeps them as lines and text in metres on one CAD layer. Sizes suit 1:100."""

    def __init__(self, shape, words, us=False):
        self.k, self.x, self.y, self.us = 10., 0., 0., us
        self.shape, self.words, self.layer, self.out = shape, words, '', []

    def area(self, points, fill, stroke='none', width=.13, more='', holes=()):
        for ring in (points, *holes):
            self.shape(self.layer, ring)

    def line(self, a, b, stroke='', width=.13, dash=''):
        self.shape(self.layer, [a, b], False)

    def trace(self, points, stroke='', width=.13):
        self.shape(self.layer, points, False)

    def text(self, p, words, size=2.9, colour='', weight=400, anchor='middle', dx=0, dy=0, turn=0, halo=True):
        # Letters on paper are measured over their full height, and in CAD over a capital.
        self.words(self.layer, (p[0] + dx / self.k, p[1] - dy / self.k), words, size * .72 / self.k, -turn)

    def tag(self, p, words, size=2, dx=0, dy=0):
        p = (p[0] + dx / self.k, p[1] - dy / self.k)
        wide, high = (len(words) * size * .6 + 1.3) / 2 / self.k, size * .72 / self.k
        self.shape(self.layer, [(p[0] - wide, p[1] - high), (p[0] + wide, p[1] - high), (p[0] + wide, p[1] + high), (p[0] - wide, p[1] + high)])
        self.text(p, words, size, dy=size * .36)


def dxf(house, level=0):
    floor, members = levels(house)[level]
    z = floor + 1.2
    out = ['0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '9', '$INSUNITS', '70', '6', '0', 'ENDSEC', '0', 'SECTION', '2', 'TABLES',
           '0', 'TABLE', '2', 'LTYPE', '70', '2', '0', 'LTYPE', '2', 'CONTINUOUS', '70', '0', '3', 'Solid', '72', '65', '73', '0', '40', '0.0',
           '0', 'LTYPE', '2', 'DASHED', '70', '0', '3', 'Dashed', '72', '65', '73', '2', '40', '0.325', '49', '0.2', '49', '-0.125', '0', 'ENDTAB', '0', 'TABLE', '2', 'LAYER', '70', str(len(LAYERS))]
    for name, c in LAYERS.items():
        out += ['0', 'LAYER', '2', name, '70', '0', '62', str(c), '6', 'DASHED' if name in DASHED else 'CONTINUOUS']
    out += ['0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES']

    def shape(layer, points, closed=True):
        nonlocal out
        out += ['0', 'POLYLINE', '8', layer, '66', '1', '70', str(int(closed)), '10', '0', '20', '0', '30', '0']
        for p in points:
            out += ['0', 'VERTEX', '8', layer, '10', f'{p[0]:.4f}', '20', f'{p[1]:.4f}', '30', '0']
        out += ['0', 'SEQEND', '8', layer]

    def words(layer, p, text, size, turn=0):
        nonlocal out
        out += ['0', 'TEXT', '8', layer, '10', f'{p[0]:.4f}', '20', f'{p[1]:.4f}', '30', '0', '40', f'{size:.3f}', '1', plain(text), '50', f'{turn:g}', '72', '1', '11', f'{p[0]:.4f}', '21', f'{p[1]:.4f}', '31', '0']
    cad = Cad(shape, words, house.us)
    for i in members:
        r = house.rooms[i]
        shape('ROOMS', r['outline'])
        x, y = name_point(house, r)
        for text, dy, size in ((r['id'], 0, .2), (f'{r["area"]:.1f} m2', -.28, .16)):
            words('NAMES', (x, y + dy), text, size)
    for order, points, _ in cut_walls(house, z, True):
        shape(('WALLS', 'INNER_WALLS', 'WALL_LAYERS')[order], points)
    for w in house.walls:
        for o in w.openings:
            low, high = min(q[1] for q in o.outline), max(q[1] for q in o.outline)
            if o.kind == 'window' and low < z + .7 and high > z:
                shape('WINDOWS', [w.point(u, 0, d)[:2] for u, d in ((o.left, -.04), (o.right, -.04), (o.right, .04), (o.left, .04))])
            elif o.kind == 'door' and low < z + .7 and high > z:
                cad.layer = 'DOORS'
                door_marks(cad, house, o, z)
    for b in house.boxes:
        (x, y, z0), (X, Y, _) = b['min'], b['max']
        if floor - 1 < z0 < z:
            shape('FURNITURE', [(x, y), (X, y), (X, Y), (x, Y)])
    for n in house.neighbours if not level else ():
        shape('NEIGHBOURS', n['outline'])
    for s in house.surfaces:
        if s['roof'] and s['points'][:, 2].max() > z:
            shape('ROOF', s['points'][:, :2])
        elif not s['roof'] and abs(s['points'][:, 2].max() - floor) < .6:
            shape('TERRACE', s['points'][:, :2])
    # Sizes, numbers and section lines, laid out as on the printed plan.
    cad.layer = 'NUMBERS'
    numbered(cad, house, z, tags(house))
    low, high = spread(house, z)
    for s in house.surfaces:
        # Clear of the eaves and the terrace.
        if s['points'][:, 2].max() > z if s['roof'] else abs(s['points'][:, 2].max() - floor) < .6:
            low, high = np.minimum(low, s['points'][:, :2].min(0)), np.maximum(high, s['points'][:, :2].max(0))
    cad.layer = 'DIMENSIONS'
    dimensions(cad, house, z, low, high, 7)
    if not level:
        cad.layer = 'SECTIONS'
        cut_marks(cad, cuts(house)[:2], low, high)
    return '\r\n'.join(out + ['0', 'ENDSEC', '0', 'EOF', ''])


def obj(house):
    """Returns the OBJ text and its MTL text. Y is up, as most 3D programs expect."""
    out, colours, points, groups = ['# Metres, Y up', 'mtllib house.mtl'], {}, 0, {}
    for s in shapes(house):
        groups.setdefault((s.kind, s.owner), []).append(s)
    for (kind, owner), own in groups.items():
        out.append(f'g {kind}_{re.sub("[^A-Za-z0-9]+", "_", str(owner))}')
        for s in own:
            name = colours.setdefault(s.colour, f'c{s.colour[1:]}')
            out.append(f'usemtl {name}')
            out += [f'v {p[0]:.4f} {p[2]:.4f} {-p[1]:.4f}' for p in s.points]
            out.append('f ' + ' '.join(str(points + i + 1) for i in range(len(s.points))))
            points += len(s.points)
    mtl = []
    for c, name in colours.items():
        rgb = ' '.join(f'{(int(c[i:i + 2], 16) / 255) ** 2.2:.4f}' for i in (1, 3, 5))
        mtl += [f'newmtl {name}', f'Kd {rgb}', 'd 0.35' if c in ('#d4e5e5', '#dde6e4') else 'd 1', '']
    return '\n'.join(out) + '\n', '\n'.join(mtl)

"""The house as flat faces, and those faces as Radiance geometry turned to true north.

Light, drawings and the 3D view all take their shapes from faces(), so they cannot drift apart.
"""
import math
from collections import namedtuple

import numpy as np


from .house import chord

# kind is floor, ceiling, surface, box, wall, door, frame or glass. owner is the id from the house file. side tells
# which face of a wall this is: left or right of its direction, or an edge.
Face = namedtuple('Face', 'kind owner material points side')

# Furniture too slight to matter for light.
THIN = {'rug', 'lamp', 'plant'}


def rotation(bearing):
    """Matrix from house axes to compass axes, X east and Y north."""
    a = math.radians(bearing)
    return np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1]])


def glass(vt):
    """Radiance glass takes transmissivity, not the transmittance on a data sheet."""
    return (math.sqrt(.8402528435 + .0072522239 * vt * vt) - .9166530661) / .0036261119 / vt


def prism(wall, outline, near, far):
    """Faces of an (along, z) outline extruded across a wall, as (side, points)."""
    a, b = ([wall.point(u, z, d) for u, z in outline] for d in (near, far))
    yield 'right', a
    yield 'left', b[::-1]
    for i in range(len(outline)):
        j = (i + 1) % len(outline)
        yield 'edge', [a[i], b[i], b[j], a[j]]


def block(low, high):
    """The six faces of an upright box."""
    (x, y, z), (X, Y, Z) = low, high
    return ([(x, y, z), (x, Y, z), (X, Y, z), (X, y, z)], [(x, y, Z), (X, y, Z), (X, Y, Z), (x, Y, Z)],
            [(x, y, z), (X, y, z), (X, y, Z), (x, y, Z)], [(x, Y, z), (x, Y, Z), (X, Y, Z), (X, Y, z)],
            [(x, y, z), (x, y, Z), (x, Y, Z), (x, Y, z)], [(X, y, z), (X, Y, z), (X, Y, Z), (X, y, Z)])


def outside(n):
    """The walls and roof of a neighbouring building, as (wall or roof, points), all facing outwards."""
    p, z = [np.array(q, float) for q in n['outline']], n['base']
    top, eaves = z + n['height'], z + (n['height'] if n['eaves'] is None else n['eaves'])
    at = lambda q, h: (float(q[0]), float(q[1]), h)
    if top - eaves < .01:
        return [('wall', [at(a, z), at(b, z), at(b, top), at(a, top)]) for a, b in zip(p, p[1:] + p[:1])] + [('roof', [at(q, top) for q in p])]
    if np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[3] - p[2]) < np.linalg.norm(p[2] - p[1]) + np.linalg.norm(p[0] - p[3]):
        p = p[1:] + p[:1]
    # The ridge joins the middles of the two short sides.
    a, b, c, d = p
    r, s = (b + c) / 2, (d + a) / 2
    out = [('wall', [at(a, z), at(b, z), at(b, eaves), at(a, eaves)]), ('wall', [at(b, z), at(c, z), at(c, eaves), at(r, top), at(b, eaves)]),
           ('wall', [at(c, z), at(d, z), at(d, eaves), at(c, eaves)]), ('wall', [at(d, z), at(a, z), at(a, eaves), at(s, top), at(d, eaves)])]
    # In triangles, since four corners traced from a picture are rarely quite square.
    for slope in ((a, b, r, s), (c, d, s, r)):
        w, x, y, v = at(slope[0], eaves), at(slope[1], eaves), at(slope[2], top), at(slope[3], top)
        out += [('roof', [w, x, y]), ('roof', [w, y, v])]
    return out


def faces(house):
    """Every face of the house, in house axes."""
    for r in house.rooms:
        yield Face('floor', r['id'], 'floor', [(x, y, r['floor']) for x, y in r['outline']], '')
        if not r['open_to_roof']:
            yield Face('ceiling', r['id'], 'ceiling', [(x, y, r['floor'] + r['height']) for x, y in r['outline']], '')
    for s in house.surfaces:
        yield Face('surface', s['id'], s['material'], s['points'], '')
    for b in house.boxes:
        if b['kind'] in THIN:
            continue
        for points in block(b['min'], b['max']):
            yield Face('box', b['id'], b['material'], points, '')
    for n in house.neighbours:
        for _, points in outside(n):
            yield Face('neighbour', n['id'], 'building', points, '')
    for w in house.walls:
        half = w.thickness / 2
        for outline in w.solids:
            for side, points in prism(w, outline, -half, half):
                yield Face('wall', w.id, w.material, points, side)
        for o in w.openings:
            if o.kind == 'door':
                for side, points in prism(w, o.outline, -.025, .025):
                    yield Face('door', o.id, o.material, points, side)
            if o.kind != 'window':
                continue
            depth = min(w.thickness, o.frame_depth) / 2
            pieces = []
            if o.frame:
                n = len(o.outline)
                pieces = [[o.outline[i], o.outline[(i + 1) % n], o.inner[(i + 1) % n], o.inner[i]] for i in range(n)]
            for a, b in o.bars:
                (lo, hi), (low, high) = chord(o.inner, a), chord(o.inner, b)
                mid = chord(o.inner, (a + b) / 2)
                pieces.append([(a, lo), ((a + b) / 2, mid[0]), (b, low), (b, high), ((a + b) / 2, mid[1]), (a, hi)])
            for outline in pieces:
                for side, points in prism(w, outline, -depth, depth):
                    yield Face('frame', o.id, o.material, points, side)
            yield Face('glass', o.id, o.glazing, [w.point(u, z) for u, z in o.inner], '')


def scene(house, empty=(), blocked=(), sky=True, ground='ground', tubes=False):
    """Scene text. Windows hold their glass unless they or their glazing are named in empty or blocked.

    ground='sky' makes the ground count as sky, which shows whether a point can see it.
    """
    turn = rotation(house.site['bearing'])
    lines = []

    def add(material, kind, args):
        lines.append(f'{material} {kind} o{len(lines)}\n0\n0\n{len(args)} ' + ' '.join(f'{v:.9g}' for v in args) + '\n')

    def poly(material, points):
        p = np.asarray(points, float)
        if np.linalg.norm(np.cross(p, np.roll(p, -1, 0)).sum(0)) > 1e-9:
            add(material, 'polygon', (p @ turn.T).ravel())

    names = {m: f'm{i}' for i, m in enumerate(house.reflectance)}
    for m, name in names.items():
        lines.append(f'void plastic {name}\n0\n0\n5 ' + f'{house.reflectance[m]} ' * 3 + '0 0\n')
    lines.append('void plastic blocked\n0\n0\n5 .06 .06 .06 0 0\n')
    lines.append('void plastic ground\n0\n0\n5 ' + f'{house.site["ground_reflectance"]} ' * 3 + '0 0\n')
    panes = {}
    for i, (name, g) in enumerate(house.glazing.items()):
        panes[name] = f'g{i}'
        lines.append(f'void glass g{i}\n0\n0\n3 ' + f'{glass(g["vt"]):.9g} ' * 3 + '\n')
    if sky or ground == 'sky':
        lines.append('void glow skymat\n0\n0\n4 1 1 1 0\n')
    if sky:
        lines.append('skymat source sky\n0\n0\n4 0 0 1 180\n')
    z = house.site['ground_level']
    poly('skymat' if ground == 'sky' else 'ground', [(-200, -200, z), (200, -200, z), (200, 200, z), (-200, 200, z)])

    for f in faces(house):
        if f.kind != 'glass':
            poly(names[f.material], f.points)
        elif f.material not in empty and f.owner not in empty:
            poly('blocked' if f.material in blocked or f.owner in blocked else panes[f.material], f.points)
    if tubes:
        for i, t in enumerate(house.tubes):
            v = 10000 * t['efficiency'] / (179 * math.pi)
            lines.append(f'void light tube{i}\n0\n0\n3 {v} {v} {v}\n')
            add(f'tube{i}', 'ring', [*(turn @ np.array(t['centre'], float)), 0, 0, -1, 0, t['diameter'] / 2])
    return '\n'.join(lines)

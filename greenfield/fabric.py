"""What the house is made of: materials, ready-made constructions, and the heat envelope measured from the geometry.

A construction is a list of layers from the inside out. Heat loss and stored heat both follow from the layers.
"""
import math

import numpy as np

from .house import HouseError, edge_distance, inside, number

# Conductivity W/mK, density kg/m3, specific heat J/kgK. Typical design values, not one maker's.
MATERIALS = dict(
    concrete=(1.8, 2300, 880), screed=(1.3, 2000, 900), brick=(.7, 1700, 840), hollow_brick=(.25, 800, 1000), sand_lime=(1.0, 1900, 900),
    aerated_concrete=(.08, 300, 1000), stone=(2.2, 2500, 850), rammed_earth=(1.1, 2000, 900), clay_plaster=(.7, 1600, 1000),
    lime_render=(.8, 1700, 900), plasterboard=(.21, 900, 1000), tiles=(1.3, 2300, 840), wood=(.13, 500, 1600), clt=(.12, 480, 1600),
    wood_fibre=(.04, 160, 2100), cellulose=(.039, 50, 2100), mineral_wool=(.035, 30, 1030), framed_insulation=(.047, 60, 1300),
    eps=(.035, 20, 1450), xps=(.035, 35, 1450), pir=(.023, 30, 1400), foam_glass=(.04, 120, 1000), straw=(.055, 110, 2000), soil=(1.5, 1800, 1000),
    insulated_brick=(.075, 650, 1000), clay_block=(.2, 700, 1000), adobe=(.6, 1500, 1000), cob=(.7, 1550, 1000), compressed_earth=(.9, 1900, 900),
    hempcrete=(.075, 330, 1500), hemp=(.042, 40, 1600), sheep_wool=(.039, 20, 1700), cork=(.042, 115, 1600), phenolic=(.021, 35, 1400),
    foam_glass_gravel=(.085, 160, 850), gravel=(2.0, 1900, 1000), gypsum_fibre=(.32, 1150, 1100), gypsum_plaster=(.4, 1000, 1000), clay_board=(.35, 1300, 1000),
    cement_render=(1.0, 1800, 1000), fibre_cement=(.4, 1500, 1000), osb=(.13, 620, 1700), plywood=(.13, 500, 1600), hardwood=(.18, 700, 1600), slate=(2.2, 2700, 850), linoleum=(.17, 1200, 1400))

# Layers from the inside out. "fit" takes whatever thickness reaches the wanted U-value, "fill" the rest of the drawn wall.
READY = {
    'timber frame': [('plasterboard', .0125), ('framed_insulation', 'fit'), ('wood_fibre', .06), ('wood', .02)],
    'solid timber': [('clt', .1), ('wood_fibre', 'fit'), ('wood', .02)],
    'brick and insulation': [('clay_plaster', .015), ('brick', .175), ('eps', 'fit'), ('lime_render', .01)],
    'hollow brick and insulation': [('clay_plaster', .015), ('hollow_brick', .24), ('eps', 'fit'), ('lime_render', .01)],
    'concrete and insulation': [('concrete', .18), ('eps', 'fit'), ('lime_render', .01)],
    'aerated concrete': [('clay_plaster', .01), ('aerated_concrete', 'fit'), ('lime_render', .015)],
    'straw bale': [('clay_plaster', .03), ('straw', 'fit'), ('lime_render', .03)],
    'rammed earth and insulation': [('rammed_earth', .3), ('foam_glass', 'fit'), ('lime_render', .02)],
    'timber frame, natural': [('clay_board', .022), ('wood_fibre', .05), ('osb', .015), ('cellulose', 'fit'), ('wood_fibre', .06), ('lime_render', .01)],
    'log wall': [('wood', .2)],
    'log wall, insulated': [('wood', .12), ('wood_fibre', 'fit'), ('wood', .025)],
    'insulated hollow brick': [('clay_plaster', .015), ('insulated_brick', 'fit'), ('lime_render', .02)],
    'clay block and insulation': [('gypsum_plaster', .015), ('clay_block', .2), ('mineral_wool', 'fit'), ('cement_render', .01)],
    'cavity wall': [('gypsum_plaster', .013), ('clay_block', .1), ('mineral_wool', 'fit'), ('brick', .1025)],
    'insulated concrete forms': [('plasterboard', .0125), ('eps', .06), ('concrete', .15), ('eps', 'fit'), ('cement_render', .01)],
    'hempcrete': [('lime_render', .02), ('hempcrete', 'fit'), ('lime_render', .02)],
    'adobe and insulation': [('clay_plaster', .02), ('adobe', .3), ('wood_fibre', 'fit'), ('lime_render', .02)],
    'old brick, insulated outside': [('clay_plaster', .02), ('brick', .45), ('wood_fibre', 'fit'), ('lime_render', .01)],
    'old brick, insulated inside': [('clay_plaster', .015), ('wood_fibre', .08), ('brick', .45), ('lime_render', .02)],
    'old stone, insulated inside': [('lime_render', .02), ('hempcrete', .1), ('stone', .55), ('lime_render', .02)],
    'old brick': [('clay_plaster', .02), ('brick', .45), ('lime_render', .02)],
    'old stone': [('clay_plaster', .02), ('stone', .55), ('lime_render', .02)],
    'timber roof': [('plasterboard', .0125), ('framed_insulation', 'fit'), ('wood_fibre', .04)],
    'boarded roof': [('wood', .025), ('framed_insulation', 'fit'), ('wood_fibre', .06)],
    'solid timber roof': [('clt', .14), ('wood_fibre', 'fit')],
    'roof insulated above rafters': [('wood', .025), ('pir', 'fit'), ('wood', .02)],
    'green roof': [('clt', .16), ('pir', 'fit'), ('soil', .08)],
    'loft insulation': [('plasterboard', .0125), ('cellulose', 'fit')],
    'concrete ceiling': [('concrete', .19), ('cellulose', 'fit')],
    'concrete slab': [('concrete', .12), ('eps', 'fit')],
    'screed on insulation': [('screed', .065), ('eps', 'fit'), ('concrete', .15)],
    'slab on glass gravel': [('concrete', .2), ('foam_glass_gravel', 'fit')],
    'earth floor': [('compressed_earth', .08), ('foam_glass_gravel', 'fit')],
    'timber floor': [('wood', .025), ('framed_insulation', 'fit')],
    'stud wall': [('plasterboard', .0125), ('mineral_wool', 'fill'), ('plasterboard', .0125)],
    'brick wall': [('clay_plaster', .01), ('brick', 'fill'), ('clay_plaster', .01)],
    'sand-lime wall': [('clay_plaster', .01), ('sand_lime', 'fill'), ('clay_plaster', .01)],
    'concrete wall': [('concrete', 'fill')],
    'clay block wall': [('gypsum_plaster', .01), ('clay_block', 'fill'), ('gypsum_plaster', .01)],
    'adobe wall': [('clay_plaster', .01), ('adobe', 'fill'), ('clay_plaster', .01)],
    'solid timber wall': [('clt', 'fill')],
    'stud wall, clay boards': [('clay_board', .022), ('hemp', 'fill'), ('clay_board', .022)],
    'earth wall': [('rammed_earth', 'fill')],
    'timber joists': [('wood', .025), ('mineral_wool', .1), ('plasterboard', .0125)],
    'concrete floor': [('screed', .05), ('concrete', .18)],
}
# Which of these suit which part of a house, for menus.
FOR = {
    'wall': ['timber frame', 'timber frame, natural', 'solid timber', 'log wall, insulated', 'log wall', 'insulated hollow brick', 'aerated concrete', 'hollow brick and insulation',
             'clay block and insulation', 'cavity wall', 'brick and insulation', 'concrete and insulation', 'insulated concrete forms', 'straw bale', 'hempcrete',
             'rammed earth and insulation', 'adobe and insulation', 'old brick, insulated outside', 'old brick, insulated inside', 'old stone, insulated inside', 'old brick', 'old stone'],
    'roof': ['timber roof', 'boarded roof', 'solid timber roof', 'roof insulated above rafters', 'green roof', 'loft insulation', 'concrete ceiling'],
    'floor': ['concrete slab', 'screed on insulation', 'slab on glass gravel', 'earth floor', 'timber floor'],
    'inner wall': ['stud wall', 'stud wall, clay boards', 'clay block wall', 'brick wall', 'sand-lime wall', 'solid timber wall', 'adobe wall', 'concrete wall', 'earth wall']}
DEFAULT = {'wall': 'timber frame', 'roof': 'timber roof', 'floor': 'concrete slab', 'inner wall': 'stud wall', 'inner floor': 'timber joists', 'door': {'u': 1.0}}
# U-values aimed for when a construction does not say, W/m2K.
LEVELS = dict(basic=dict(wall=.30, roof=.20, floor=.30), good=dict(wall=.18, roof=.13, floor=.18), passive=dict(wall=.12, roof=.09, floor=.12))

RADIANT = 5.13  # W/m2K between ordinary surfaces at room temperature
CONVECTIVE = dict(side=2.5, up=.7, down=5.0)  # a wall, a floor facing up, a ceiling facing down
OUTER = 25.  # W/m2K outside, wind and radiation together
INNER_R = dict(side=.13, up=.17, down=.10)
OUTSIDE, GROUND, SEALED = -1, -2, -3
PLACE = {OUTSIDE: 'outside', GROUND: 'ground', SEALED: 'neighbour'}


def construction(house, name, part, drawn=None):
    """Layers for a named construction as (material, thickness, conductivity, density, specific heat), or a bare resistance."""
    where, seen, entry, u = f'construction {name}', set(), name, None
    while isinstance(entry, str):
        if entry in seen:
            raise HouseError(f'{where}: refers back to itself')
        seen.add(entry)
        entry = house.constructions.get(entry, READY.get(entry))
        if entry is None:
            raise HouseError(f'{where}: not known. Ready-made: {", ".join(READY)}')
        if isinstance(entry, dict) and 'type' in entry:
            u = entry.get('u', u)
            entry = entry['type']
    absorptance = .6
    if isinstance(entry, dict):
        u, absorptance = entry.get('u', u), entry.get('absorptance', .6)
        if 'layers' not in entry:
            return dict(name=name, layers=[], R=max(.01, 1 / u - .17), absorptance=absorptance)
        entry = entry['layers']
    known = MATERIALS | house.materials
    film = INNER_R[dict(roof='down', floor='up').get(part, 'side')]
    fixed = sum(d / known[m][0] for m, d in entry if not isinstance(d, str))
    layers = []
    for m, d in entry:
        if d == 'fit':
            u = u or house.insulation.get(part)
            if u is None:
                raise HouseError(f'{where}: give it a u, since it has a layer to fit')
            d = (1 / u - fixed - film - .04) * known[m][0]
            if d < .005:
                raise HouseError(f'{where}: a U-value of {u} is already passed without its {m}')
        elif d == 'fill':
            d = (drawn or .1) - sum(t for _, t in entry if not isinstance(t, str))
            if d < .005:
                raise HouseError(f'{where}: the drawn wall is too thin for it')
        layers.append((m, d, *known[m]))
    return dict(name=name, layers=layers, R=sum(d / k for _, d, k, _, _ in layers), absorptance=absorptance)


def check(house):
    """Check constructions, materials and the insulation level of a house file."""
    for name, v in house.materials.items():
        if not isinstance(v, (list, tuple)) or len(v) != 3 or any(number(x, f'material {name}') <= 0 for x in v):
            raise HouseError(f'material {name}: give [conductivity, density, specific heat]')
    level = house.insulation
    if isinstance(level, str):
        if level not in LEVELS:
            raise HouseError(f'insulation: choose from {", ".join(LEVELS)}, or give wall, roof and floor U-values')
        house.insulation = dict(LEVELS[level])
    elif isinstance(level, dict) and set(level) <= {'wall', 'roof', 'floor'}:
        house.insulation = LEVELS['good'] | {k: number(v, f'insulation {k}') for k, v in level.items()}
    else:
        raise HouseError('insulation: give a level name, or U-values for wall, roof and floor')
    known = MATERIALS | house.materials
    for name, entry in house.constructions.items():
        where = f'construction {name}'
        if isinstance(entry, str):
            continue
        if not isinstance(entry, dict) or not entry or set(entry) - {'type', 'u', 'layers', 'absorptance'} or not {'type', 'u', 'layers'} & set(entry):
            raise HouseError(f'{where}: give a ready-made name, or an object with type, u, layers or absorptance')
        if 'u' in entry and number(entry['u'], where + ' u') <= 0:
            raise HouseError(f'{where}: u must be positive')
        if not 0 <= number(entry.get('absorptance', .6), where + ' absorptance') <= 1:
            raise HouseError(f'{where}: absorptance runs from 0 to 1')
        for layer in entry.get('layers', []):
            if not isinstance(layer, (list, tuple)) or len(layer) != 2 or layer[0] not in known:
                raise HouseError(f'{where}: each layer is [material, thickness]. Materials: {", ".join(known)}')
            if layer[1] not in ('fit', 'fill') and number(layer[1], where) <= 0:
                raise HouseError(f'{where}: thickness must be positive, or "fit" or "fill"')
    house.constructions = DEFAULT | house.constructions


def zones(house):
    """Volumes of air that mix freely, and the gaps between them.

    Rooms that meet along 2 m or more with no wall between become one volume. A narrower gap passes air like an open door.
    """
    rooms, gaps = house.rooms, []
    owner = list(range(len(rooms)))

    def root(i):
        while owner[i] != i:
            i = owner[i]
        return i
    for i, r in enumerate(rooms):
        for j in range(i):
            if r['zone'] is not None and r['zone'] == rooms[j]['zone']:
                owner[root(i)] = root(j)
    for i, r in enumerate(rooms):
        for a, b in zip(np.array(r['outline'], float), np.roll(np.array(r['outline'], float), -1, 0)):
            length = np.linalg.norm(b - a)
            t = (np.arange(max(1, int(length / .1))) + .5) / max(1, int(length / .1))
            p = a + (b - a) * t[:, None]
            out = np.array([b[1] - a[1], a[0] - b[0]]) / length
            side = 1 if not inside(r['outline'], *(p.mean(0) + out * .01)) else -1
            clear = np.ones(len(p), bool)
            for w in house.walls:
                d = p + out * side * .04 - w.a
                clear &= ~((d @ w.along > -.01) & (d @ w.along < w.length + .01) & (np.abs(d @ w.left) < w.thickness / 2 + .03) & (w.base < r['floor'] + 1))
            beyond = house.room_at(p[:, 0] + out[0] * side * .05, p[:, 1] + out[1] * side * .05, r['floor'] + 1.)
            for j in sorted(set(beyond[clear & (beyond >= 0) & (beyond != i)].tolist())):
                if None not in (r['zone'], rooms[j]['zone']):
                    continue
                width = (clear & (beyond == j)).sum() * length / len(p)
                if width >= 2 and rooms[j]['heated'] == r['heated']:
                    owner[root(i)] = root(j)
                elif width >= .3 and j > i:
                    gaps.append((i, j, width, min(house.roof_height(*p.mean(0), r['floor']) - r['floor'] if q['open_to_roof'] else q['height'] for q in (r, rooms[j]))))
    groups = {}
    for i in range(len(rooms)):
        groups.setdefault(root(i), []).append(i)
    out = []
    for members in groups.values():
        own = [rooms[i] for i in members]
        if len({r['heated'] for r in own}) > 1:
            raise HouseError(f'zone {own[0]["zone"]}: rooms in one zone must all be heated or all unheated')
        main = max(own, key=lambda r: r['area'])
        out.append(dict(name=main['zone'] or main['id'], rooms=members, heated=main['heated'], cooled=main['heated'] and main['cooled'],
                        floor_m2=sum(r['area'] for r in own), volume_m3=0., heat_to=main['heat_to']))
    names = [z['name'] for z in out]
    if len(set(names)) < len(names):
        raise HouseError('zone names must differ from the names of rooms outside the zone')
    return out, gaps


def envelope(house):
    """Every surface that holds or passes heat, with its construction, and every opening that air can use."""
    groups, gaps = zones(house)
    zone_of = np.full(len(house.rooms) + 1, -1)
    for i, z in enumerate(groups):
        zone_of[z['rooms']] = i
    parts, notes = {}, []

    def add(part, name, area, a, b, normal=None, open_sky=True, drawn=None, faces=('side', 'side'), glazing=None):
        if area < .005:
            return
        key = (part, name, a, b, None if normal is None else tuple(np.round(normal, 3)), open_sky, None if drawn is None else round(drawn, 4), faces, glazing)
        parts[key] = parts.get(key, 0) + area

    for w in house.walls:
        among = sum(area for pair, area in w.faces.items() if min(pair) >= 0)
        inner = among > sum(w.faces.values()) / 2
        for (left, right), area in w.faces.items():
            a, b = int(zone_of[left]), int(zone_of[right])
            if a < 0 and b < 0:
                continue
            normal = -w.left
            if a < 0:
                a, b, normal = b, a, w.left
            if b >= 0:
                add('inner wall', w.construction or 'inner wall', area, a, b, drawn=w.thickness)
            elif inner:
                # The odd end of an inner wall that faces a loft or the outside is taken to be insulated like the rest.
                add('wall', 'wall', area, a, SEALED if w.party else OUTSIDE, np.append(normal, 0.))
            else:
                add('wall', w.construction or 'wall', area, a, SEALED if w.party else OUTSIDE, np.append(normal, 0.), drawn=w.thickness)
        for o in w.openings:
            a, b = (int(zone_of[i]) for i in o.sides)
            if o.kind == 'open' or a < 0 and b < 0:
                continue
            if a < 0:
                a, b = b, a
            add('window' if o.kind == 'window' else 'door', 'door' if o.kind == 'door' else o.glazing, o.area, a, b, o.normal if b < 0 else None,
                glazing=o.glazing if o.kind == 'window' else None)

    for i, r in enumerate(house.rooms):
        a = int(zone_of[i])
        p = np.array(r['outline'], float)
        n = max(8, math.ceil(max(np.ptp(p, 0)) / .1))
        x, y = np.meshgrid(*(lo + (np.arange(n) + .5) * (hi - lo) / n for lo, hi in zip(p.min(0), p.max(0))))
        mask = inside(p, x, y)
        x, y = x[mask], y[mask]
        cell = r['area'] / len(x)
        above, index = house.roof_over(x, y, r['floor'])
        if r['open_to_roof']:
            if (index < 0).any():
                raise HouseError(f'room {r["id"]}: open to the roof but parts have no roof surface above')
            groups[a]['volume_m3'] += r['area'] * float((above - r['floor']).mean())
            for k in np.unique(index):
                normal = house.surfaces[k]['normal'] * np.sign(house.surfaces[k]['normal'][2])
                add('roof', r['roof_construction'] or 'roof', (index == k).sum() * cell / normal[2], a, OUTSIDE, normal, faces=('down', 'side'))
        else:
            groups[a]['volume_m3'] += r['area'] * r['height']
            top = r['floor'] + r['height']
            over = house.room_at(x, y, top + .5)
            bare = over < 0
            # A ceiling below a separate roof sees the loft, not the sky.
            loft = bare & (index >= 0) & (above > top + .5)
            for own, sky in ((loft, False), (bare & ~loft, True)):
                add('roof', r['roof_construction'] or 'roof', own.sum() * cell, a, OUTSIDE, np.array([0., 0, 1]), sky, faces=('down', 'side'))
        if r['floor'] <= house.site['ground_level'] + .6:
            add('floor', r['floor_construction'] or 'floor', r['area'], a, GROUND, faces=('up', 'side'))
            continue
        under = zone_of[house.room_at(x, y, r['floor'] - .5)]
        for b in np.unique(under):
            area = (under == b).sum() * cell
            if b >= 0:
                add('inner floor', r['floor_construction'] or 'inner floor', area, a, int(b), faces=('up', 'down'))
            else:
                add('floor', r['floor_construction'] or 'floor', area, a, OUTSIDE, np.array([0., 0, -1]), False, faces=('up', 'side'))

    surfaces = []
    for (part, name, a, b, normal, sky, drawn, faces, glazing), area in parts.items():
        if part == 'window':
            made = dict(name=name, layers=[], R=max(.01, 1 / house.glazing[glazing]['u'] - .17), absorptance=0)
        else:
            made = construction(house, name, part, drawn)
            thick = sum(d for _, d, *_ in made['layers'])
            if part == 'wall' and thick and drawn and abs(thick - drawn) > .06:
                notes.append(f'{name}: layers add up to {1000 * thick:.0f} mm, drawn as {1000 * drawn:.0f} mm')
        u = 1 / (made['R'] + INNER_R[faces[0]] + (.04 if b < 0 else INNER_R[faces[1]]))
        surfaces.append(dict(made, part=part, area=float(area), a=a, b=b, normal=normal, sky=sky, faces=faces, U=u))
    links, vents = [], [[] for _ in groups]
    for i, j, width, height in gaps:
        a, b = int(zone_of[i]), int(zone_of[j])
        if a != b:
            links.append(dict(id=f'gap {house.rooms[i]["id"]} to {house.rooms[j]["id"]}', a=a, b=b, width=width, height=float(height)))
    for o in house.openings:
        a, b = (int(zone_of[i]) for i in o.sides)
        share = o.opens
        if a >= 0 and b >= 0 and a != b:
            if share is None:
                share = dict(open=1., door=.5 if groups[a]['heated'] == groups[b]['heated'] else 0., window=0.)[o.kind]
            if share:
                height = max(z for _, z in o.outline) - min(z for _, z in o.outline)
                links.append(dict(id=o.id, a=a, b=b, width=o.area / height * share, height=height))
        elif (a >= 0) != (b >= 0):
            if share is None:
                share = dict(open=1., door=0., window=.1)[o.kind]
            if share:
                z = [p[1] for p in o.outline]
                vents[max(a, b)].append(dict(id=o.id, area=o.area * share, height=max(z) - min(z), middle=float(np.mean(z)), normal=o.normal))
    return dict(zones=groups, surfaces=surfaces, links=links, vents=vents, notes=sorted(set(notes)))

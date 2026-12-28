"""The house as an IFC 4 file, which BIM programs such as Revit, ArchiCAD, BlenderBIM and FreeCAD open as walls, windows and rooms.

Metres. Written straight from the house file, with no other library. The place of the house is left out on purpose: only the
direction of north is given. Structure is not claimed anywhere, since nobody has sized it.
"""
import math
import uuid
from datetime import datetime, timezone

import numpy as np

from .drawing import corners, tags
from .fabric import INNER_R, construction
from .house import chord, inside, polygon_area
from .model import buildings, colour, finish, joints, levels, make_up, name_point

NAMESPACE = uuid.UUID('5a0c1c1e-6f1b-4b8e-9d57-9a3c0e2f7a41')
LETTERS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$'
SANITARY = dict(toilet='TOILETPAN', bath='BATH', basin='WASHHANDBASIN', shower='SHOWER')


class Ref(str):
    """The number of a line in the file."""


class Word(str):
    """One of the fixed words of the standard, or a value with its type."""


def text(value):
    """Letters outside plain ASCII are written as codes, as the standard asks."""
    out = ''
    for c in str(value):
        if c in "'\\":
            out += c * 2
        elif 31 < ord(c) < 127:
            out += c
        elif ord(c) < 65536:
            out += f'\\X2\\{ord(c):04X}\\X0\\'
        else:
            out += f'\\X4\\{ord(c):08X}\\X0\\'
    return f"'{out}'"


def value(v):
    if v is None:
        return '$'
    if isinstance(v, (Ref, Word)):
        return str(v)
    if isinstance(v, (bool, np.bool_)):
        return '.T.' if v else '.F.'
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        s = f'{v:.6f}'.rstrip('0')
        return '0.' if s in ('-0.', '0.') else s
    if isinstance(v, str):
        return text(v)
    return '(' + ','.join(value(i) for i in v) + ')'


def number_of(*what):
    """An identity that stays the same each time the file is written, so that a later file can be compared with an earlier one."""
    n, out = uuid.uuid5(NAMESPACE, '/'.join(map(str, what))).int, ''
    for _ in range(22):
        n, k = divmod(n, 64)
        out = LETTERS[k] + out
    return out


class Writer:
    def __init__(self, house):
        self.house, self.lines, self.kept = house, [], {}

    def add(self, kind, *args):
        self.lines.append(f'#{len(self.lines) + 1}={kind.upper()}({",".join(value(a) for a in args)});')
        return Ref(f'#{len(self.lines)}')

    def once(self, kind, *args):
        """Points, directions and materials that many parts share are written a single time."""
        key = (kind, value(args))
        if key not in self.kept:
            self.kept[key] = self.add(kind, *args)
        return self.kept[key]

    def point(self, *p):
        return self.once('IfcCartesianPoint', [float(v) for v in p])

    def direction(self, *p):
        return self.once('IfcDirection', [float(v) for v in p])

    def axes(self, origin, z=(0, 0, 1), x=(1, 0, 0)):
        return self.add('IfcAxis2Placement3D', self.point(*origin), self.direction(*z), self.direction(*x))

    def place(self, parent, origin=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0)):
        return self.add('IfcLocalPlacement', parent, self.axes(origin, z, x))

    def ring(self, points):
        ids = [self.point(*p) for p in points]
        return self.add('IfcPolyline', [*ids, ids[0]])

    def profile(self, outline, holes=()):
        def turned(p, way):
            return p if (polygon_area(p) > 0) == way else p[::-1]
        ring = self.ring(turned(list(outline), True))
        if holes:
            return self.add('IfcArbitraryProfileDefWithVoids', Word('.AREA.'), None, ring, [self.ring(turned(list(h), False)) for h in holes])
        return self.add('IfcArbitraryClosedProfileDef', Word('.AREA.'), None, ring)

    def solid(self, outline, depth, origin=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0), along=(0, 0, 1), holes=(), look=None):
        body = self.add('IfcExtrudedAreaSolid', self.profile(outline, holes), self.axes(origin, z, x), self.direction(*along), float(depth))
        if look:
            self.paint(body, *look)
        return body

    def upright(self, outline, thickness, middle=0., holes=(), look=None):
        """A flat outline given along a wall and upwards, made as thick as asked for around a line parallel to the wall."""
        return self.solid(outline, thickness, (0, middle + thickness / 2, 0), (0, -1, 0), (1, 0, 0), holes=holes, look=look)

    def paint(self, body, hexed, clear=0.):
        key = ('look', hexed, clear)
        if key not in self.kept:
            rgb = self.add('IfcColourRgb', None, *(int(hexed[i:i + 2], 16) / 255 for i in (1, 3, 5)))
            shade = self.add('IfcSurfaceStyleShading', rgb, clear)
            self.kept[key] = self.add('IfcSurfaceStyle', None, Word('.BOTH.'), [shade])
        self.add('IfcStyledItem', body, [self.kept[key]], None)

    def shape(self, bodies, kind='SweptSolid'):
        return self.add('IfcProductDefinitionShape', None, None, [self.add('IfcShapeRepresentation', self.body, 'Body', kind, bodies)])

    def product(self, kind, name, *more, place, shape, key=None, about=None, sort=None):
        """A part of the building. What comes after its shape differs for each kind."""
        return self.add(kind, number_of(self.house.name, kind, key or name), None, name, about, sort, place, shape, *more)

    def relate(self, kind, *args, key):
        return self.add(kind, number_of(self.house.name, kind, key), None, None, None, *args)

    def properties(self, owner, name, key, **rows):
        """A set of properties. Those without a value are left out, so that nothing unknown looks known."""
        made = [self.add('IfcPropertySingleValue', k, None, Word(f'{kind}({value(v)})'), None) for k, (kind, v) in rows.items() if v is not None]
        if made:
            self.relate('IfcRelDefinesByProperties', [owner], self.add('IfcPropertySet', number_of(self.house.name, name, key), None, name, None, made), key=f'{name}/{key}')

    def amounts(self, owner, name, key, **rows):
        kinds = dict(Length=('IfcQuantityLength',), Area=('IfcQuantityArea',), Volume=('IfcQuantityVolume',))
        made = [self.add(kinds[kind][0], k, None, None, float(v), None) for k, (kind, v) in rows.items() if v is not None]
        self.relate('IfcRelDefinesByProperties', [owner], self.add('IfcElementQuantity', number_of(self.house.name, name, key), None, name, None, 'Measured from the house file', made), key=f'{name}/{key}')

    def material(self, name, known=None):
        key = ('material', name)
        if key not in self.kept:
            m = self.kept[key] = self.add('IfcMaterial', name.replace('_', ' '), None, None)
            if known:
                k, density, heat = known
                for title, rows in (('Pset_MaterialThermal', (('ThermalConductivity', 'IfcThermalConductivityMeasure', k), ('SpecificHeatCapacity', 'IfcSpecificHeatCapacityMeasure', heat))),
                                    ('Pset_MaterialCommon', (('MassDensity', 'IfcMassDensityMeasure', density),))):
                    self.add('IfcMaterialProperties', title, None, [self.add('IfcPropertySingleValue', p, None, Word(f'{t}({value(float(v))})'), None) for p, t, v in rows], m)
        return self.kept[key]

    def layers(self, name, rows):
        """A build-up as (material, thickness, what is known of it), kept once for all the parts that use it."""
        key = ('layers', name, value([[m, float(d)] for m, d, _ in rows]))
        if key not in self.kept:
            self.kept[key] = self.add('IfcMaterialLayerSet', [self.add('IfcMaterialLayer', self.material(m, known), float(d), None, m.replace('_', ' '), None, None, None) for m, d, known in rows], name, None)
        return self.kept[key]


def strip(outline, a, b):
    """The part of an outline that curves outwards between two places along the wall."""
    left, right = chord(outline, a + 1e-9), chord(outline, b - 1e-9)
    ring = [(a, left[0]), *[p for p in outline if a + 1e-6 < p[0] < b - 1e-6 and p[1] < sum(chord(outline, p[0])) / 2 + 1e-9], (b, right[0]),
            (b, right[1]), *[p for p in reversed(sorted(outline)) if a + 1e-6 < p[0] < b - 1e-6 and p[1] > sum(chord(outline, p[0])) / 2 + 1e-9], (a, left[1])]
    return [p for i, p in enumerate(ring) if math.dist(p, ring[i - 1]) > 1e-6]


def tidy(points):
    """An outline without repeated corners and without corners in the middle of a straight line."""
    p = [tuple(map(float, q)) for q in points]
    p = [q for i, q in enumerate(p) if math.dist(q, p[i - 1]) > 1e-5]
    bend = lambda a, b, c: abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    return [q for i, q in enumerate(p) if bend(p[i - 1], q, p[(i + 1) % len(p)]) > 1e-7]


def butted(house):
    """Where walls meet at a right angle, one runs through and the other stops at its face, so that no corner is counted twice.

    Returns the ends that move, as {(wall, end): place along the wall}, and the pairs that this settles.
    """
    ends, moved, settled = {}, {}, set()
    walls = {w.id: w for w in house.walls}
    for (name, end), (at, _) in corners(house).items():
        spot = walls[name].point(at, 0)[:2]
        ends.setdefault((round(spot[0], 3), round(spot[1], 3), round(walls[name].base, 1)), []).append((name, end, float(at)))
    for own in ends.values():
        if len(own) != 2:
            continue
        # The taller one runs through, so that the other never stands free above it.
        (a, i, s), (b, j, t) = sorted(own, key=lambda q: (-float(walls[q[0]].height(walls[q[0]].length if q[1] else 0)), q[0]))
        v, w = walls[a], walls[b]
        if abs(v.along @ w.along) > 1e-3:
            continue
        moved[a, i] = s + (w.thickness if i else -w.thickness) / 2
        moved[b, j] = t + (-v.thickness if j else v.thickness) / 2
        settled.add(frozenset((a, b)))
    return moved, settled


def ifc(house, when=None):
    """The IFC text."""
    f, names = Writer(house), tags(house)
    floors = levels(house)
    own = set(buildings(house)[0])
    bearing = math.radians(house.site['bearing'])
    context = f.add('IfcGeometricRepresentationContext', None, 'Model', 3, 1e-5, f.axes((0, 0, 0)), f.add('IfcDirection', [-math.sin(bearing), math.cos(bearing)]))
    f.body = f.add('IfcGeometricRepresentationSubContext', 'Body', 'Model', Word('*'), Word('*'), Word('*'), Word('*'), context, None, Word('.MODEL_VIEW.'), None)
    si = lambda kind, name, more=None: f.add('IfcSIUnit', Word('*'), Word(f'.{kind}.'), Word(f'.{more}.') if more else None, Word(f'.{name}.'))
    metre, kilo, kelvin, second = si('LENGTHUNIT', 'METRE'), si('MASSUNIT', 'GRAM', 'KILO'), si('THERMODYNAMICTEMPERATUREUNIT', 'KELVIN'), si('TIMEUNIT', 'SECOND')
    watt, joule = si('POWERUNIT', 'WATT'), si('ENERGYUNIT', 'JOULE')
    derived = lambda kind, *parts: f.add('IfcDerivedUnit', [f.add('IfcDerivedUnitElement', u, n) for u, n in parts], Word(f'.{kind}.'), None)
    units = f.add('IfcUnitAssignment', [metre, si('AREAUNIT', 'SQUARE_METRE'), si('VOLUMEUNIT', 'CUBIC_METRE'), si('PLANEANGLEUNIT', 'RADIAN'), kilo, kelvin, second, watt, joule,
                                        derived('THERMALTRANSMITTANCEUNIT', (watt, 1), (metre, -2), (kelvin, -1)), derived('THERMALCONDUCTANCEUNIT', (watt, 1), (metre, -1), (kelvin, -1)),
                                        derived('SPECIFICHEATCAPACITYUNIT', (joule, 1), (kilo, -1), (kelvin, -1)), derived('MASSDENSITYUNIT', (kilo, 1), (metre, -3))])
    project = f.add('IfcProject', number_of(house.name, 'project'), None, house.name, 'Concept study, not for construction. Structure, fire safety and foundations are not designed.', None, None, None, [context], units)
    world = f.place(None)
    ground = float(house.site['ground_level'])
    site = f.add('IfcSite', number_of(house.name, 'site'), None, 'Site', 'The place is left out. North is given by the model.', None, world, None, None, Word('.ELEMENT.'), None, None, None, None, None)
    building = f.add('IfcBuilding', number_of(house.name, 'building'), None, house.name, None, None, world, None, None, Word('.ELEMENT.'), None, None, None)
    f.relate('IfcRelAggregates', project, [site], key='project')
    f.relate('IfcRelAggregates', site, [building], key='site')
    storeys = []
    for i, (z, _) in enumerate(floors):
        place = f.place(world, (0, 0, z))
        storeys.append((float(z), place, f.add('IfcBuildingStorey', number_of(house.name, 'storey', i), None, f'Level {i}' if i else 'Ground floor', None, None, place, None, None, Word('.ELEMENT.'), float(z)), []))
    f.relate('IfcRelAggregates', building, [s[2] for s in storeys], key='building')

    def on(z):
        """The storey a height belongs to."""
        return max((s for s in storeys if s[0] <= z + .6), key=lambda s: s[0], default=storeys[0])
    paint = lambda name, clear=0.: (colour(house, name), clear)

    # Walls, each cut by its openings and filled by its windows and doors.
    walls = {}
    wedges = {}
    moved, settled = butted(house)
    for v, w, p, base, top in joints(house):
        if frozenset((v.id, w.id)) not in settled:
            wedges.setdefault(v.id, []).append((p, base, top))
    for w in house.walls:
        rows, out = make_up(house, w)
        made = construction(house, w.construction or ('wall' if out else 'inner wall'), 'wall' if out else 'inner wall', w.thickness)
        known = {m: rest for m, _, *rest in made['layers']}
        foot = min(z for q in w.solids for _, z in q)
        storey = on(w.base)
        # The wall's own axes: X along it, Y to its left, Z up from its foot.
        place = f.place(storey[1], (*w.a, foot - storey[0]), x=(*w.along, 0))
        look = paint(rows[-1][0] if out else w.material)
        start, stop = moved.get((w.id, 0), 0.), moved.get((w.id, 1), w.length)
        top = [(start, float(w.height(start))), *[(u, float(h)) for u, h in w.profile if start + 1e-6 < u < stop - 1e-6], (stop, float(w.height(stop)))]
        bodies = [f.upright(tidy([(start, 0.), (stop, 0.), *((u, h - foot) for u, h in reversed(top))]), w.thickness, look=look)]
        for p, base, top in wedges.get(w.id, []):
            flat = [((q - w.a) @ w.along, (q - w.a) @ w.left) for q in np.array(p, float)]
            if top > base and abs(polygon_area(flat)) > 1e-5:
                bodies.append(f.solid(flat, top - min(base, foot), (0, 0, min(base, foot) - foot), look=look))
        wall = walls[w.id] = f.product('IfcWall', w.id, None, Word('.NOTDEFINED.' if out else '.PARTITIONING.'), place=place, shape=f.shape(bodies))
        storey[3].append(wall)
        layers = f.layers(made['name'], [(m, share * w.thickness, known.get(m)) for m, share in rows])
        f.relate('IfcRelAssociatesMaterial', [wall], f.add('IfcMaterialLayerSetUsage', layers, Word('.AXIS2.'), Word('.NEGATIVE.' if out < 0 else '.POSITIVE.'), w.thickness / 2 if out < 0 else -w.thickness / 2, None), key=w.id)
        f.properties(wall, 'Pset_WallCommon', w.id, Reference=('IfcIdentifier', made['name']), IsExternal=('IfcBoolean', bool(out)), ThermalTransmittance=('IfcThermalTransmittanceMeasure', round(1 / (made['R'] + .17), 3) if out else None))
        side = sum((b[0] - a[0]) * (a[1] + b[1] - 2 * foot) / 2 for a, b in zip(top, top[1:]))
        clear = side - sum(o.area for o in w.openings)
        f.amounts(wall, 'Qto_WallBaseQuantities', w.id, Length=('Length', stop - start), Width=('Length', w.thickness), GrossSideArea=('Area', side), NetSideArea=('Area', clear), NetVolume=('Volume', clear * w.thickness))
        for o in w.openings:
            low = min(z for _, z in o.outline)
            flat = lambda pts: [(u - o.left, z - low) for u, z in pts]
            spot = f.place(place, (o.left, 0, low - foot))
            void = f.product('IfcOpeningElement', f'{o.id} opening', None, Word('.OPENING.'), place=spot, shape=f.shape([f.upright(flat(o.outline), w.thickness + .1)]))
            f.relate('IfcRelVoidsElement', wall, void, key=o.id)
            if o.kind == 'open':
                continue
            high = max(z for _, z in o.outline) - low
            tag, number = names.get(o.id), names.get(o.id, o.id)
            if o.kind == 'window':
                panes = [strip(o.inner, a, b) for a, b in o.panes]
                bodies = [f.upright(flat(o.outline), o.frame_depth, holes=[flat(p) for p in panes], look=paint(o.material))] + [f.upright(flat(p), .03, look=('#bcd6da', .65)) for p in panes]
                part = f.product('IfcWindow', o.id, tag, high, o.right - o.left, Word('.WINDOW.'), Word('.NOTDEFINED.'), None, place=f.place(spot), shape=f.shape(bodies), about=f'{number}, {o.glazing} glazing')
                glass = house.glazing[o.glazing]
                f.properties(part, 'Pset_WindowCommon', o.id, Reference=('IfcIdentifier', number), IsExternal=('IfcBoolean', bool(o.exterior)), ThermalTransmittance=('IfcThermalTransmittanceMeasure', float(glass['u'])))
                f.amounts(part, 'Qto_WindowBaseQuantities', o.id, Width=('Length', o.right - o.left), Height=('Length', high), Area=('Area', o.area))
            else:
                part = f.product('IfcDoor', o.id, tag, high, o.right - o.left, Word('.DOOR.'), Word('.NOTDEFINED.'), None, place=f.place(spot), shape=f.shape([f.upright(flat(o.outline), .05, look=paint('door' if o.exterior else o.material))]), about=number)
                f.properties(part, 'Pset_DoorCommon', o.id, Reference=('IfcIdentifier', number), IsExternal=('IfcBoolean', bool(o.exterior)))
                f.amounts(part, 'Qto_DoorBaseQuantities', o.id, Width=('Length', o.right - o.left), Height=('Length', high), Area=('Area', o.area))
            f.relate('IfcRelFillsElement', void, part, key=o.id)
            on(w.base)[3].append(part)
    # Which walls meet, for programs that tidy corners by themselves.
    for i, v in enumerate(house.walls):
        for w in house.walls[:i]:
            for p, a in ((v.a, '.ATSTART.'), (v.b, '.ATEND.')):
                for q, b in ((w.a, '.ATSTART.'), (w.b, '.ATEND.')):
                    if np.linalg.norm(p - q) < .02 and max(v.base, w.base) < min(max(z for _, z in v.profile), max(z for _, z in w.profile)):
                        f.relate('IfcRelConnectsPathElements', None, walls[v.id], walls[w.id], [], [], Word(b), Word(a), key=f'{v.id}{a}{w.id}{b}')

    # Rooms, with a floor under each.
    rooms = {s[2]: [] for s in storeys}
    for i, r in enumerate(house.rooms):
        z, storey = float(r['floor']), on(r['floor'])
        ring = tidy(r['outline'])
        if polygon_area(ring) < 0:
            ring.reverse()
        place = f.place(storey[1], (0, 0, z - storey[0]))
        bodies, kind, tall = None, 'SweptSolid', r['height']
        if r['open_to_roof'] or not tall:
            p = np.array(ring)
            x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a, b, 30)[1:-1] for a, b in zip(p.min(0), p.max(0)))))
            keep = inside(ring, x, y)
            above, which = house.roof_over(x[keep], y[keep], z)
            tall = float(above[np.isfinite(above)].min() - z) if np.isfinite(above).any() else 2.5
            if len(set(which.tolist())) == 1 and np.isfinite(above).all():
                # One roof over the whole room, so its sloping top can be exact.
                s = house.surfaces[int(which[0])]
                n, q = s['normal'], s['points'][0]
                top = [q[2] - ((u - q[0]) * n[0] + (v - q[1]) * n[1]) / n[2] - z for u, v in ring]
                a, b = [(*c, 0.) for c in ring], [(*c, h) for c, h in zip(ring, top)]
                sides = [[a[j - 1], a[j], b[j], b[j - 1]] for j in range(len(ring))]
                faces = [f.add('IfcFace', [f.add('IfcFaceOuterBound', f.add('IfcPolyLoop', [f.point(*c) for c in face]), True)]) for face in [a[::-1], b, *sides]]
                bodies, kind = [f.add('IfcFacetedBrep', f.add('IfcClosedShell', faces))], 'Brep'
                tall = None
        shape = f.shape(bodies or [f.solid(ring, tall)], kind)
        space = f.product('IfcSpace', r['id'], r['id'], Word('.ELEMENT.'), Word('.INTERNAL.' if i in own else '.NOTDEFINED.'), None, place=place, shape=shape, key=f'{i}/{r["id"]}')
        rooms[storey[2]].append(space)
        f.properties(space, 'Pset_SpaceCommon', i, Reference=('IfcIdentifier', r['id']), IsExternal=('IfcBoolean', False))
        f.properties(space, 'Pset_SpaceCoveringRequirements', i, FloorCovering=('IfcLabel', finish(house, r)))
        f.amounts(space, 'Qto_SpaceBaseQuantities', i, NetFloorArea=('Area', r['area']), FinishCeilingHeight=('Length', tall if not r['open_to_roof'] else None))
        made = construction(house, r['floor_construction'] or 'floor', 'floor')
        deep = sum(d for _, d, *_ in made['layers'])
        if deep:
            lowest = z <= floors[0][0] + .6
            slab = f.product('IfcSlab', f'{r["id"]} floor', None, Word('.BASESLAB.' if lowest else '.FLOOR.'), place=f.place(storey[1], (0, 0, z - storey[0])), shape=f.shape([f.solid(ring, deep, (0, 0, -deep), look=paint(made['layers'][0][0]))]), key=f'{i}/{r["id"]}')
            storey[3].append(slab)
            f.relate('IfcRelAssociatesMaterial', [slab], f.layers(made['name'], [(m, d, rest) for m, d, *rest in made['layers']]), key=f'floor {i}')
            f.properties(slab, 'Pset_SlabCommon', i, Reference=('IfcIdentifier', made['name']), IsExternal=('IfcBoolean', lowest))
            f.amounts(slab, 'Qto_SlabBaseQuantities', i, NetArea=('Area', r['area']), Width=('Length', deep), NetVolume=('Volume', r['area'] * deep))
    for storey, spaces in rooms.items():
        if spaces:
            f.relate('IfcRelAggregates', storey, spaces, key=f'rooms {storey}')

    # Roof planes, each as thick as its layers, and terraces.
    from .model import roof_layers
    planes = []
    for s in house.surfaces:
        p, n = np.array(s['points'], float), np.array(s['normal'], float)
        n = n * np.sign(n[2] or 1)
        x = p[1] - p[0]
        x = x / np.linalg.norm(x)
        y = np.cross(n, x)
        ring = tidy([((q - p[0]) @ x, (q - p[0]) @ y) for q in p])
        up = (float(x[2]), float(y[2]), float(n[2]))
        storey = storeys[-1] if s['roof'] else on(p[:, 2].min())
        place = f.place(storey[1], (*p[0][:2], p[0][2] - storey[0]), tuple(n), tuple(x))
        if s['roof']:
            rows = roof_layers(house, s)
            tall, lean = sum(d for _, d in rows), abs(n[2])
            slab = f.product('IfcSlab', s['id'], None, Word('.ROOF.'), place=place, shape=f.shape([f.solid(ring, tall, along=up, look=paint('roof'))]))
            planes.append(slab)
            rooms_under = construction(house, 'roof', 'roof')
            known = {m: rest for m, _, *rest in rooms_under['layers']}
            f.relate('IfcRelAssociatesMaterial', [slab], f.layers(s['id'], [(m, d * lean, known.get(m)) for m, d in rows]), key=f'roof {s["id"]}')
            f.properties(slab, 'Pset_SlabCommon', f'roof {s["id"]}', Reference=('IfcIdentifier', 'roof'), IsExternal=('IfcBoolean', True), PitchAngle=('IfcPlaneAngleMeasure', math.acos(min(1, lean))))
            f.amounts(slab, 'Qto_SlabBaseQuantities', f'roof {s["id"]}', NetArea=('Area', abs(polygon_area(ring))), Width=('Length', tall * lean), NetVolume=('Volume', abs(polygon_area(ring)) * tall * lean))
        else:
            deep = .06
            slab = f.product('IfcSlab', s['id'], None, Word('.USERDEFINED.'), place=place, shape=f.shape([f.solid(ring, deep, tuple(-deep * v for v in up), along=up, look=paint(s['material']))]), sort='Paving')
            storey[3].append(slab)
    if planes:
        roof = f.product('IfcRoof', 'Roof', None, Word('.NOTDEFINED.'), place=f.place(storeys[-1][1]), shape=None)
        storeys[-1][3].append(roof)
        f.relate('IfcRelAggregates', roof, planes, key='roof')

    # Furniture as plain boxes, to show that things fit. Neighbouring buildings stay out.
    for b in house.boxes:
        low, high = np.array(b['min'], float), np.array(b['max'], float)
        storey = on(low[2])
        size = high - low
        shape = f.shape([f.solid([(0, 0), (size[0], 0), (size[0], size[1]), (0, size[1])], size[2], look=paint(b['material']))])
        place = f.place(storey[1], (*low[:2], low[2] - storey[0]))
        kind = SANITARY.get(b['kind'])
        thing = f.product('IfcSanitaryTerminal', b['id'], None, Word(f'.{kind}.'), place=place, shape=shape) if kind else f.product('IfcFurniture', b['id'], None, Word('.NOTDEFINED.'), place=place, shape=shape)
        storey[3].append(thing)
    for z, _, storey, parts in storeys:
        if parts:
            f.relate('IfcRelContainedInSpatialStructure', parts, storey, key=f'parts {z}')
    stamp = (when or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%S')
    head = ['ISO-10303-21;', 'HEADER;', "FILE_DESCRIPTION(('ViewDefinition [ReferenceView_V1.2]'),'2;1');", f"FILE_NAME({text(house.name + '.ifc')},'{stamp}',(''),(''),'Chat to 3D House Plan','Chat to 3D House Plan','');", "FILE_SCHEMA(('IFC4'));", 'ENDSEC;', 'DATA;']
    return '\n'.join([*head, *f.lines, 'ENDSEC;', 'END-ISO-10303-21;', ''])

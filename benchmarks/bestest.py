"""Run the BESTEST cases of ANSI/ASHRAE Standard 140-2001 through the whole library, glass and sun included.

    python3 benchmarks/bestest.py path/to/drycold.epw

The weather file ships with EnergyPlus. Ranges are those of the reference programs (ESP-r, BLAST, DOE-2, SRES/SUN, S3PAS,
TRNSYS, TASE) as tabulated in "EnergyPlus Testing with ANSI/ASHRAE Standard 140-2001", Lawrence Berkeley National Laboratory, 2004.
"""
import argparse
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from greenfield.heat import Network, by_zone, is_night, simulate  # noqa: E402
from greenfield.house import House  # noqa: E402
from greenfield.light import Tracer, solve  # noqa: E402
from greenfield.weather import read  # noqa: E402

# Lowest and highest reference result: heating MWh, cooling MWh, peak heating kW, peak cooling kW.
LOADS = {
    '600': ((4.296, 5.709), (6.137, 8.448), (3.437, 4.354), (5.965, 7.188)), '610': ((4.355, 5.786), (3.915, 6.139), (3.437, 4.354), (5.669, 6.673)),
    '620': ((4.613, 5.944), (3.417, 5.482), (3.591, 4.379), (3.634, 5.096)), '630': ((5.050, 6.469), (2.129, 3.701), (3.592, 4.280), (3.072, 4.116)),
    '640': ((2.751, 3.803), (5.952, 8.097), (5.232, 6.954), (5.884, 7.126)), '900': ((1.170, 2.041), (2.132, 3.669), (2.850, 3.797), (2.888, 3.932)),
    '910': ((1.512, 2.282), (.821, 1.883), (2.858, 3.801), (1.896, 3.277)), '920': ((3.261, 4.300), (1.840, 3.313), (3.308, 4.061), (2.385, 3.505)),
    '930': ((4.143, 5.335), (1.039, 2.238), (3.355, 4.064), (1.873, 3.080)), '940': ((.793, 1.411), (2.079, 3.546), (3.980, 6.428), (2.888, 3.932)),
    '960': ((2.144, 3.373), (.4113, .895), (2.410, 2.863), (.953, 1.422))}
# Free-running temperature: highest, lowest, average.
FREE = {'600FF': ((64.9, 75.1), (-18.8, -15.6), (24.2, 27.4)), '900FF': ((41.8, 46.4), (-6.4, -1.6), (24.5, 27.5)), '650FF': ((63.2, 73.5), (-23.0, -21.0), (18.0, 20.8)),
        '950FF': ((35.5, 38.5), (-20.2, -17.8), (14.0, 15.3)), '960 sun space': ((48.9, 55.34), (-2.8, 6.0), (26.4, 30.5))}
MATERIALS = dict(board=[.16, 950, 840], quilt=[.04, 12, 840], siding=[.14, 530, 900], timber=[.14, 650, 1200], underlay=[.04, 1, 1],
                 block=[.51, 1400, 1000], foam=[.04, 10, 1400], slab=[1.13, 1400, 1000], partition=[.51, 1400, 1000])
ROOF = {'layers': [['board', .01], ['quilt', .1118], ['siding', .019]]}
LIGHT = dict(wall={'layers': [['board', .012], ['quilt', .066], ['siding', .009]]}, roof=ROOF, floor={'layers': [['timber', .025], ['underlay', 1.003]]})
HEAVY = dict(wall={'layers': [['block', .1], ['foam', .0615], ['siding', .009]]}, roof=ROOF, floor={'layers': [['slab', .08], ['underlay', 1.007]]})


def box(name, folder, weather):
    heavy, kind, t = name[0] == '9', name[1:3], .02
    # Outside faces sit on the plan outline plus a thin wall, 8 m wide and 6 m deep.
    south, north = -t / 2, 6 + t / 2
    glass = dict(kind='window', width=3, sill=.2, head=2.2, frame=0, frame_depth=.001, opens=0)
    walls = {'S': [[-t, south], [8 + t, south]], 'E': [[8 + t / 2, -t], [8 + t / 2, 6 + t]], 'N': [[8 + t, north], [-t, north]], 'W': [[-t / 2, 6 + t], [-t / 2, -t]]}
    walls = {k: {'id': k, 'from': a, 'to': b, 'thickness': t, 'top': 2.7, 'openings': []} for k, (a, b) in walls.items()}
    if kind in ('20', '30'):
        for k in 'EW':
            walls[k]['openings'] = [dict(glass, id=f'Glass {k}', at=3 + t)]
    else:
        walls['S']['openings'] = [dict(glass, id='Glass 1', at=2 + t), dict(glass, id='Glass 2', at=6 + t)]
    surfaces = [dict(id='Roof', roof=True, points=[[-t, -t, 2.7], [8 + t, -t, 2.7], [8 + t, 6 + t, 2.7], [-t, 6 + t, 2.7]])]
    if kind == '10':
        surfaces.append(dict(id='Overhang', points=[[0, -1 - t, 2.7], [8, -1 - t, 2.7], [8, -t, 2.7], [0, -t, 2.7]]))
    if kind == '30':
        for x, d in ((8 + t, 1), (-t, -1)):
            surfaces.append(dict(id=f'Overhang {d}', points=[[x, 1.5, 2.7], [x + d, 1.5, 2.7], [x + d, 4.5, 2.7], [x, 4.5, 2.7]]))
            surfaces += [dict(id=f'Fin {d} {y}', points=[[x, y, 0], [x + d, y, 0], [x + d, y, 2.7], [x, y, 2.7]]) for y in (1.5, 4.5)]
    rooms = [dict(id='Room', outline=[[0, 0], [8, 0], [8, 6], [0, 6]], height=2.7, grid=False)]
    materials, constructions = MATERIALS, HEAVY if heavy else LIGHT
    if kind == '60':
        # A sun space 2 m deep on the south side, heavy, in front of the light room.
        rooms.append(dict(id='Sun space', outline=[[0, -2.2], [8, -2.2], [8, -.2], [0, -.2]], height=2.7, grid=False, heated=False, floor_construction='heavy floor'))
        for o in walls['S']['openings']:
            o.update(sill=.5, head=2.5)
        walls['S'].update({'from': [-t, -2.2 - t / 2], 'to': [8 + t, -2.2 - t / 2], 'construction': 'heavy wall'})
        walls['E']['from'], walls['W']['to'] = [8 + t / 2, -.1], [-t / 2, -.1]
        walls['Common'] = {'id': 'Common', 'from': [0, -.1], 'to': [8, -.1], 'thickness': .2, 'top': 2.7, 'construction': 'common'}
        walls['E2'] = {'id': 'E2', 'from': [8 + t / 2, -2.2 - t], 'to': [8 + t / 2, -.1], 'thickness': t, 'top': 2.7, 'construction': 'heavy wall'}
        walls['W2'] = {'id': 'W2', 'from': [-t / 2, -.1], 'to': [-t / 2, -2.2 - t], 'thickness': t, 'top': 2.7, 'construction': 'heavy wall'}
        surfaces[0]['points'] = [[-t, -2.2 - t, 2.7], [8 + t, -2.2 - t, 2.7], [8 + t, 6 + t, 2.7], [-t, 6 + t, 2.7]]
        constructions = LIGHT | {'heavy wall': HEAVY['wall'], 'heavy floor': HEAVY['floor'], 'common': {'layers': [['partition', .2]]}}
    heat = dict(heat_to=20, cool_to=27, cooling_kW=1000, ground_C=10, air_changes=0, leakage=.5, day_W_m2=200 / 48, night_W_m2=200 / 48, radiant_share=.6,
                furniture_Wh_m2K=0, sun_on_furniture=0, thermal_bridges=0, night=[23, 7])
    if kind == '40':
        heat['heat_to_night'] = 10
    if kind == '50':
        heat['night_air_changes'] = 1703.16 / 129.6
    data = dict(format=2, name=name, site=dict(latitude=39.8, longitude=-104.9, elevation=1610, weather=str(weather)), rooms=rooms, walls=list(walls.values()), surfaces=surfaces,
                work_areas=[dict(id='Centre', rect=[3, 2, 5, 4])], materials=materials, constructions=constructions, heat=heat,
                reflectance=dict(floor=.4), glazing=dict(clear=dict(vt=.78, g=.789, u=3.0, layers=2)))
    return House(data, folder)


def one(name, weather):
    """Results of one case beside the reference range."""
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        house = box(name, temp, weather)
        w = read(house)
        solved = solve(Tracer(temp), house, w, daylight=False)
        case = dict(sun=by_zone(house, solved['gains']), windows=False)
        if name[1:3] == '50':
            case['fan'] = is_night(w.hour, [18, 7])
        network = Network(house, house.envelope)
        if name.endswith('FF'):
            # No heating or cooling. People and night air stay as they are.
            case['cooling'] = False
            network.heat_day = network.heat_night = np.array([-1e6])
        got = simulate({'design': network}, w, [case], solved['outer'])[0]
    if name in LOADS:
        heat, cool = got['heat'][:, 0], got['cool'][:, 0]
        labels = 'heating MWh', 'cooling MWh', 'peak heating kW', 'peak cooling kW'
        rows += [(name, label, float(v), *span) for label, v, span in zip(labels, (heat.sum() / 1000, cool.sum() / 1000, heat.max(), cool.max()), LOADS[name])]
    free = '960 sun space' if name == '960' else name
    if free in FREE:
        t = got['air'][:, -1]
        rows += [(free, label, float(v), *span) for label, v, span in zip(('highest °C', 'lowest °C', 'average °C'), (t.max(), t.min(), t.mean()), FREE[free])]
    return rows


def run(weather):
    names = [*LOADS, *(n for n in FREE if n.endswith('FF'))]
    with ProcessPoolExecutor(5) as pool:
        return [row for rows in pool.map(one, names, [weather] * len(names)) for row in rows]


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('weather', type=Path)
    rows = run(p.parse_args().weather.resolve())
    print(f'{"case":15}{"result":18}{"greenfield":>11}{"lowest":>10}{"highest":>10}')
    for name, label, v, lo, hi in rows:
        print(f'{name:15}{label:18}{v:11.2f}{lo:10.2f}{hi:10.2f}  ' + ('' if lo <= v <= hi else f'outside by {v - (lo if v < lo else hi):+.2f}'))
    print(f'{sum(lo <= v <= hi for *_, v, lo, hi in rows)} of {len(rows)} inside the range of the reference programs')

"""What the house might cost, as ranges. Quantities come from the house file and prices from a price file you fill in.

No prices ship with the library. They differ by place and by year, so every one needs a source and a date.
"""
import datetime
import json
import math

import numpy as np

from .fabric import GROUND, OUTSIDE
from .house import HouseError, polygon_area
from .rooms import use

UNITS = {'m2': 'm²', 'ft2': 'sq ft', 'each': 'each', 'm': 'm'}
SQUARE = 10.7639  # square feet in a square metre
# Shares of the building cost for what does not follow from the drawing, in percent.
SHARES = {'site setup': 'Site setup, scaffolding and waste', 'design and permits': 'Design, engineering and permits', 'contingency': 'Contingency'}
OLD = 365  # days after which a price is called out as old


def kind_of(house, name):
    """The ready-made construction behind a name, or the name itself."""
    seen = set()
    while name in house.constructions and name not in seen:
        seen.add(name)
        entry = house.constructions[name]
        entry = entry.get('type') if isinstance(entry, dict) else entry
        if not isinstance(entry, str):
            break
        name = entry
    return name


def quantities(house):
    """Items to price as {key: (label, amount, unit, what it covers)}."""
    out = {}

    def add(key, label, amount, unit, covers):
        if amount > 1e-6:
            old = out.get(key)
            out[key] = (label, amount + (old[1] if old else 0), unit, covers)
    zones = house.envelope['zones']
    ground = [r for r in house.rooms if r['floor'] <= house.site['ground_level'] + .6]
    walls = {}
    for w in house.walls:
        outer = sum(a for pair, a in w.faces.items() if min(pair) < 0)
        inner = sum(a for pair, a in w.faces.items() if min(pair) >= 0)
        part = 'inner wall' if inner >= .25 * outer else 'wall'
        kind = kind_of(house, w.construction or part)
        # The wall's own face, measured on its centreline and without openings.
        area = sum(abs(polygon_area(q)) for q in w.solids)
        kind = 'own layers' if kind == part else kind
        walls[part, kind] = walls.get((part, kind), 0) + area
    footprint = sum(r['area'] for r in ground) + sum(w.length * w.thickness for w in house.walls if w.base < house.site['ground_level'] + .6)
    add('groundworks', 'Groundworks and foundations', footprint, 'm2', 'per m² of footprint: digging, drainage, foundations, connections to the edge of the house')
    for f in house.envelope['surfaces']:
        if f['part'] == 'floor' and f['b'] in (GROUND, OUTSIDE):
            kind = kind_of(house, f['name'])
            kind = 'own layers' if kind == 'floor' else kind
            add(f'floor: {kind}', f'Ground floor, {kind}', f['area'], 'm2', 'installed, with insulation and the layer under the finish')
        if f['part'] == 'inner floor':
            add('upper floor', 'Floor between storeys', f['area'], 'm2', 'installed, structure and ceiling below')
    for (part, kind), area in sorted(walls.items(), key=lambda v: (v[0][0] != 'wall', -v[1])):
        add(f'{part}: {kind}', f'{"Outside walls" if part == "wall" else "Inner walls"}, {kind}', area, 'm2',
            'installed, all layers with finishes on both sides, without openings')
    roof = sum(abs(polygon_area(s['points'][:, :2])) / abs(s['normal'][2]) for s in house.surfaces if s['roof'])
    made = {}
    for f in house.envelope['surfaces']:
        if f['part'] == 'roof' and zones[f['a']]['heated']:
            made[kind_of(house, f['name'])] = made.get(kind_of(house, f['name']), 0) + f['area']
    kind = max(made, key=made.get) if made else 'timber roof'
    kind = 'own layers' if kind == 'roof' else kind
    add(f'roof: {kind}', f'Roof, {kind}', roof, 'm2', 'installed, structure, insulation, covering and gutters, measured along the slope with overhangs')
    add('windows', 'Windows and glazed doors', sum(o.area for o in house.windows if o.exterior), 'm2', 'installed, per m² of opening')
    add('outside doors', 'Outside doors', sum(1 for o in house.openings if o.kind == 'door' and o.exterior), 'each', 'installed, with frame and lock')
    add('inner doors', 'Inner doors', sum(1 for o in house.openings if o.kind == 'door' and not o.exterior and o.rooms), 'each', 'installed, with frame')
    floor = sum(r['area'] for r in house.rooms if r['heated'])
    add('floor finishes', 'Floor finishes', floor, 'm2', 'boards or tiles, laid')
    add('electrics', 'Electrics', floor, 'm2', 'per m² of heated floor: wiring, sockets, lights, board')
    add('heating', 'Heating and hot water', floor, 'm2', 'per m² of heated floor: heat source, tank, distribution')
    if house.heat['heat_recovery'] > 0:
        add('ventilation', 'Ventilation with heat recovery', floor, 'm2', 'per m² of heated floor: unit and ducts')
    add('kitchen', 'Kitchen', sum(b['kind'] == 'kitchen' for b in house.boxes) or 1, 'each', 'units, worktop and appliances, fitted')
    baths = sum(use(house, r) == 'bath' for r in house.rooms)
    add('bathroom', 'Bathrooms', baths, 'each', 'fitted, with tiles, fittings and pipes')
    add('toilet', 'Separate toilets', sum(use(house, r) == 'toilet' for r in house.rooms), 'each', 'fitted, with pipes')
    add('stairs', 'Stairs', sum(b['kind'] == 'stairs' for b in house.boxes), 'each', 'installed, with rail')
    add('stove', 'Stove and flue', sum(b['kind'] == 'stove' for b in house.boxes), 'each', 'installed')
    add('terrace', 'Terrace and paving', sum(abs(polygon_area(s['points'][:, :2])) for s in house.surfaces if not s['roof'] and s['material'] == 'paving' and abs(s['normal'][2]) > .9), 'm2', 'laid, with base')
    add('light tubes', 'Light tubes', len(house.tubes), 'each', 'installed')
    return out


def blank(house, region='', currency='EUR'):
    """A price file with everything this house needs and no prices yet."""
    return dict(format=1, region=region, currency=currency, tax='included', notes='',
                whole_house=dict(unit='m2', covers='published cost of a finished house per m² of heated floor, without land', low=None, high=None, sources=[], notes=''),
                shares={k: None for k in SHARES},
                items={k: dict(unit=unit, covers=covers, low=None, high=None, sources=[], notes='') for k, (_, _, unit, covers) in quantities(house).items()})


def check_prices(prices):
    """Raise a plain message when a price file cannot be used. Missing prices are fine."""
    def bad(text):
        raise HouseError(f'Price file: {text}')

    def pair(low, high, where):
        if (low is None) != (high is None):
            bad(f'{where} needs both a low and a high value')
        if low is None:
            return False
        for v in (low, high):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                bad(f'{where}: low and high are numbers from 0')
        if low > high:
            bad(f'{where}: low is above high')
        return True
    if not isinstance(prices, dict) or prices.get('format') != 1 or not isinstance(prices.get('items'), dict):
        bad('expected format 1 with items')
    if not isinstance(prices.get('currency'), str) or not prices['currency'].strip():
        bad('give a currency, such as EUR')
    for key, v in [*prices['items'].items(), *([('whole_house', prices['whole_house'])] if prices.get('whole_house') else [])]:
        if not isinstance(v, dict) or v.get('unit') not in UNITS:
            bad(f'{key}: unit is {", ".join(UNITS)}')
        pair(v.get('low'), v.get('high'), key)
        if not isinstance(v.get('sources', []), list) or any(not isinstance(s, dict) or not s.get('name') for s in v.get('sources', [])):
            bad(f'{key}: each source has a name, and a url and a date where there are any')
        for s in v.get('sources', []):
            try:
                if s.get('date'):
                    datetime.date.fromisoformat(s['date'])
            except (TypeError, ValueError):
                bad(f'{key}: write dates as 2026-05-31')
    for key, v in (prices.get('shares') or {}).items():
        if key not in SHARES:
            bad(f'shares: no {key}. Known: {", ".join(SHARES)}')
        if v is not None:
            if not isinstance(v, (list, tuple)) or len(v) != 2 or not pair(*v, f'share {key}') or v[1] > 100:
                bad(f'shares {key}: give [low, high] in percent')
    return prices


def price_file(path):
    """The price file that belongs to a house file: its own first, then one shared by the folder."""
    return next((p for p in (path.with_name(f'{path.stem} prices.json'), path.with_name('prices.json')) if p.is_file()), None)


def read_prices(path):
    try:
        return check_prices(json.loads(path.read_text(encoding='utf-8')))
    except json.JSONDecodeError as err:
        raise HouseError(f'{path.name} is not valid JSON at line {err.lineno}') from None


def estimate(house, prices, today=None):
    """Rows, shares and totals. An item without a price is listed as missing and never guessed."""
    today = today or datetime.date.today()
    rows, missing, doubts, loose = [], [], [], prices['items']
    for key, (label, amount, unit, covers) in quantities(house).items():
        # A price for "wall" serves every outside wall that has none of its own.
        entry = next((loose[k] for k in (key, key.split(':')[0]) if k in loose and loose[k].get('low') is not None), None)
        if entry is None:
            missing.append(label)
            continue
        if entry['unit'] == 'ft2' and unit == 'm2':
            amount, unit = amount * SQUARE, 'ft2'
        if entry['unit'] != unit:
            raise HouseError(f'Price file: {key} is counted by {unit}, not {entry["unit"]}')
        sources = entry.get('sources', [])
        dates = [datetime.date.fromisoformat(s['date']) for s in sources if s.get('date')]
        if not sources:
            doubts.append(f'{label}: no source given')
        elif not dates:
            doubts.append(f'{label}: price has no date')
        elif (today - max(dates)).days > OLD:
            doubts.append(f'{label}: newest price is from {max(dates).isoformat()}')
        rows.append(dict(key=key, label=label, amount=amount, unit=unit, low=entry['low'], high=entry['high'], total=(amount * entry['low'], amount * entry['high']),
                         sources=sources, notes=entry.get('notes', '')))
    base = np.sum([r['total'] for r in rows], 0) if rows else np.zeros(2)
    shares, total = [], base.astype(float)
    for key, label in SHARES.items():
        v = (prices.get('shares') or {}).get(key)
        if v is None:
            missing.append(label)
            continue
        # Contingency covers everything before it, design and setup included.
        on = total.copy() if key == 'contingency' else base
        part = on * np.array(v) / 100
        shares.append(dict(label=label, percent=v, total=tuple(part)))
        total = total + part
    floor = sum(r['area'] for r in house.rooms if r['heated'])
    whole = prices.get('whole_house') or {}
    # Totals for each m² or square foot, whichever the price file counts in.
    each = 'ft2' if any(r['unit'] == 'ft2' for r in rows) or whole.get('unit') == 'ft2' else 'm2'
    count, shown = floor * (SQUARE if whole.get('unit') == 'ft2' else 1), floor * (SQUARE if each == 'ft2' else 1)
    whole = dict(low=whole['low'], high=whole['high'], total=(whole['low'] * count, whole['high'] * count), unit=UNITS[whole['unit']], sources=whole.get('sources', []), notes=whole.get('notes', '')) if whole.get('low') is not None else None
    if whole and not whole['sources']:
        doubts.append('Whole house: no source given')
    if whole and rows and not missing and (total[1] < whole['total'][0] or total[0] > whole['total'][1]):
        doubts.append('The items add up to a total outside the published range for a whole house. Look for a wrong unit or a missing part')
    return dict(whole=whole, region=prices.get('region', ''), currency=prices['currency'], tax=prices.get('tax', ''), notes=prices.get('notes', ''), rows=rows, shares=shares, missing=missing, doubts=doubts,
                base=tuple(base), total=tuple(total), per_m2=tuple(total / shown) if floor else (0., 0.), area=UNITS[each])


def rounded(v):
    """Two or three meaningful figures. More would promise too much."""
    if v <= 0:
        return 0
    step = 10 ** max(0, math.floor(math.log10(v)) - 2)
    return int(round(v / step) * step)


def span(pair):
    low, high = (rounded(v) for v in pair)
    return f'{low:,}' if low == high else f'{low:,} to {high:,}'


def show(result):
    """The estimate as text for the terminal."""
    out = [f'Prices for {result["region"] or "an unnamed region"}, in {result["currency"]}' + (f', tax {result["tax"]}' if result['tax'] else ''), '']
    for r in result['rows']:
        out.append(f'{r["label"][:46]:46}{r["amount"]:9,.{0 if r["unit"] == "each" else 1}f} {UNITS[r["unit"]]:5}{r["low"]:>9,g} to {r["high"]:<9,g}{span(r["total"]):>24}')
    for s in result['shares']:
        out.append(f'{s["label"][:46]:46}' + f'{s["percent"][0]:g} to {s["percent"][1]:g}%'.rjust(15) + ' ' * 22 + span(s['total']).rjust(24))
    out += ['', f'Total {span(result["total"])} {result["currency"]}, or {span(result["per_m2"])} for each {result["area"]} of heated floor' if result['rows'] else 'No item prices yet']
    if result['whole']:
        w = result['whole']
        out.append(f'A finished house at {w["low"]:,g} to {w["high"]:,g} for each {w["unit"]} would be {span(w["total"])} {result["currency"]}')
    if result['missing']:
        out.append('Not in the total, no price yet: ' + ', '.join(result['missing']))
    out += [f'Check: {d}' for d in result['doubts']]
    return '\n'.join(out)

"""Sheets for what makes the house run: heat on the coldest day, fresh air, power, rain, and sun in the garden."""
import html
import math

import numpy as np

from .cost import span
from .house import inside
from .model import levels
from .shade import DAYS, ground, sun_hours
from .scene import rotation
from .systems import MONTHS
from .units import other

INK, SOFT, LINE, NEAR = '#203c37', '#46625a', '#cfd6cb', '#8d9893'
SUN, POWER, WARM = '#e0a93a', '#35475a', '#d58352'
SHADES = ['#5d6f72', '#86938a', '#b5b38f', '#dcc888', '#f0d79a', '#f8e6bd']
STEPS = [2, 4, 6, 8, 10]
e = html.escape


def pairs(series, wide=226, tall=146, unit='kWh'):
    """Bars side by side for each month. Each series is (values, colour)."""
    most = max(1, *(max(v) for v, _ in series))
    step = 10 ** math.floor(math.log10(most))
    step = step / 4 if most / step < 1.5 else step / 2 if most / step < 4 else step
    out = [f'<svg viewBox="0 0 {wide + 14} {tall + 12}" style="width:{wide + 14}mm" font-family="Arial,sans-serif" font-size="3.3" fill="{INK}">']
    for v in np.arange(0, most + 1e-6, step):
        y = tall - 6 - v / most * (tall - 12)
        out.append(f'<path d="M12 {y:.1f}H{wide + 12}" stroke="{LINE}" stroke-width=".2"/><text x="10" y="{y + 1.1:.1f}" text-anchor="end" fill="{SOFT}">{v:,.0f}</text>')
    out.append(f'<text x="10" y="2.6" text-anchor="end" fill="{SOFT}">{unit}</text>')
    each = 14.6 / len(series)
    for i, name in enumerate(MONTHS):
        x = 14 + i * (wide / 12)
        for j, (own, tint) in enumerate(series):
            h = own[i] / most * (tall - 12)
            if h > .1:
                out.append(f'<path d="M{x + j * each:.1f} {tall - 6}v{-max(0, h - .8):.1f}q0-.8 .8-.8h{each - 2.2:.1f}q.8 0 .8 .8v{max(0, h - .8):.1f}Z" fill="{tint}"/>')
        out.append(f'<text x="{x + 6.9:.1f}" y="{tall - 1:.1f}" text-anchor="middle">{name}</text>')
    return ''.join(out) + '</svg>'


def key(*items):
    return '<p class="key" style="margin-bottom:4mm">' + ''.join(f'<i style="background:{c};border-radius:.6mm{";margin-left:0" if not i else ""}"></i>{t}' for i, (t, c) in enumerate(items)) + '</p>'


def rows(head, body, style=''):
    return f'<table style="{style}"><thead><tr>' + ''.join(f'<th>{h}</th>' for h in head) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{v}</td>' for v in r) + '</tr>' for r in body) + '</tbody></table>'


def room_for(outline, block):
    """Where a block of text fits inside a room, nearest its middle, and how far it has to shrink. None when it would be too small to read."""
    p = np.array(outline)
    x, y = (v.ravel() for v in np.meshgrid(*(np.linspace(a, b, 25) for a, b in zip(p.min(0), p.max(0)))))
    middle = (p.min(0) + p.max(0)) / 2
    order = np.argsort(np.hypot(x - middle[0], y - middle[1]), kind='stable')
    rim = np.array([[a, b] for a in np.linspace(-.5, .5, 7) for b in np.linspace(-.5, .5, 5)])
    for fit in (1, .9, .8, .7, .6):
        ok = np.all([inside(outline, x + a * block[0] * fit, y + b * block[1] * fit) for a, b in rim], 0)
        for i in order:
            if ok[i]:
                return (x[i], y[i]), fit
    return None


def room_map(house, load, air, wide=258, high=196):
    """A simple plan of the heated rooms with the heat and air each one needs. Rooms that share their air are coloured alike."""
    flow = lambda v: f'{other(v, "m³/h", getattr(house, "us", False))[0]:.0f}'
    groups = [[i for i in own if house.rooms[i]['heated']] for _, own in levels(house)]
    groups = [g for g in groups if g]
    sizes = [np.array([p for i in g for p in house.rooms[i]['outline']]) for g in groups]
    spans = [np.ptp(p, 0) + 1 for p in sizes]
    k = min((wide - 8 * (len(groups) - 1)) / sum(s[0] for s in spans), high / max(s[1] for s in spans))
    heat = {r['rooms'][0]: r for r in load['rooms']}
    out = []
    for g, p, s in zip(groups, sizes, spans):
        low, top = p.min(0) - .5, p.max(0)[1] + .5
        body = []
        for i in g:
            r = house.rooms[i]
            into, gone = air and air['into'].get(r['id']), air and air['out'].get(r['id'])
            tint = '#e6ead2' if into and gone else '#dbe7ea' if into else '#f3dcc6' if gone else '#f4f1e8'
            body.append('<path d="M' + 'L'.join(f'{(x - low[0]) * k:.2f} {(top - y) * k:.2f}' for x, y in r['outline']) + f'Z" fill="{tint}" stroke="{INK}" stroke-width="{max(.8, .12 * k):.2f}" stroke-linejoin="round"/>')
        for i in g:
            r = house.rooms[i]
            into, gone = air and air['into'].get(r['id']), air and air['out'].get(r['id'])
            lines = [(r['id'], 4.2, INK)] + ([(f'{round(heat[r["id"]]["W"], -1):,.0f} W', 5.2, '#a04426')] if r['id'] in heat else []) + ([(f'{flow(into)} in' if not gone else f'{flow(into)} in, {flow(gone)} out' if into else f'{flow(gone)} out', 3.6, SOFT)] if into or gone else [])
            block = np.array([max(len(t) * size * .55 for t, size, _ in lines) + 2, sum(size * 1.3 for _, size, _ in lines) + 1.5]) / k
            placed = room_for(r['outline'], block)
            if not placed:
                continue
            (mid, y), fit = placed
            at = (top - y) * k - sum(size * 1.3 for _, size, _ in lines) * fit / 2
            for text, size, colour in lines:
                at += size * fit * 1.3
                body.append(f'<text x="{(mid - low[0]) * k:.2f}" y="{at - size * fit * .3:.2f}" text-anchor="middle" font-size="{size * fit:.2f}" fill="{colour}"{" font-family=Georgia,serif" if colour == "#a04426" else ""}>{e(text)}</text>')
        out.append(f'<svg viewBox="0 0 {s[0] * k:.1f} {s[1] * k:.1f}" style="width:{s[0] * k:.1f}mm" font-family="Arial,sans-serif">{"".join(body)}</svg>')
    return f'<div style="display:flex;gap:8mm;align-items:flex-start">{"".join(out)}</div>'


def sun_maps(house, wide=122):
    """The ground around the house coloured by hours of sun, for spring, summer and winter."""
    points, free, shape, low, step = ground(house)
    hours = sun_hours(house, points[free])
    high = low + np.array(shape[::-1]) * step
    k = wide / (high[0] - low[0])
    tall = (high[1] - low[1]) * k
    ink = ''.join('<path d="M' + 'L'.join(f'{(x - low[0]) * k:.2f} {(high[1] - y) * k:.2f}' for x, y in r['outline']) + f'Z" fill="{INK}" stroke="{INK}" stroke-width="{.55 * k:.2f}" stroke-linejoin="miter"/>' for r in house.rooms)
    ink += ''.join('<path d="M' + 'L'.join(f'{(x - low[0]) * k:.2f} {(high[1] - y) * k:.2f}' for x, y in n['outline']) + f'Z" fill="{NEAR}"/>' for n in house.neighbours)
    trees = ''.join(f'<circle cx="{(t["centre"][0] - low[0]) * k:.1f}" cy="{(high[1] - t["centre"][1]) * k:.1f}" r="{t["radius"] * k:.1f}" fill="none" stroke="{INK}" stroke-width=".25" stroke-dasharray="1 .8"/>' for t in house.trees)
    up = rotation(house.site['bearing']).T @ np.array([0, 1, 0.])
    x, y = wide - 8, 9
    north = f'<path d="M{x - up[0] * 5:.2f} {y + up[1] * 5:.2f}L{x + up[0] * 5:.2f} {y - up[1] * 5:.2f}" stroke="{INK}" stroke-width=".5"/><circle cx="{x + up[0] * 5:.2f}" cy="{y - up[1] * 5:.2f}" r="1"/><text x="{x - up[0] * 5 - 3.4:.2f}" y="{y + 1:.2f}" text-anchor="middle" font-size="3.4">N</text>'
    where, out = np.nonzero(free)[0], []
    # Cells half under a wall take after the open ones beside them, so that no gap shows along the house.
    edge = [(c, near) for c in np.nonzero(~free)[0] if (near := [n for n in (c - 1, c + 1, c - shape[1], c + shape[1]) if 0 <= n < len(free) and free[n]])]
    place = {int(c): i for i, c in enumerate(where)}
    for i, (day, own) in enumerate(hours.items()):
        cells = {}
        for c, v in [*zip(where, own), *((c, np.mean([own[place[int(n)]] for n in near])) for c, near in edge)]:
            row, col = divmod(int(c), shape[1])
            cells.setdefault(int(np.searchsorted(STEPS, v, 'right')), []).append(f'M{col * step * k:.2f} {tall - (row + 1) * step * k:.2f}h{step * k + .05:.2f}v{step * k + .05:.2f}h{-step * k - .05:.2f}Z')
        area = ''.join(f'<path d="{"".join(d)}" fill="{SHADES[s]}"/>' for s, d in sorted(cells.items()))
        out.append(f'<figure><svg viewBox="0 0 {wide} {tall:.1f}" style="width:{wide}mm" font-family="Arial,sans-serif" fill="{INK}">{area}{ink}{trees}{north if not i else ""}</svg><figcaption>{day}</figcaption></figure>')
    names = [f'under {STEPS[0]}', *(f'{a} to {b}' for a, b in zip(STEPS, STEPS[1:])), f'over {STEPS[-1]}']
    return out, key(*((f'{n} hours' if not i else n, c) for i, (n, c) in enumerate(zip(names, SHADES))))


def service_sheets(house, worked, facts):
    """Yield sheets in the shape the study uses: chapter, title, lead, body, figure."""
    f, us = facts['facts'], getattr(house, 'us', False)
    show = lambda v, unit: '{0:,.{2}f} {1}'.format(*(lambda a, n, d: (round(a, d), n, max(0, d)))(*other(v, unit, us)))
    flow = lambda v: '' if v == '' else f'{other(v, "m³/h", us)[0]:.0f}'
    t = lambda k: e(f[k]['text']) if k in f else '–'
    load, air, energy, rain = (worked.get(k) for k in ('load', 'air', 'energy', 'rain'))
    if load:
        names = list(dict.fromkeys([n for r in sorted(load['rooms'], key=lambda r: -r['W']) for n in r['rooms']]))
        heat = {r['rooms'][0]: r for r in load['rooms']}
        shared = [r['rooms'] for r in load['rooms'] if len(r['rooms']) > 1]
        body = []
        for n in names:
            own = heat.get(n)
            body.append((e(n), *((f'{round(own["W"], -1):,.0f}', f'{own["W_m2"] * (.0929 if us else 1):.{1 if us else 0}f}') if own else ('', '')), *((flow(air['into'].get(n, '')), flow(air['out'].get(n, ''))) if air else ())))
        if len(body) > 22:
            body = body[:22]
        body.append((f'<b>Together</b>', f'<b>{round(load["W"], -1):,.0f}</b>', '', *((f'<b>{flow(air["total"])}</b>',) * 2 if air else ())))
        listed = rows(('Room', 'Heat, W', 'Each sq ft' if us else 'Each m²', *(('Air in', 'Air out') if air else ())), body)
        said = ''.join(f'<p class="soft" style="margin-top:3mm">{e(s[0])} is open to {e(" and ".join(s[1:]))}, so their heat is counted together.</p>' for s in shared[:2])
        if air:
            said += f'<p class="soft" style="margin-top:3mm">Air for {air["people"]} {"people" if air["people"] > 1 else "person"}. The simulated year uses {show(air["modelled"], "m³/h")}. Kitchens and bathrooms need more while they are in use.</p>'
        colours = key(('Air comes in', '#dbe7ea'), ('Air goes out', '#f3dcc6'), ('Both', '#e6ead2')) if air else ''
        yield ('Running the house', 'The coldest day, and fresh air', f'Heat each room needs at {load["cold"]:.0f}°C outside with no help from sun or people, and air in {"cubic feet a minute" if us else "m³ an hour"}. A heating engineer checks this.'.replace('-', '−'),
               f'<div class="side"><div>{colours}{room_map(house, load, air)}</div><div>{listed}{said}</div></div>', f'{t("peak.heat")}<small>on the coldest day</small>')
    if energy:
        listed = rows(('Roof', 'Pitch', 'Room for', 'From each kW'), [(e(r['id']), f'{r["tilt"]:.0f}°', f'{r["room_kW"]:.1f} kW', f'{round(r["each"], -1):,.0f} kWh') for r in sorted(energy['roofs'], key=lambda r: -r['each'])[:8]])
        ways, priced = energy['ways'], any(v['cost'] for v in energy['ways'].values())
        bought = rows(('Heating with', 'Bought', *([f'A year, {e(energy["currency"])}'] if priced else [])), [(v['label'], f'{round(v["kWh"], -1):,.0f} kWh', *([span(v['cost']) if v['cost'] else 'no price'] if priced else [])) for v in ways.values()])
        said = f'For {energy["people"]} people{"" if energy["people_given"] else ", counted from the beds"}. The household uses {energy["household"]:,.0f} kWh a year besides heating{"" if energy["household_given"] else ", which is assumed"}.'
        if energy['heat_known']:
            series = [(energy['need'], POWER)] + ([(energy['made'], SUN)] if energy['kW'] else [])
            chart = key(('Power the house uses', POWER), *([('Power from the roof', SUN)] if energy['kW'] else [])) + pairs(series)
            if energy['kW']:
                battery = f', with a {energy["battery"]:g} kWh battery' if energy['battery'] else ''
                own = f'<h3 style="margin-top:6mm">Matched hour by hour</h3><p style="max-width:none">{energy["kW"]:g} kW of panels make {t("solar.year")} a year. The house uses {t("energy.need")}. Because the two rarely fall in the same hour, it still buys {t("energy.bought")} and sends {t("solar.sold")} to the grid{battery}.</p>'
            else:
                own = '<p style="margin-top:6mm;max-width:none">No panels are planned yet. Say how many kW in the systems file to see what they would cover.</p>'
        else:
            chart = key(('Power from the roof', SUN)) + pairs([(energy['made'], SUN)]) if energy['kW'] else ''
            own = '<p style="margin-top:6mm;max-width:none">Run a year to see what the house uses and what each way of heating would need.</p>'
        warm = f'<h3 style="margin-top:7mm">Ways to heat it</h3>{bought}<p class="soft" style="margin-top:3mm">{said}</p>' if energy['heat_known'] else ''
        yield ('Running the house', 'Power and heating' if warm else 'Power from the roof', 'What the roof could give each month' + (', what the house uses, and what each way of heating would need, hot water included.' if warm else '.'),
               f'<div class="side"><div>{chart}{own}</div><div><h3>Roofs for panels</h3>{listed}{warm}</div></div>', f'{t("energy.own")}<small>of its power is its own</small>' if energy['kW'] and energy['heat_known'] else '')
    if rain:
        k, name, _ = other(1, 'water', us)
        tanks = rows(('Tank', 'Covers'), [(show(v, 'water'), f'{100 * c:.0f}%') for v, c in rain['covered'].items()])
        yield ('Running the house', 'Rain', 'Rain off the roofs against toilets, washing and the garden. Six wet days a month and dry spells of up to twelve days are assumed.' + ('' if rain['by_month'] else ' Only the yearly rain is known, so every month gets the same.'),
               f'<div class="side"><div>{key((f"Caught, {name}", POWER), (f"Could be used, {name}", WARM))}{pairs([(np.array(rain["months"]) * k, POWER), (np.array(rain["uses"]) * k, WARM)], unit=name)}</div><div><h3>In a year</h3><dl class="facts"><dt>Rain</dt><dd>{t("rain.year")}</dd><dt>Roof, seen from above</dt><dd>{t("rain.roof")}</dd><dt>Caught</dt><dd>{t("rain.caught")}</dd><dt>Could be used</dt><dd>{t("rain.need")}</dd></dl><h3 style="margin-top:7mm">How large a tank</h3>{tanks}</div></div>', '')
    maps, colours = sun_maps(house)
    places = worked.get('sun') or {}
    table = rows(('Place', *DAYS), [(e(n), *(f'{v:.1f} h' for v in days.values())) for n, days in list(places.items())[:7]], 'max-width:230mm') if places else ''
    yield ('Outside', 'Sun in the garden', 'Hours of direct sun on a clear day. ' + ('The house, trees and the neighbours drawn throw shade. Hills are left out.' if house.neighbours else 'The house and its trees throw shade. No neighbours are drawn, and hills are left out.'),
           f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:0 13mm">{"".join(maps)}</div><div style="margin-top:6mm">{colours}</div>{table}', '')

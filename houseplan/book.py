"""The study as a printed set of A3 sheets. It is one web page, printed to PDF by an installed Chrome, Edge or Chromium."""
import csv
import datetime
import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from .around import shadow_cost
from .cost import UNITS, estimate, quantities, span
from .drawing import cuts, elevation, elevations, plan, section, site_plan, spread, tags
from .fabric import LEVELS, construction
from .facts import gather
from .house import HouseError, polygon_area
from .local import blank, compare, old
from .measure import AREAS, areas, openings, picture, rooms as measured, spans, step_free
from .model import buildings, levels, make_up, model, part
from .page import WEB, results, sketch_of
from .rooms import study, use
from .services import service_sheets
from .standards import SETS
from .systems import check_systems
from .units import other, words

# Without a graphics card the 3D pages are drawn by the processor, and a small busy machine needs minutes for that.
PATIENCE = 600

HEAT, SUN = '#c2632f', '#2c6fa3'
SCALES = (50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 750, 1000)
WIDE, HIGH = 392, 232  # mm for drawings on an A3 sheet
e = html.escape

STYLE = '''@page{size:420mm 297mm;margin:0}*{box-sizing:border-box}html{print-color-adjust:exact;-webkit-print-color-adjust:exact}
body{margin:0;background:#d9ddd2;color:#203c37;font:3.9mm/1.5 Arial,"Helvetica Neue",Helvetica,sans-serif;font-variant-numeric:tabular-nums}
.sheet{position:relative;width:420mm;height:297mm;padding:22mm 14mm 16mm;background:#fcfbf6;overflow:hidden;break-after:page;margin:0 auto}
.sheet:last-of-type{break-after:auto}@media screen{.sheet{margin:6mm auto}}
.sheet>header{position:absolute;left:14mm;right:14mm;top:9mm;display:flex;justify-content:space-between;font-size:3.1mm;border-bottom:.3mm solid #203c37;padding-bottom:1.6mm}
h1,h2,h3,.big{font-family:Georgia,serif;font-weight:400}h1{font-size:19mm;line-height:1.05;margin:0}h2{font-size:9.4mm;line-height:1.15;margin:0 0 1.6mm}h3{font-size:5mm;line-height:1.25;margin:0 0 1.8mm;color:#a04426}
p{margin:0 0 3mm;max-width:150mm}.lead{font-size:4.2mm;max-width:260mm;min-height:6mm;margin-bottom:4mm}.soft{color:#46625a}
.sum{position:absolute;right:14mm;top:20mm;text-align:right;font:7.6mm/1.15 Georgia,serif;color:#a04426}.sum small{display:block;font:3.1mm/1.5 Arial,sans-serif;color:#46625a}
footer{position:absolute;left:14mm;right:14mm;bottom:7mm;display:flex;justify-content:space-between;font-size:3.1mm;color:#46625a;border-top:.25mm solid #a2afa1;padding-top:1.6mm}
svg{display:block;max-width:100%}.fit svg{width:100%;height:auto}.mid{display:flex;justify-content:center;align-items:center}
.cover{padding:0;display:grid;grid-template-columns:286mm 134mm}.cover>img{width:286mm;height:297mm;object-fit:cover;display:block}.cover>div{background:#203c37;color:#fcfbf6;padding:0 14mm 16mm;display:flex;flex-direction:column;justify-content:flex-end}.cover .lead{margin:7mm 0 12mm;max-width:none}
.cover dl{grid-template-columns:1fr 1fr;gap:6mm 8mm;border-top:.25mm solid #fcfbf677;padding-top:6mm;margin:0}.cover dt{color:#cfdcd2}
img{background:#e4edf0}dl{display:grid;grid-template-columns:repeat(4,auto);gap:0 11mm;margin:2mm 0 0}dt{color:#46625a;font-size:3.3mm}dd{margin:0;font:7.6mm/1.3 Georgia,serif}
.two{display:grid;grid-template-columns:1fr 1fr;gap:7mm 12mm}.pair{display:grid;grid-template-columns:1fr 1fr;gap:8mm;margin-bottom:7mm}.pair img,.pair .cut{width:100%;height:142mm;object-fit:cover;display:block}.pair .cut{background:#fffef9;border:.25mm solid #cfd6cb}
.cols{display:grid;grid-template-columns:repeat(3,1fr);gap:0 10mm;border-top:.25mm solid #a2afa1;padding-top:5mm}.cols.four{grid-template-columns:repeat(4,1fr)}.cols .cut{height:62mm;width:100%;background:#fffef9;border:.25mm solid #cfd6cb}
.shots{display:grid;grid-template-columns:repeat(3,1fr);gap:6mm}.shots img{width:100%;display:block}figure{margin:0}figcaption{margin-top:1.4mm;font-size:3.5mm;color:#46625a}
table{border-collapse:collapse;width:100%;font-size:3.7mm;line-height:1.35}th,td{text-align:right;padding:1.35mm 2mm;border-bottom:.2mm solid #cfd6cb;vertical-align:top}th{font-weight:700;background:#e9eee4}th:first-child,td:first-child{text-align:left}.words td,.words th{text-align:left}.roomy{font-size:4.1mm}.roomy td,.roomy th{padding:2.2mm 2mm}
.wall{display:flex;height:34mm;border:.35mm solid #203c37;width:max-content;margin:1mm 0 2mm}.wall i{border-right:.18mm solid #203c3766}.wall i:last-child{border:0}.made{display:grid;grid-template-columns:repeat(3,1fr);gap:8mm 9mm;align-content:start}
.bar{display:grid;grid-template-columns:30mm 1fr 16mm;gap:3mm;align-items:center;margin:1.6mm 0}.bar i{display:block;height:5mm;background:#d58352;min-width:.4mm}.bar b{font-weight:400;text-align:right}
.key i{display:inline-block;width:3mm;height:3mm;border-radius:50%;margin:0 1.4mm 0 4mm;vertical-align:-.3mm}.side{display:grid;grid-template-columns:1fr 118mm;gap:12mm}li{margin-bottom:1.6mm}ul{padding-left:5mm;margin:0 0 5mm;max-width:178mm}
.facts{display:grid;grid-template-columns:1fr auto;gap:0;margin:0}.facts>*{border-bottom:.2mm solid #cfd6cb;padding:1.1mm 0;font:3.7mm/1.4 Arial,sans-serif;color:inherit}.facts dd{text-align:right}
.cards{display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:116mm 116mm;gap:6mm 8mm}.card{overflow:hidden}.card>svg{width:100%;height:60mm;background:#fffef9;border:.25mm solid #cfd6cb;margin-bottom:2.4mm}.card h3{display:flex;justify-content:space-between;margin-bottom:1.2mm}
.checks{list-style:none;padding:0;margin:0;max-width:none;font-size:3.6mm;line-height:1.38}.checks li{display:grid;grid-template-columns:4.4mm 1fr;gap:1.8mm;margin-bottom:1.3mm}.mark{font:700 2.8mm/4mm Arial,sans-serif;width:4.4mm;height:4.4mm;border-radius:50%;border:.2mm solid;text-align:center;font-style:normal;display:inline-block}
.contents{list-style:none;columns:2;column-gap:8mm;padding:5mm 0 0;margin:0 0 12mm;border-top:.25mm solid #fcfbf677;font-size:3.5mm;max-width:none}.contents li{display:flex;justify-content:space-between;margin:0 0 1.5mm;break-inside:avoid}.contents b{font-weight:400;color:#cfdcd2}.doors{display:flex;flex-wrap:wrap;gap:3mm 5mm;align-items:flex-end;margin-bottom:5mm}.doors figure{text-align:center}.doors svg{margin:0 auto}.doors figcaption{margin-top:.6mm;font-size:3.1mm;line-height:1.3;color:#203c37}.tight td,.tight th{padding:.95mm 1.6mm;font-size:3.35mm}
.mark.good{color:#3f6a3d;background:#e3eeda}.mark.tight{color:#7a5300;background:#f8e6b8}.mark.poor{color:#fff;background:#a04426;border-color:#a04426}.mark.note{color:#46625a}'''

SCRIPT = '''const M=JSON.parse(document.getElementById('model').textContent),box=document.getElementById('dark');
try{const v=createView(box);v.set(M);for(const i of document.querySelectorAll('img[data-still]')){const s=JSON.parse(i.dataset.still);i.src=v.still(M.views[s.view],s.w,s.h,{month:s.month,half:s.half})}}
catch(err){document.querySelectorAll('img[data-still]').forEach(i=>{i.alt='This browser could not draw the 3D pictures'})}'''


def still(view, w, h, month=5, half=30):
    return f'<img alt="" data-still="{e(json.dumps(dict(view=view, w=w, h=h, month=month, half=half)))}">'


def fitting(size, wide, high):
    """The largest usual scale at which a drawing of this size, given in mm at 1:100, fits."""
    return next((s for s in SCALES if size[0] * 100 / s <= wide and size[1] * 100 / s <= high), SCALES[-1])


def size_of(svg):
    box = svg.split('viewBox="0 0 ', 1)[1].split('"', 1)[0]
    return [float(v) for v in box.split()]


def at_best_scale(make, wide, high):
    scale = fitting(size_of(make(100)), wide, high)
    # Margins are fixed on paper, so the first guess can be one step off.
    while scale != SCALES[-1] and any(a > b for a, b in zip(size_of(make(scale)), (wide, high))):
        scale = SCALES[SCALES.index(scale) + 1]
    return make(scale), scale


def rows_of(folder, name):
    with open(folder / name, encoding='utf-8-sig', newline='') as f:
        return list(csv.reader(f))


def table(rows, keep=None):
    pick = [rows[0].index(k) for k in keep] if keep else range(len(rows[0]))

    def cell(v, tag):
        try:
            v = f'{int(v):,}'
        except ValueError:
            pass
        return f'<{tag}>{e(v)}</{tag}>'
    return '<table><thead><tr>' + ''.join(cell(rows[0][i], 'th') for i in pick) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(cell(r[i], 'td') for i in pick) + '</tr>' for r in rows[1:]) + '</tbody></table>'


def choice_bars(rows):
    """Cases as bars, so that the big differences show at a glance."""
    head = rows[0]
    hot, heat = (np.array([float(r[head.index(k)]) for r in rows[1:]]) for k in ('Above 26°C h', 'Heating kWh'))

    def bar(v, most, colour):
        return f'<td style="text-align:left;width:52mm"><i style="display:inline-block;height:3.6mm;vertical-align:-.4mm;width:{34 * v / max(1, most):.1f}mm;background:{colour}"></i> {v:,.0f}</td>'
    return '<table><thead><tr><th>Case</th><th style="text-align:left">Hours above 26°C</th><th style="text-align:left">Heating, kWh</th></tr></thead><tbody>' + ''.join(
        f'<tr><td>{e(r[0])}</td>{bar(a, hot.max(), "#d58352")}{bar(b, heat.max(), "#8fa99b")}</tr>' for r, a, b in zip(rows[1:], hot, heat)) + '</tbody></table>'


def layer_sheet(house, m):
    """Each construction in use, drawn at 1:10 with its layers named."""
    from .fabric import construction
    from .model import colour
    seen, out = {}, []
    for w in house.walls:
        side = make_up(house, w)[1]
        part = 'wall' if side else 'inner wall'
        seen.setdefault((part, w.construction or part, w.thickness), []).append(w.length)
    parts = [(part, name, thick) for (part, name, thick), lengths in sorted(seen.items(), key=lambda kv: (kv[0][0] != 'wall', -sum(kv[1])))]
    parts = [p for p in parts if p[0] == 'wall'][:3] + [p for p in parts if p[0] != 'wall'][:2]
    for part in ('roof', 'floor'):
        names = dict.fromkeys(r[f'{part}_construction'] or part for r in house.rooms if r['heated']) if all(f'{part}_construction' in r for r in house.rooms) else {part: None}
        parts += [(part, n, None) for n in list(names)[:2]]
    label = {'wall': 'Outside wall', 'inner wall': 'Inner wall', 'roof': 'Roof', 'floor': 'Ground floor'}
    for part, name, thick in parts:
        made = construction(house, name, part, thick)
        if not made['layers']:
            continue
        kind = house.constructions.get(name, name)
        kind = kind.get('type', '') if isinstance(kind, dict) else kind
        kind = '' if kind in (part, None) else kind
        total = sum(d for _, d, *_ in made['layers'])
        u = 1 / (made['R'] + {'wall': .17, 'inner wall': .26, 'roof': .14, 'floor': .17}[part])
        strips = ''.join(f'<i style="width:{100 * d:.2f}mm;background:{colour(house, q)}"></i>' for q, d, *_ in made['layers'])
        listed = ', '.join(f'{q.replace("_", " ")} {1000 * d:.0f}' for q, d, *_ in made['layers'])
        out.append(f'<div><h3>{label[part]}{", " + e(kind) if kind else ""}</h3><div class="wall">{strips}</div><p>From inside, in mm: {e(listed)}.<br><span class="soft">{1000 * total:.0f} mm in all' + (', U-value {0:.{2}f} {1}'.format(*other(u, 'W/m²K', house.us, 2)) if part != 'inner wall' else '') + '.</span></p></div>')
    return ''.join(out)


MARK = dict(good='✓', tight='!', poor='×', note='i')


def checks(items):
    return '<ul class="checks">' + ''.join(f'<li><i class="mark {c["mark"]}">{MARK[c["mark"]]}</i><span>{e(c["text"])}</span></li>' for c in items) + '</ul>'


class Cuts:
    """Rooms cut out of the plan, with the rest of the house faded behind them."""

    def __init__(self, house, walked):
        self.house, self.walked, self.svgs = house, walked, {}

    def cut(self, r, wide, high, css=''):
        """One room to fill a frame of this shape. The first use of a storey carries its drawing along."""
        i, kept = r['level'], ''
        if i not in self.svgs:
            s = self.svgs[i] = plan(self.house, i, 50, dims=False, live=True, ways=self.walked)
            kept = f'<svg style="position:absolute;width:0;height:0"><g id="floor{i}">{s.split(">", 1)[1].rsplit("</svg>", 1)[0]}</g></svg>'
        k, x, y = (float(self.svgs[i].split(f'data-{n}="', 1)[1].split('"', 1)[0]) for n in 'kxy')
        p = np.array(next(q for q in self.house.rooms if q['id'] == r['id'])['outline'])
        low, high_ = p.min(0) - .35, p.max(0) + .35
        w, h = high_ - low
        w, h = max(w, h * wide / high), max(h, w * high / wide)
        c = (low + high_) / 2
        ring = 'M' + 'L'.join(f'{(a - x) * k:.2f} {(y - b) * k:.2f}' for a, b in p) + 'Z'
        return f'{kept}<svg class="{css}" viewBox="{(c[0] - w / 2 - x) * k:.1f} {(y - c[1] - h / 2) * k:.1f} {w * k:.1f} {h * k:.1f}"><use href="#floor{i}"/><path fill="#fcfbf6" fill-opacity=".66" fill-rule="evenodd" d="M-999-999H9999V9999H-999Z{ring}"/></svg>'


ORDER = {'poor': 0, 'tight': 1, 'good': 2, 'note': 3}


def fitted(items, lines, across=60):
    """As many checks as fit in a number of lines, the most pressing first."""
    out = []
    for q in sorted(items, key=lambda c: ORDER[c['mark']]):
        lines -= 1.3 + len(q['text']) // across
        if lines < 0:
            break
        out.append(q)
    return out


def room_facts(house, r, found):
    """Sizes and, after a run, light and warmth, as a short list."""
    q = next(q for q in house.rooms if q['id'] == r['id'])
    glass = [o for o in house.windows if q['id'] in o.rooms]
    out = [('Floor', f'{r["area"]:.1f} m²'), ('Ceiling', 'to the roof' if q['open_to_roof'] else f'{q["height"]:.2f} m')]
    if glass:
        out.append(('Windows', f'{sum(o.area for o in glass):.1f} m²'))
    if found:
        light = found['daylight'].get(r['id'])
        out += [('Daylight is enough', f'{light}% of the day')] if light is not None else []
        out.append(('Above 26°C in a year', f'{found["hours"][r["id"]]:,.0f} hours'))
    return '<dl class="facts">' + ''.join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in out) + '</dl>'


def room_sheets(house, rooms, m, found):
    """A page for each room that has pictures, and cards for the others."""
    cutter, small = Cuts(house, rooms['walk']), []
    shots = {}
    for i, v in enumerate(m['views']):
        own = next((r['id'] for r in rooms['rooms'] if v['name'] == r['id'] or v['name'].startswith(r['id'] + ', ')), None)
        if own:
            shots.setdefault(own, []).append((i, v['name']))
    for r in rooms['rooms']:
        seen = shots.get(r['id'], [])
        if not seen or not r['checks']:
            if r['checks'] and r['area'] >= 2:
                small.append(r)
            continue
        fix, fine = ([c for c in r['checks'] if c['mark'] in marks] for marks in (('poor', 'tight'), ('good',)))
        notes = [c for c in r['checks'] if c['mark'] == 'note']
        lead = (f'{len(fix)} thing{"s" * (len(fix) > 1)} to look at' if fix else 'Nothing to fix') + (f', and {len(fine)} thing{"s" * (len(fine) > 1)} that work{"s" * (len(fine) == 1)} well.' if fine else '.')
        count = 'Look at' if fix else 'Notes'
        columns = [(count, checks(fitted(fix + notes, 13)) if fix + notes else '<p>Nothing stood out.</p>'), ('Works well', checks(fitted(fine, 13)) if fine else '<p>Nothing to list yet.</p>'), ('In numbers', room_facts(house, r, found))]
        if len(seen) > 1:
            top = ''.join(f'<figure>{still(i, 1280, 947)}</figure>' for i, _ in seen[:2])
            body = f'<div class="pair">{top}</div><div class="cols four">{cutter.cut(r, 90, 62, "cut")}' + ''.join(f'<div><h3>{t}</h3>{c}</div>' for t, c in columns) + '</div>'
        else:
            body = f'<div class="pair">{still(seen[0][0], 1280, 947)}{cutter.cut(r, 192, 142, "cut")}</div><div class="cols">' + ''.join(f'<div><h3>{t}</h3>{c}</div>' for t, c in columns) + '</div>'
        yield 'Room by room', e(r['id']), e(lead), body, f'{r["area"]:.1f} m²'
    for i in range(0, len(small), 6):
        cards = ''.join(f'<div class="card">{cutter.cut(r, 125, 60)}<h3><span>{e(r["id"])}</span><span class="soft">{r["area"]:.1f} m²</span></h3>{checks(fitted(r["checks"], 9.8, 66))}</div>' for r in small[i:i + 6])
        yield 'Room by room', 'Smaller rooms' if len(small) <= 6 else f'Smaller rooms, {i // 6 + 1} of {-(-len(small) // 6)}', 'What works, what is tight and what does not work yet. These are rules of thumb for early plans, not building rules.', f'<div class="cards">{cards}</div>', ''


def standard_light(folder):
    """The level each living room and bedroom reaches in the European standard for daylight."""
    rows = rows_of(folder, 'daylight.csv')
    at = [rows[0].index(k) for k in ('Room or task', 'EN 17037', 'Half the floor lx', '95% of the floor lx')]
    own = [[r[i] for i in at] for r in rows[1:] if r[at[1]]]
    if not own:
        return ''
    return (f'<h3 style="margin-top:7mm">After EN 17037</h3>{table([["Room", "Level", "Half the floor, lx", "95% of it, lx"], *own])}<p class="soft" style="margin-top:3mm">The European daylight standard asks for 300 lx over half the floor and 100 lx over 95% of it, '
            'through half of the 4,380 brightest hours. Medium asks for 500 and 300, high for 750 and 500. A guide, not a certificate.</p>')


def month_chart(folder):
    """Heat needed and sun let in for each month, as a chart and a table."""
    rows = rows_of(folder, 'hourly.csv')
    j, k = rows[0].index('Heating kWh'), rows[0].index('Sun into heated rooms kWh')
    heat, sun = np.zeros(12), np.zeros(12)
    for r in rows[1:]:
        heat[int(r[0]) - 1] += float(r[j])
        sun[int(r[0]) - 1] += float(r[k])
    most = max(heat.max(), sun.max(), 1)
    step = 10 ** math.floor(math.log10(most))
    step = step / 4 if most / step < 1.5 else step / 2 if most / step < 4 else step
    names = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
    wide, tall = 226, 118
    out = [f'<svg viewBox="0 0 {wide + 14} {tall + 12}" style="width:{wide + 14}mm" font-family="Arial,sans-serif" font-size="3.3" fill="#203c37">']
    for v in np.arange(0, most + 1e-6, step):
        y = tall - 6 - v / most * (tall - 12)
        out.append(f'<path d="M12 {y:.1f}H{wide + 12}" stroke="#cfd6cb" stroke-width=".2"/><text x="10" y="{y + 1.1:.1f}" text-anchor="end" fill="#46625a">{v:,.0f}</text>')
    for i, name in enumerate(names):
        x = 14 + i * (wide / 12)
        for v, tint, dx in ((heat[i], HEAT, 0), (sun[i], SUN, 7.6)):
            h = v / most * (tall - 12)
            if h > .1:
                out.append(f'<path d="M{x + dx:.1f} {tall - 6}v{-max(0, h - .8):.1f}q0-.8 .8-.8h5.4q.8 0 .8 .8v{max(0, h - .8):.1f}Z" fill="{tint}"/>')
        out.append(f'<text x="{x + 7.3:.1f}" y="{tall - 1:.1f}" text-anchor="middle">{name}</text>')
    listed = table([['Month', 'Heating kWh', 'Sun kWh'], *([n, f'{a:.0f}', f'{b:.0f}'] for n, a, b in zip(names, heat, sun)), ['Year', f'{heat.sum():.0f}', f'{sun.sum():.0f}']])
    return ''.join(out) + '</svg>', listed


WHO = {'Way in': 'You, with the plan', 'Way through': 'You, with the plan', 'Doors': 'You, with the plan', 'Furniture': 'You, with the plan', 'Size': 'Architect', 'Daylight': 'Architect', 'Pipes': 'Plumber or services engineer',
       'Shape': 'Architect and builder', 'Sun': 'Architect or energy adviser', 'Cooking': 'Kitchen planner', 'Washing': 'Architect or plumber'}


def decisions(house, rooms, rows, local):
    """What is still to be decided, why, and who can help, as rows."""
    out = [('Local rule', f'{r["label"]} is {r["found"]} in {r["where"]}. The rule is {r["need"]}.', 'Architect, then the building office') for r in rows if r['mark'] == 'poor'][:4]
    found = [(r['id'], c) for r in rooms['rooms'] for c in r['checks']] + [('The whole house', c) for c in rooms['house']]
    for mark in ('poor', 'tight'):
        out += [(name, c['text'], WHO.get(c['topic'], 'You, with an architect')) for name, c in found if c['mark'] == mark]
    out = out[:11]
    if not local['plot']:
        out.append(('The plot', 'Its size and boundary are not in this study, so distances to neighbours are unknown.', 'Land register or surveyor'))
    out += [('Ground', 'What the soil can carry, how high water stands, and how the ground slopes.', 'Ground engineer and surveyor'),
            ('Structure', 'Long spans, large openings, the roof, and snow and wind on it.', 'Structural engineer'),
            ('Connections', 'Water, waste water, power and road access, and what each costs to bring in.', 'Utilities and the municipality')]
    return out


def cost_sheet(result):
    head = ''.join(f'<th{" style=text-align:left" if i in (0,) else ""}>{h}</th>' for i, h in enumerate(('Part', 'Amount', f'Price for one, {e(result["currency"])}', f'Range, {e(result["currency"])}')))
    rows = ''.join(f'<tr><td>{e(r["label"])}</td><td>{r["amount"]:,.0f}\u2060 {UNITS[r["unit"]]}</td><td>{r["low"]:,g} to {r["high"]:,g}</td><td>{span(r["total"])}</td></tr>' for r in result['rows'])
    rows += ''.join(f'<tr><td>{e(r["label"])}</td><td></td><td>{r["percent"][0]:g} to {r["percent"][1]:g}%</td><td>{span(r["total"])}</td></tr>' for r in result['shares'])
    sources, whole = {}, result['whole']
    for s in whole['sources'] if whole else ():
        sources.setdefault((s['name'], s.get('date') or 'no date'), []).append('Whole house')
    for r in result['rows']:
        for s in r['sources']:
            sources.setdefault((s['name'], s.get('date') or 'no date'), []).append(r['label'])
    listed = ''.join(f'<li>{e(name)}, {e(date)}</li>' for name, date in list(sources)[:14]) + (f'<li>and {len(sources) - 14} more in the price file</li>' if len(sources) > 14 else '')
    said = ([f'Not in the total, since no price is known yet: {", ".join(result["missing"])}.'] if result['missing'] else []) + result['doubts'][:6]
    if not result['rows']:
        return f'<p class="soft" style="margin:0">A finished house at published prices</p><p class="big" style="font-size:14mm;line-height:1.2">{span(whole["total"])} {e(result["currency"])}</p><p>That is {whole["low"]:,g} to {whole["high"]:,g} {e(result["currency"])} for each {e(whole["unit"])} of heated floor, without land. No single items have a price yet.</p><p>{e(whole["notes"])}</p><h3>Where prices come from</h3><ul>{listed}</ul>'
    return (f'<div class="side"><table style="font-size:3.5mm"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table><div><p class="soft" style="margin:0">In all</p><p class="big" style="font-size:9mm;line-height:1.2">{span(result["total"])} {e(result["currency"])}</p>'
            f'<p>{span(result["per_m2"])} {e(result["currency"])} for each {e(result["area"])} of heated floor. Tax is {e(result["tax"] or "not stated")}.</p>'
            + (f'<p>Published prices for a whole house are {whole["low"]:,g} to {whole["high"]:,g} for each {e(whole["unit"])}. That would be {span(whole["total"])} {e(result["currency"])}.</p>' if whole else '') + (f'<p>{e(result["notes"])}</p>' if result['notes'] else '')
            + (f'<h3>Check these</h3><ul>{"".join(f"<li>{e(x)}</li>" for x in said)}</ul>' if said else '') + (f'<h3>Where prices come from</h3><ul>{listed}</ul>' if listed else '') + '</div></div>')


def two_up(makers):
    """Two drawings at one scale, stacked or side by side, whichever comes out larger."""
    sizes = [size_of(make(100)) for _, make in makers]
    stacked = fitting([max(v[0] for v in sizes), sum(v[1] for v in sizes)], WIDE, HIGH - 24)
    beside = fitting([sum(v[0] for v in sizes), max(v[1] for v in sizes)], WIDE - 8, HIGH - 14)
    scale = min(stacked, beside)
    way = 'grid-template-rows:repeat(2,auto)' if stacked <= beside else 'grid-template-columns:repeat(2,auto)'
    return scale, f'<div style="display:grid;{way};height:{HIGH}mm;align-content:space-evenly;justify-content:space-evenly">' + ''.join(f'<figure><h3>{name}</h3>{make(scale)}</figure>' for name, make in makers) + '</div>'


def four_up(makers):
    """Four sides on one sheet at one scale, in two rows. Rows and columns take the room they need."""
    sizes = [size_of(make(100)) for _, make in makers]
    best = None
    for scale in SCALES:
        own = [size_of(make(scale)) for _, make in makers] if best is None and all(s[0] * 100 / scale < WIDE and s[1] * 100 / scale < HIGH / 2 for s in sizes) else None
        if own and max(own[0][0], own[2][0]) + max(own[1][0], own[3][0]) <= WIDE - 6 and max(own[0][1], own[1][1]) + max(own[2][1], own[3][1]) <= HIGH - 24:
            best = scale
    if best is None:
        return None
    return best, f'<div style="display:grid;grid-template-columns:repeat(2,auto);height:{HIGH}mm;align-content:space-evenly;justify-content:space-between">' + ''.join(f'<figure><h3>{name}</h3>{make(best)}</figure>' for name, make in makers) + '</div>'


def faced(house):
    """What the outside walls and the roof show to the weather, in words."""
    walls = {}
    for w in house.walls:
        if make_up(house, w)[1]:
            layers = construction(house, w.construction or 'wall', 'wall', w.thickness)['layers']
            if layers:
                name = {'wood': 'timber boards', 'lime_render': 'lime render', 'cement_render': 'cement render'}.get(layers[-1][0], layers[-1][0].replace('_', ' '))
                walls[name] = walls.get(name, 0) + w.length
    return ' and '.join(sorted(walls, key=walls.get, reverse=True)[:2])


def opening_sheet(house, gains):
    """Every window and door drawn at one scale, with the numbers a joiner asks for."""
    own = openings(house, gains)
    us = getattr(house, 'us', False)
    # The largest scale that leaves room for the list below.
    def tall(s):
        rows, across = 1, 0
        for q in own:
            wide = q['width'] * 1000 / s + 9
            rows, across = (rows + 1, wide) if across + wide > WIDE else (rows, across + wide)
        return rows * (max(q['head'] for q in own) * 1000 / s + 12)
    row_high = 6.5 if len(own) > 12 else 7.8
    scale = next((s for s in (50, 75, 100) if tall(s) + row_high * (len(own) + 1) < HIGH - 8), 100)
    pictures = ''.join(f'<figure>{picture(house, q, scale)}<figcaption><b>{q["tag"]}</b></figcaption></figure>' for q in own)
    head = ['No.', 'Name', 'Room', 'Faces', 'Width × height', 'Sill', 'Glass', 'Opens', 'Glazing', f'U {other(0, "W/m²K", us)[1]}', *(['Sun a year'] if gains else [])]
    size = lambda v: f'{v:.2f} m'
    body = [[q['tag'], e(q['id']), e(' and '.join(q['rooms'])), q['faces'] or 'inside', f'{size(q["width"])} × {size(q["height"])}', size(q['sill']) if q['sill'] > .005 else 'floor', f'{q["glass"]:.1f} m²' if q['kind'] == 'window' else '–',
             '–' if q['kind'] != 'window' else 'not set' if q['opens'] is None else f'{100 * q["opens"]:.0f}%', e(q['glazing']) or '–', '{0:.{2}f}'.format(*other(q['U'], 'W/m²K', us, 2)) if q['U'] else '–', *([f'{q["sun"]:,.0f} kWh' if q['sun'] is not None else '–'] if gains else [])] for q in own]
    row = lambda r, t: '<tr>' + ''.join(f'<{t}{" style=text-align:left" if i in (1, 2, 3, 8) else ""}>{v}</{t}>' for i, v in enumerate(r)) + '</tr>'
    return scale, f'<div class="doors">{pictures}</div><table class="{"tight" if len(own) > 12 else ""}"><thead>{row(head, "th")}</thead><tbody>{"".join(row(r, "td") for r in body)}</tbody></table>'


def size_sheet(house):
    """Rooms, areas and the shape of the house, counted the way an architect does."""
    a, us = areas(house), getattr(house, 'us', False)
    show = lambda v, unit, d: '{0:,.{2}f}{1}'.format(*(lambda n, u, k: (n, u if u == '%' else ' ' + u, max(0, k)))(*other(v, unit, us, d)))
    body = ''.join(f'<tr><td>{e(label)}</td><td style="white-space:nowrap">{show(a[k] * (100 if unit == "%" else 1), unit, d)}</td><td class="soft" style="text-align:left">{e(how)}</td></tr>' for k, label, unit, d, how in AREAS)
    own = measured(house)
    rooms_ = ''.join(f'<tr><td>{e(r["id"])}</td><td>{r["area"]:.1f} m²</td><td>{f"""{r["width"]:.2f} m × {r["depth"]:.2f} m""" if r["width"] else "not a rectangle"}</td><td>{"to the roof" if r["height"] is None else f"""{r["height"]:.2f} m"""}</td><td>{r["finish"]}</td><td>{f"""{100 * r["share"]:.0f}%""" if r["glass"] else "–"}</td></tr>' for r in own[:26])
    wide = ''.join(f'<tr><td>{e(text)}</td><td>{v:.1f} m</td></tr>' for v, text in spans(house, 5))
    small = ' class="tight"' if len(own) > 12 else ''
    return (f'<div class="two" style="grid-template-columns:1fr 1fr"><div><h3>Rooms</h3><table{small}><thead><tr><th>Room</th><th>Floor</th><th>Wall to wall</th><th>Ceiling</th><th>Finish</th><th>Windows, of floor</th></tr></thead><tbody>{rooms_}</tbody></table>'
            f'</div><div><h3>The whole house</h3><table><tbody>{body}</tbody></table><h3 style="margin-top:7mm">What an engineer will ask about first</h3><table><tbody>{wide}</tbody></table><p class="soft" style="margin-top:2mm">Clear distances read off the plan. Whether and how they can be spanned is for a structural engineer.</p></div></div>')


def rule_sheet(rows, local):
    """How the drawn sizes compare with the rules, with the source of each."""
    sign = dict(good='✓', poor='×', note='i')
    body = ''.join(f'<tr><td><i class="mark {r["mark"]}">{sign[r["mark"]]}</i> {e(r["label"])}</td><td>{e(r["need"])}</td><td>{e(r["found"]) or "–"}</td><td>{e(r["where"])}</td><td>{e(r["comfort"]) or "–"}</td><td>{e(r["source"].get("name", "") or "no source given")}{", " + e(r["section"]) if r["section"] else ""}.{" " + e(r["notes"]) if r["notes"] else ""}</td></tr>' for r in rows)
    note = f'<p style="max-width:none;margin-top:5mm">{e(SETS[local["based_on"]]["note"])}</p>' if local['based_on'] in SETS else ''
    stale = f'<p style="max-width:none">{len(old(local))} of these were last looked up more than a year ago.</p>' if old(local) else ''
    return f'<table class="words" style="font-size:{3.4 if len(rows) > 14 else 3.9}mm"><thead><tr><th style="width:84mm">Rule</th><th style="width:32mm">Asks for</th><th style="width:22mm">Here</th><th style="width:66mm">Tightest place</th><th style="width:26mm">Comfortable</th><th>Source</th></tr></thead><tbody>{body}</tbody></table>{note}{stale}'


def plot_sheets(listed):
    """What is known about the plot and what it means for the house, then what is still open. A page at a time."""
    said, missing = [r for r in listed if r['state'] != 'open'], [r for r in listed if r['state'] == 'open']
    sign = dict(known=('good', '✓'), assumed=('tight', '?'))
    line = lambda r: (f'<tr><td><i class="mark {sign[r["state"]][0]}">{sign[r["state"]][1]}</i> {e(r["title"])}</td><td>{e(r["answer"])}</td><td>{e(r["means"]) or "–"}</td>'
                      f'<td>{e(", ".join(v for v in (r["source"].get("name", ""), r["checked"].replace("-", "‑")) if v) or r["kind"])}</td></tr>')
    head = '<table class="words" style="font-size:3.7mm"><thead><tr><th style="width:66mm">About</th><th>What is known</th><th style="width:114mm">What it means for the house</th><th style="width:58mm">From</th></tr></thead><tbody>'
    # Rows differ in height, so a page takes as many as its lines allow.
    whole = 46
    pages, room = [[]], whole
    for r in said:
        lines = max(1, -(-len(r['answer']) // 76), -(-len(r['means']) // 60), -(-len(r['source'].get('name', '') + r['checked']) // 31)) + .6
        if lines > room:
            pages.append([])
            room = whole
        pages[-1].append(line(r))
        room -= lines
    rest = '<h3 style="margin-top:7mm">Still open</h3><ul class="checks" style="columns:2;column-gap:12mm">' + ''.join(f'<li style="break-inside:avoid"><i class="mark note">i</i><span><b>{e(r["title"])}.</b> {e(r["ask"])}</span></li>' for r in missing) + '</ul>' if missing else ''
    need = 4 + sum(1 + len(r['title'] + r['ask']) // 95 for r in missing) / 2 * 1.15
    out = [head + ''.join(p) + '</tbody></table>' for p in pages]
    if rest and need <= room:
        out[-1] += rest
    elif rest:
        out.append(rest)
    return out


def sheets(house, folder, prices=None, local=None, systems=None, checklist=None):
    """Yield (chapter, title, lead, body, figure at the top right) for each sheet after the cover."""
    local = local or blank()
    m, found = model(house), results(house, folder)
    fresh = found and not found['stale']
    summary = json.loads((folder / 'summary.json').read_text(encoding='utf-8')) if fresh else None
    rooms = study(house)
    walked = rooms['walk']
    rows = compare(house, local) if local['rules'] else []
    issues = [(r['id'], c) for r in rooms['rooms'] for c in r['checks'] if c['mark'] == 'poor'] + [(None, c) for c in rooms['house'] if c['mark'] == 'poor'] + [(r['id'], c) for r in rooms['rooms'] for c in r['checks'] if c['mark'] == 'tight'] + [(None, c) for c in rooms['house'] if c['mark'] == 'tight']
    floor = f'{m["facts"]["floor_m2"]:.0f} m²'
    fine = [c for c in rooms['house'] if c['mark'] == 'good']
    seen = [i for i, v in enumerate(m['views']) if v['name'] in ('Garden side', 'Roof off')] or [0]
    seen = (seen + [i for i in range(len(m['views'])) if i not in seen])[:2]
    f = m['facts']
    facts = [('Heated floor', floor), ('Rooms', f['rooms']), ('Windows', f'{f["glass_m2"]:.0f} m²'), ('Lost for each degree', f'{sum(f["losses"].values()):.0f} W/K')]
    if fresh:
        facts += [('Heating in a year', f'{found["heating"]:,} kWh'), ('For each m² of floor' if not house.us else 'For each square foot', '{0:.{2}f} {1}'.format(*other(summary['heating_kWh'] / summary['floor_m2'], 'kWh/m²', house.us, 0))), (f'{found["room"]} above 26°C', f'{found["worst"]:,} hours')]
    look = checks([dict(c, text=(f'{n}: ' if n else '') + c['text']) for n, c in issues[:5]]) if issues else '<p>Nothing stood out in the layout.</p>'
    yield ('At a glance', 'The house in short', 'How it looks, how it is laid out, and what to talk about first.', f'<div class="pair">{"".join(still(i, 1280, 947) for i in seen)}</div><div class="cols"><div><h3>In numbers</h3><dl class="facts">'
           + ''.join(f'<dt>{e(k)}</dt><dd>{v}</dd>' for k, v in facts) + f'</dl></div><div><h3>Works well</h3>{checks(fitted(fine, 13))}</div><div><h3>Look at first</h3>{look}</div></div>', '')
    outline = local['plot'] and local['plot']['outline']
    groups = buildings(house)
    if outline or len(groups) > 1 or house.trees:
        svg, scale = at_best_scale(lambda s: site_plan(house, s, outline), WIDE - 92, HIGH)
        drawn, both = f'<div class="mid" style="height:{HIGH}mm">{svg}</div>', f'Scale 1:{scale} on A3.'
        if outline and scale >= 500:
            # On a large plot the house would be a speck, so its surroundings are drawn again, larger.
            whole, scale = at_best_scale(lambda s: site_plan(house, s, outline, sun=False), WIDE - 92, HIGH * .27)
            close, near = at_best_scale(lambda s: site_plan(house, s, outline, close=True), WIDE - 92, HIGH * .7)
            drawn = f'<div style="height:{HIGH}mm;display:flex;flex-direction:column;justify-content:space-between;align-items:center">{whole}{close}</div>'
            both = f'The whole plot at 1:{scale} and the part around the house at 1:{near}, on A3.'
        notes = [('The sun', 'The arcs run from sunrise to sunset. Amber is 21 June and blue is 21 December. Shadows are those of 21 March at 15:00 by the sun.')]
        if outline:
            size = abs(polygon_area(outline))
            notes.insert(0, ('The plot', f'{size:,.0f} m² inside the dashed line. Red lines give the shortest distance to each side.'))
        if house.neighbours:
            rough = [n for n in house.neighbours if n['low'] < n['high']]
            how = sorted({n['how'] for n in rough if n['how']})
            notes.append(('What stands around', table([['Height', 'Likely', 'From', 'To'], *([e(n['id']), f'{n["height"]:.1f} m', f'{n["low"]:.1f} m' if n in rough else '–', f'{n["high"]:.1f} m' if n in rough else '–'] for n in house.neighbours[:8])])
                          + (f'<p>Estimated{" from " + e(how[0]) if len(how) == 1 else ""}. Nobody has measured them.</p>' if rough else '')))
            cost = [(name, days['21 March']) for name, days in shadow_cost(house, more=False).items()]
            if cost:
                notes.append(('Sun they take', table([['21 March, hours of sun', 'Without', 'With'], *([e(n), f'{c["none"]:.1f}', f'{c["likely"]:.1f}'] for n, c in cost[:8])])))
        if len(groups) > 1:
            notes.append(('Buildings', f'{len(groups)} buildings stand here. Each has its own plan on the next pages.'))
        if not outline:
            notes.append(('Still to add', 'The boundary is not drawn yet, so distances to neighbours are unknown.'))
        yield ('Site', 'Where it stands', both, f'<div class="side" style="grid-template-columns:1fr 78mm">{drawn}<div>' + ''.join(f'<h3>{t}</h3><div style="margin-bottom:7mm">{x}</div>' for t, x in notes) + '</div></div>', f'{abs(polygon_area(outline)):,.0f} m²<small>plot</small>' if outline else '')
    names = tags(house)
    apart = [part(house, own) for own in groups]
    main = apart[0]
    for n, one in enumerate(apart):
        floors = levels(one)
        for i, (_, own) in enumerate(floors):
            size = sum(one.rooms[r]['area'] for r in own)
            if (i or n) and size < 9:
                continue
            svg, scale = at_best_scale(lambda s, i=i, one=one: plan(one, i, s, names=names, lines=() if n else cuts(main)[:2]), WIDE - 74, HIGH + 3)
            own = [one.rooms[r] for r in own]
            listed = table([['Room', 'Floor', 'Height'], *([r['id'], f'{r["area"]:.1f} m²', f'{r["height"]:.2f} m' if r['height'] and not r['open_to_roof'] else 'to the roof'] for r in own)])
            title = 'Floor plan' if len(floors) == 1 else 'Ground floor' if not i else f'Level {i}'
            if n:
                title = f'{" and ".join(r["id"] for r in own[:2])}, floor plan'
            yield ('Floor plans', e(title), f'Scale 1:{scale} on A3. Sizes in {"feet and inches" if house.us else "metres"}. Dashed lines are roof edges above.',
                   f'<div class="side" style="grid-template-columns:1fr 68mm;gap:6mm"><div class="mid" style="height:{HIGH + 3}mm">{svg}</div><div style="padding-top:8mm">{listed}<p class="soft" style="margin-top:5mm;font-size:3.4mm">W and D number the windows and doors, listed on their own sheet.{"" if n else " A and B mark where the sections are cut and which way they look."}{" Walls show their layers, with insulation in gold." if scale <= 75 else ""}</p></div></div>', f'{size:.0f} m²<small>floor inside the walls</small>')
    floors = levels(main)
    tops = [i for i, (z, own) in enumerate(floors) if any(w['level'] == i for w in walked['ways'])]
    if tops:
        wide = (WIDE - 84) / len(tops)
        scale = max(at_best_scale(lambda s, i=i: plan(main, i, s, dims=False, ways=walked), wide - 4, HIGH - 8)[1] for i in tops)
        drawn = ''.join(f'<div class="mid">{plan(main, i, scale, dims=False, ways=walked)}</div>' for i in tops)
        trips = table([['Everyday walk', 'Length'], *([t['name'], f'{t["metres"]:.1f} m'] for t in walked['trips'])]) if walked['trips'] else ''
        narrow = ''.join(f'<li>{p["width"]:.2f} m in {e(p["room"])}, between {e(p["between"][0])} and {e(p["between"][1])}</li>' for p in walked['pinches'])
        yield ('Floor plans', 'Walking through it', f'Ways from the front door, drawn at 1:{scale}. The green band is 0.62 m wide, about the space one person needs.',
               f'<div class="side" style="grid-template-columns:1fr 78mm;gap:6mm"><div style="display:grid;grid-template-columns:repeat({len(tops)},1fr);height:{HIGH - 4}mm;align-items:center">{drawn}</div><div>'
               f'<p><span style="color:#64815f;font-weight:700">Green</span> leads from the front door to every room. <span style="color:#286580;font-weight:700">Dashed blue</span> is the way from bed to toilet at night. <span style="color:#a04426;font-weight:700">Red</span> marks a gap under 0.80 m.</p>{trips}'
               f'<h3 style="margin-top:6mm">Narrow places</h3>' + (f'<ul>{narrow}</ul>' if narrow else '<p>None. Every way is at least 0.80 m wide between furniture and walls.</p>')
               + (f'<h3 style="margin-top:6mm">Without steps</h3>{checks(free)}' if (free := step_free(house, walked)) else '')
               + (f'<h3>No way in</h3><ul>{"".join(f"<li>{e(n)}</li>" for n in walked["unreached"])}</ul>' if walked['unreached'] else '') + '</div></div>', '')
    yield from room_sheets(house, rooms, m, found if fresh else None)
    ways = elevations(main)
    said = 'Heights are above the ground floor. The figure is 1.70 m tall. Light falls at 45° over the left shoulder, so a shadow is as deep as the part that throws it.' + (f' Outside walls are {faced(main)}.' if faced(main) else '')
    sides = [(name, lambda s, way=way: elevation(main, way, s, names)) for name, way in ways]
    all_four, pair = four_up([sides[i] for i in (0, 1, 2, 3)]), two_up(sides[::2])
    if all_four and (all_four[0] <= 100 or all_four[0] <= pair[0]):
        yield 'Outside', 'Four sides', f'Scale 1:{all_four[0]} on A3. {said}', all_four[1], ''
    else:
        for own in (sides[::2], sides[1::2]):
            scale, body = two_up(own)
            yield 'Outside', ' and '.join([own[0][0], own[1][0].lower()]) + ' side', f'Scale 1:{scale} on A3. {said}', body, ''
    lines = cuts(main)[:2]
    scale, body = two_up([(f'Section {"AB"[i]}–{"AB"[i]}', lambda s, c=c: section(main, c, s)) for i, c in enumerate(lines)]) if len(lines) > 1 else (100, f'<div class="mid" style="height:{HIGH}mm">{at_best_scale(lambda s: section(main, lines[0], s), WIDE, HIGH)[0]}</div>') if lines else (0, '')
    if lines:
        yield 'Sections', 'Cut through', f'Scale 1:{scale} on A3. Every cut part shows its layers, with insulation in gold. Foundations are not drawn, since an engineer has to size them.', body, ''
    used = {r['id'] for r in rooms['rooms']}
    rest = [i for i, v in enumerate(m['views']) if i not in seen and not any(v['name'] == n or v['name'].startswith(n + ', ') for n in used)][:6]
    if len(rest) > 1:
        yield 'Outside', 'More views', 'Pictures from the same model as the drawings. Sun as on 21 June at 15:00.', '<div class="shots">' + ''.join(f'<figure>{still(i, 1000, 780)}<figcaption>{e(m["views"][i]["name"])}</figcaption></figure>' for i in rest) + '</div>', ''
    times = [(5, 18, '21 June, 09:00'), (5, 26, '21 June, 13:00'), (5, 36, '21 June, 18:00'), (11, 19, '21 December, 09:30'), (11, 24, '21 December, 12:00'), (11, 29, '21 December, 14:30')]
    yield 'Sun and warmth', 'Sun and shade', 'The same view in high summer and midwinter. Times follow the sun, so noon is when it stands highest.', '<div class="shots">' + ''.join(
        f'<figure>{still(0, 1000, 780, month, half)}<figcaption>{when}</figcaption></figure>' for month, half, when in times) + '</div>', ''
    if summary:
        first, last = house.day
        reach = [float(r[4]) for r in rows_of(folder, 'sensors.csv')[1:]]
        svg, _ = at_best_scale(lambda s: plan(house, 0, s, dims=False, reach=np.array(reach)), WIDE - 130, HIGH - 8)
        yield ('Sun and warmth', 'Daylight', f'How much of the time from {first:g}:00 to {last:g}:00 daylight alone is enough, over a year. Each dot is a measuring point.',
               f'<div class="side"><div><div class="mid" style="height:{HIGH - 10}mm">{svg}</div><p class="key soft"><i style="background:#35475a;margin-left:0"></i>never<i style="background:#e0a93a"></i>always</p></div><div>{table(rows_of(folder, "daylight.csv"), ["Room or task", "Goal lx", "Median lx", "At goal h"])}<p class="soft" style="margin-top:3mm">Out of {summary["hours"]:,} hours.</p>{standard_light(folder)}</div></div>', '')
        zone = {house.rooms[i]['id']: z['name'] for z in house.envelope['zones'] for i in z['rooms']}
        hours = np.array([summary['room_hours_above_26'][zone[r['id']]] for r in house.rooms], float)
        svg, _ = at_best_scale(lambda s: plan(house, 0, s, dims=False, hours=hours), WIDE - 130, HIGH - 8)
        yield ('Sun and warmth', 'Warm hours', 'Hours above 26°C in each room over the year, without cooling. Darker means more.',
               f'<div class="side"><div class="mid" style="height:{HIGH - 6}mm">{svg}</div><div>{table(rows_of(folder, "rooms.csv"), ["Room", "Heating kWh", "Coldest °C", "Peak °C", "Above 26°C h"])}</div></div>', '')
        chart, listed = month_chart(folder)
        loss = m['facts']['losses']
        total, most = sum(loss.values()), max(loss.values())
        bars = ''.join(f'<div class="bar"><span>{k}</span><i style="width:{100 * v / most:.1f}%"></i><b>{v:.0f} W/K</b></div>' for k, v in loss.items())
        yield ('Sun and warmth', 'Heat through the year', 'Heat the rooms need each month, and sun that comes in through the windows, in kWh.',
               f'<div class="side"><div><p class="key" style="margin-bottom:4mm"><i style="background:{HEAT};margin-left:0;border-radius:.6mm"></i>Heating<i style="background:{SUN};border-radius:.6mm"></i>Sun through windows</p>{chart}<h3 style="margin-top:8mm">Heat lost for each degree colder outside</h3>{bars}</div><div>{listed}</div></div>', f'{found["heating"]:,} kWh<small>heating in a year</small>')
        cases, windows = rows_of(folder, 'cases.csv'), rows_of(folder, 'windows.csv')
        yield ('Sun and warmth', 'What each choice is worth', 'The first row is the design. Each other row changes one thing. The warmest heated room is shown.',
               f'<div class="two"><div><h3>Choices</h3>{choice_bars(cases)}</div><div><h3>Sun through each window</h3>{table([windows[0], *sorted(windows[1:], key=lambda r: -float(r[4]))[:22]], ["Window", "Room", "Faces", "Glass m²", "Year kWh"])}</div></div>', '')
    facts, worked = gather(house, folder, systems or check_systems({}), prices, bool(fresh))
    yield from service_sheets(house, worked, facts)
    loss = m['facts']['losses']
    total, most = sum(loss.values()), max(loss.values())
    bars = ''.join(f'<div class="bar"><span>{k}</span><i style="width:{100 * v / most:.1f}%"></i><b>{v:.0f} W/K</b></div>' for k, v in loss.items())
    listed = [(label, f'{amount:,.0f} {UNITS[unit]}' if unit != 'each' else f'{amount:,.0f}', covers) for label, amount, unit, covers in quantities(house).values()]
    third = -(-len(listed) // 3)
    # One figure for the coldest day in the whole study: the one worked out room by room, when there is one.
    load = worked.get('load') if worked else None
    on_coldest = (f'With {load["cold"]:.0f}°C outside that comes to {load["W"] / 1000:.1f} kW for the whole house, room by room. The ground stays warmer than the air, so the floor loses less than the sum suggests.' if load
                  else f'At −10°C outside and 20°C inside that is at most {total * .03:.1f} kW, before sun and people help.').replace(' -', ' −')
    amounts = '<h3 style="margin-top:5mm">How much of each, measured from the drawings</h3><div class="cols" style="border:0;padding:0">' + ''.join(
        '<table style="align-self:start"><tbody>' + ''.join(f'<tr><td>{e(a)}</td><td style="white-space:nowrap">{e(b)}</td></tr>' for a, b, _ in listed[i:i + third]) + '</tbody></table>' for i in range(0, len(listed), third)) + '</div>'
    yield 'Construction', 'What it is made of', 'Layers at 1:10, inside to outside, where the heat goes, and amounts for a first talk with a builder.', f'<div class="side"><div class="made">{layer_sheet(house, m)}</div><div><h3>Heat lost for each degree colder outside</h3>{bars}<p class="soft" style="margin-top:3mm">{on_coldest}</p></div></div>{amounts}', f'{total:.0f} W/K<small>in all</small>'
    gains = {r[0]: float(r[4]) for r in rows_of(folder, 'windows.csv')[1:]} if fresh else None
    scale, body = opening_sheet(house, gains)
    yield 'Construction', 'Windows and doors', f'Seen from outside at 1:{scale}. Numbers match the plans and the four sides. Sizes are of the opening in the wall, for a first quote.', body, ''
    yield 'Construction', 'Sizes and areas', 'Read off the drawings, for comparing this house with others and for a first talk with an engineer.', size_sheet(house), ''
    if prices:
        result = estimate(house, prices)
        if result['rows'] or result['whole']:
            yield ('Cost', 'What it might cost', f'Amounts come from the drawings and prices from the price file{" for " + e(result["region"]) if result["region"] else ""}. Expect quotes to differ.', cost_sheet(result), '')
    if rows:
        yield ('Local rules', 'Sizes and local rules', f'Compared with: {e(SETS[local["based_on"]]["name"] if local["based_on"] in SETS else "the rules given for this place")}. This compares sizes only. It is not a permit check.', rule_sheet(rows, local), '')
    # Only once someone has answered something. Files alone would make a page that says what the others show.
    if checklist and not local['skipped'] and any(r['kind'] != 'from the files of the house' for r in checklist if r['state'] != 'open'):
        for i, body in enumerate(plot_sheets(checklist)):
            yield 'The plot', 'What is known about the plot' + (', continued' if i else ''), 'Collected before and while drawing. The drawings, light and heat take the ground as level.', body, ''
    settle = decisions(house, rooms, rows, local)
    listed = '<table class="words{}"><thead><tr><th style="width:62mm">About</th><th>What to settle</th><th style="width:86mm">Who can help</th></tr></thead><tbody>' + ''.join(f'<tr><td>{e(a)}</td><td>{e(b)}</td><td>{e(c)}</td></tr>' for a, b, c in settle) + '</tbody></table>'
    # A short list shares its sheet with the notes that follow.
    together = len(settle) <= 6
    if not together:
        yield 'Next', 'What to decide next', 'Points this study raises, and who can help with each.', listed.format(' roomy'), ''
    h = house.heat
    notes = [e(n) for n in house.envelope['notes']]
    said = [f'Rooms are kept at {h["heat_to"]:g}°C or warmer.', f'Fresh air changes {h["air_changes"]:g} times an hour, with {100 * h["heat_recovery"]:.0f}% of its heat recovered.',
            f'Air leaks add {h["leakage"]:g} changes an hour.', f'Junctions between parts add {h["thermal_bridges"]:g} W/K for each square metre of outer surface.',
            f'Windows are opened when a room passes {h["open_above"]:g}°C and it is cooler outside.']
    if isinstance(house.data.get('insulation', 'good'), str):
        u = LEVELS[house.data.get('insulation', 'good')]
        said.append(f'Insulation aims at U-values of {u["wall"]:g} for walls, {u["roof"]:g} for the roof and {u["floor"]:g} for the ground floor, unless a construction says otherwise.')
    if not fresh:
        notes.insert(0, 'The simulated year is left out because the house changed after the last run. Run a year again to add it.' if found else 'No year has been simulated yet, so there are no sheets for daylight and warmth.')
    yield 'Next', 'What comes next' if together else 'Read this before you rely on it', 'This is a concept study for comparing ideas. It does not replace an architect, an engineer or an energy assessor.', (f'<h3>What to settle, and with whom</h3>{listed.format("")}<div style="height:9mm"></div>' if together else '') + f'''<div class="two"><div><h3>Assumed</h3><ul>{"".join(f"<li>{e(x)}</li>" for x in said)}</ul>
<h3>Worth checking</h3><ul>{"".join(f"<li>{n}</li>" for n in notes) or "<li>Nothing stood out in the construction.</li>"}</ul></div><div><h3>Not covered</h3><ul><li>Structure, foundations, soil and snow or wind loads.</li><li>Fire safety and escape routes{", beyond window sizes" if any(r["key"].startswith("escape") for r in rows) else ""}.</li><li>Zoning, and {"any rule not listed under local rules" if rows else "local building rules"}.</li><li>Moisture inside walls and roofs.</li><li>Sizes of heating, ventilation, water and electrical systems.</li></ul>
<h3>Good next steps</h3><ul><li>Walk through the plan with everyone who will live there.</li><li>Ask the local planning office what the plot allows.</li><li>Have an engineer look at long spans, large openings and the ground.</li><li>Take the study to an architect as a clear brief.</li></ul></div></div>''', ''


def document(house, folder, prices=None, local=None, systems=None, checklist=None):
    m = model(house)
    found = results(house, folder)
    facts = [('Heated floor', f'{m["facts"]["floor_m2"]:.0f} m²'), ('Rooms', m['facts']['rooms']), ('Windows', f'{m["facts"]["glass_m2"]:.0f} m²')]
    if found and not found['stale']:
        facts.append(('Heating a year', f'{found["heating"]:,} kWh'))
    drawn = list(sheets(house, folder, prices, local, systems, checklist))
    first = {}
    for i, sheet in enumerate(drawn, 2):
        first.setdefault(sheet[0], i)
    contents = '<ol class="contents">' + ''.join(f'<li><span>{e(k)}</span><b>{i}</b></li>' for k, i in first.items()) + '</ol>'
    # The same house file always gives the same stamp, so two prints can be told apart.
    stamp = hashlib.sha256(json.dumps(house.data, sort_keys=True).encode()).hexdigest()[:6]
    today = datetime.date.today()
    made = f'{today.day} {today:%B %Y}'
    out = [f'<section class="sheet cover">{still(0, 1500, 1558)}<div><h1>{e(house.name)}</h1><p class="lead">A concept study: plans, rooms, light, warmth and next steps</p>{contents}<dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)}</dl><p style="margin:8mm 0 0;font-size:3.1mm;color:#cfdcd2">{made}. House file {stamp}</p></div></section>']
    for i, (chapter, title, lead, body, figure) in enumerate(drawn, 2):
        out.append(f'<section class="sheet"><header><span>{e(house.name)}</span><span>{chapter}</span></header><h2>{title}</h2><p class="lead">{lead}</p>{f"""<div class="sum">{figure}</div>""" if figure else ""}{body}<footer><span>Concept study, not for construction</span><span>{made}. House file {stamp}</span><span>{i} of {len(drawn) + 1}</span></footer></section>')
    out = ''.join(out)
    if house.us:
        # Only what people read. Tags and their sizes stay as they are.
        out = re.sub(r'>[^<>]+<', lambda t: words(t[0]), out)
    data = json.dumps(m, ensure_ascii=False).replace('<', '\\u003c')
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{e(house.name)}, concept study</title><style>{STYLE}</style>{out}<div id="dark" style="position:absolute;width:0;height:0;overflow:hidden"></div>'
            f'<script type="application/json" id="model">{data}</script><script>{(WEB / "three.js").read_text(encoding="utf-8")}</script><script>{(WEB / "view.js").read_text(encoding="utf-8")}</script>{sketch_of(house)}<script>{SCRIPT}</script></html>')


def browser():
    """An installed browser that can print without a window."""
    if os.environ.get('HOUSEPLAN_BROWSER'):
        return os.environ['HOUSEPLAN_BROWSER']
    if sys.platform == 'darwin':
        places = [f'{root}/{a}.app/Contents/MacOS/{a}' for root in ('/Applications', str(Path.home() / 'Applications')) for a in ('Google Chrome', 'Chromium', 'Microsoft Edge', 'Brave Browser')]
    elif os.name == 'nt':
        roots = [os.environ.get(k, '') for k in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA')]
        places = [str(Path(r) / p) for r in roots if r for p in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe', 'Chromium/Application/chrome.exe')]
    else:
        places = [shutil.which(n) or '' for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge', 'brave-browser')]
    return next((p for p in places if p and Path(p).is_file()), None)


def make(house, folder, out, prices=None, local=None, systems=None, checklist=None):
    """Write the PDF, or the page to print when no browser is found. Returns the file made."""
    out = Path(out)
    text, tool = document(house, Path(folder), prices, local, systems, checklist), browser()
    if not tool or out.suffix == '.html':
        out = out.with_suffix('.html')
        out.write_text(text, encoding='utf-8')
        return out
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        src, made = Path(temp) / 'study.html', Path(temp) / 'study.pdf'
        src.write_text(text, encoding='utf-8')
        # Its own profile keeps the user's browser, tabs and history out of this.
        call = [tool, '--headless=new', f'--user-data-dir={temp}/profile', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-background-networking',
                '--enable-unsafe-swiftshader', '--no-pdf-header-footer', f'--print-to-pdf={made}', src.as_uri()]
        try:
            done = subprocess.run(call, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=PATIENCE)
        except subprocess.TimeoutExpired:
            raise HouseError('The browser took too long to print the study') from None
        if not made.exists() or made.stat().st_size < 1000:
            raise HouseError(f'The browser could not print the study. {done.stderr.strip()[-300:]}')
        shutil.copyfile(made, out)
    return out

"""Turn a solved year into tables and a one-page report that opens offline."""
import calendar
import csv
import html
import json
import math

import numpy as np

from .fabric import PLACE
from .drawing import plan, spread
from .model import levels
from .rooms import use as purpose

COMPASS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW']
WARM = 26
FILES = ['index.html', 'summary.json', 'daylight.csv', 'months.csv', 'sensors.csv', 'windows.csv', 'rooms.csv', 'cases.csv', 'constructions.csv', 'hourly.csv']
PLACES = {'outside': 'Outside', 'ground': 'Ground', 'neighbour': 'Neighbour'}


def facing(normal):
    return COMPASS[round(math.degrees(math.atan2(normal[0], normal[1])) / 45) % 8]


def write_csv(folder, name, head, rows):
    with open(folder / name, 'w', encoding='utf-8-sig', newline='') as f:
        out = csv.writer(f)
        out.writerow(head)
        out.writerows(rows)


def table(head, rows):
    def cell(v, tag):
        wrap = ' class="words"' if isinstance(v, str) and len(v) > 30 else ''
        return f'<{tag}{wrap}>{html.escape(f"{v:,}" if isinstance(v, (int, float)) else str(v))}</{tag}>'
    return ('<div class="scroll"><table><thead><tr>' + ''.join(cell(v, 'th') for v in head) + '</tr></thead><tbody>'
            + ''.join('<tr>' + ''.join(cell(v, 'td') for v in r) + '</tr>' for r in rows) + '</tbody></table></div>')


def chart(w, start, lines):
    """A week of temperatures as lines, with a pointer that reads out each hour."""
    left, right, top, bottom, wide, high = 44, 118, 14, 30, 1000, 300
    values = np.array([v[start:start + 168] for _, v, _ in lines])
    lo, hi = 5 * math.floor(min(values.min(), WARM - 2) / 5), 5 * math.ceil(max(values.max(), WARM + 1) / 5)
    x = left + (np.arange(168) + .5) / 168 * (wide - left - right)

    def y(v):
        return top + (hi - v) / (hi - lo) * (high - top - bottom)
    out = [f'<svg class="line" viewBox="0 0 {wide} {high}" role="img" aria-label="Temperatures through the hottest week">']
    for v in range(lo, hi + 1, 5):
        out.append(f'<line class="grid" x1="{left}" x2="{wide - right}" y1="{y(v):.1f}" y2="{y(v):.1f}"/><text class="tick side" x="{left - 8}" y="{y(v) + 4:.1f}">{v}°</text>')
    out.append(f'<line class="limit" x1="{left}" x2="{wide - right}" y1="{y(WARM):.1f}" y2="{y(WARM):.1f}"/>')
    for d in range(7):
        m, day, _ = w.dates[start + 24 * d]
        out.append(f'<text class="tick" x="{(x[24 * d + 11] + x[24 * d + 12]) / 2:.0f}" y="{high - 8}">{day} {calendar.month_abbr[m]}</text>')
    ends = [y(v[-1]) for v in values]
    if len(ends) == 2 and abs(ends[0] - ends[1]) < 18:
        middle, order = sum(ends) / 2, 1 if ends[0] >= ends[1] else -1
        ends = [middle + 9 * order, middle - 9 * order]
    for (name, _, colour), v, end in zip(lines, values, ends):
        out.append(f'<polyline fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round" points="' + ' '.join(f'{a:.1f},{y(b):.1f}' for a, b in zip(x, v)) + '"/>')
        out.append(f'<circle cx="{x[-1] + 9:.1f}" cy="{end:.1f}" r="4" fill="{colour}"/><text class="name" x="{x[-1] + 18:.1f}" y="{end + 4:.1f}">{html.escape(name if len(name) < 15 else name[:13] + "…")}</text>')
    out.append(f'<line class="cross" y1="{top}" y2="{high - bottom}"/><rect class="catch" x="{left}" y="0" width="{wide - left - right}" height="{high}" fill="transparent"/></svg>')
    data = dict(left=left, right=right, wide=wide, names=[n for n, _, _ in lines], values=np.round(values, 1).tolist(),
                hours=[f'{d} {calendar.month_abbr[m]}, {h - 1:02d}:30' for m, d, h in w.dates[start:start + 168].tolist()])
    return '<div class="scroll"><div class="week">' + ''.join(out) + f'<div class="tip" hidden></div></div></div><script type="application/json" id="week">{json.dumps(data).replace("<", "&lt;")}</script>'


SCRIPT = """<script>(()=>{const d=JSON.parse(document.getElementById('week').textContent),box=document.querySelector('.week'),svg=box.querySelector('svg'),tip=box.querySelector('.tip'),line=svg.querySelector('.cross');
svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),k=d.wide/r.width,x=(e.clientX-r.left)*k,w=d.wide-d.left-d.right,i=Math.max(0,Math.min(167,Math.floor((x-d.left)/w*168))),at=d.left+(i+.5)/168*w;
line.setAttribute('x1',at);line.setAttribute('x2',at);line.style.opacity=1;tip.hidden=false;tip.textContent=d.hours[i]+d.names.map((n,j)=>'\\n'+n+' '+d.values[j][i].toFixed(1)+'°C').join('');
tip.style.left=Math.min(r.width-tip.offsetWidth,at/k+12)+'px'});svg.addEventListener('pointerleave',()=>{tip.hidden=true;line.style.opacity=0})})()</script>"""


def storeys(house, **shades):
    """A plan of each storey, sized for the page."""
    low, high = spread(house)
    scale = max(60, 1000 * float(max(high - low)) / 190)
    return ''.join(plan(house, i, scale, dims=False, **shades) for i, (_, rooms) in enumerate(levels(house)) if i == 0 or sum(house.rooms[r]['area'] for r in rooms) > 9)


# EN 17037, table A.1, for windows in walls: lux over half the floor, and lux over 95% of it, through half the daylight hours.
DAYLIGHT = (('high', 750, 500), ('medium', 500, 300), ('minimum', 300, 100))
BRIGHT = 4380  # hours that count as daylight, those with the most light from the sky


def daylight_level(lux, diffuse):
    """The EN 17037 level a room reaches from hourly light at its points, and the light it gets, as (level, half, nearly all)."""
    bright = np.argsort(-diffuse, kind='stable')[:BRIGHT]
    # For each hour, the light that half of the points pass, and the light that 95% pass. Then what holds for half the hours.
    half, most = (float(np.median(np.quantile(lux[:, bright], q, axis=0))) for q in (.5, .05))
    return next((name for name, a, b in DAYLIGHT if half >= a and most >= b), 'below minimum'), half, most


def write(folder, house, w, solved, runs, bridges):
    e = html.escape
    diffuse, tubes, direct, gains = (solved[k] for k in ('diffuse', 'tubes', 'direct', 'gains'))
    lux = diffuse + tubes + direct
    wobble = solved['wobble']
    if not np.isfinite(lux).all() or lux.min() < -.005:
        raise ArithmeticError('Light levels are not valid')
    first, last = house.day
    work = (w.hour >= first) & (w.hour < last)
    hours, month = int(work.sum()), w.dates[:, 0]
    south = house.site['latitude'] < 0
    summer, winter = np.isin(month, [12, 1, 2] if south else [6, 7, 8]), np.isin(month, [6, 7, 8] if south else [12, 1, 2])
    warm_name, cold_name = ('Dec–Feb', 'Jun–Aug') if south else ('Jun–Aug', 'Dec–Feb')

    names = np.array([s[0] for s in house.sensors])
    day_rows, month_rows, medians, dim, reach = [], [], [], [], np.zeros(len(names))
    for name in dict.fromkeys(names):
        own, goal = names == name, house.goals[name]
        middle = np.median(lux[own], 0)
        medians.append(middle)
        strong = (direct[own] > 1000).mean(0) >= .1
        good = int((work & (middle >= goal)).sum())
        extra = good - int((work & (np.median(lux[own] - tubes[own], 0) >= goal)).sum())
        either = [int((work & (np.median(lux[own] + d * wobble[own], 0) >= goal)).sum()) for d in (1, -1)]
        reach[own] = (lux[own][:, work] >= goal).mean(1)
        day_rows.append([name, int(own.sum()), goal, round(float(np.median(middle[work]))), good, math.ceil(max(abs(v - good) for v in either)), extra,
                         int((strong & (w.hour < 10)).sum()), int((strong & (w.hour >= 16)).sum())])
        if good < hours / 2:
            dim.append(name)
        for m in range(1, 13):
            use = work & (month == m)
            month_rows.append([name, m, int(use.sum()), round(float(np.median(middle[use]))), int((use & (middle >= goal)).sum())])
    # The standard is for rooms people spend time in, at the height of a table.
    levels_, use = {}, {r['id'] for r in house.rooms if r['heated'] and .7 <= r['grid_height'] <= .9 and purpose(house, r) not in ('bath', 'toilet', 'hall', 'service')}
    for row in day_rows:
        own = names == row[0]
        level, half, most = daylight_level(diffuse[own] + tubes[own] + direct[own], w.diffuse_lx) if row[0] in use else ('', 0, 0)
        row += [level, round(half) if level else '', round(most) if level else '']
        if level:
            levels_[row[0]] = level
    day_head = ['Room or task', 'Points', 'Goal lx', 'Median lx', 'At goal h', 'Give or take h', 'Added by tubes h', 'Early sun h', 'Late sun h', 'EN 17037', 'Half the floor lx', '95% of the floor lx']
    write_csv(folder, 'daylight.csv', day_head, day_rows)
    write_csv(folder, 'months.csv', ['Room or task', 'Month', 'Hours', 'Median lx', 'At goal h'], month_rows)
    write_csv(folder, 'sensors.csv', ['Room or task', 'X m', 'Y m', 'Height m', 'Share of hours at goal'],
              [(n, round(x, 3), round(y, 3), z, round(float(r), 3)) for (n, x, y, z), r in zip(house.sensors, reach)])

    win_head = ['Window', 'Room', 'Faces', 'Glass m²', 'Year kWh', warm_name, cold_name, 'Shaded by trees, summer', 'Peak W']
    win_rows = [[g['id'], g['room'], facing(g['normal']), round(g['glass_m2'], 2), round(g['kWh'].sum()), round(g['kWh'][summer].sum()),
                 round(g['kWh'][winter].sum()), round((g['bare_kWh'] - g['kWh'])[summer].sum()), round(g['kWh'].max() * 1000)] for g in gains]
    write_csv(folder, 'windows.csv', win_head, win_rows)

    zones, cooled = house.envelope['zones'], house.heat['cooling_kW'] > 0
    warm = np.array([z['heated'] for z in zones])
    base = 'Cooling off' if cooled else 'Design'
    first_run, free = runs['Design'], runs[base]
    hot = runs.get('Hot summer, cooling off' if cooled else 'Hot summer')

    def over(run, limit=WARM):
        return (run['felt'] > limit).sum(0)
    # The room people live in that gets hottest, by hours too warm and then by peak.
    worst = max(np.flatnonzero(warm), key=lambda z: (over(free)[z], free['felt'][:, z].max()))
    case_head = ['Case', 'Warmest room', 'Peak °C', 'Above 26°C h', 'Above 28°C h', 'Heating kWh', 'Cooling kWh']
    case_rows = []
    for name, run in runs.items():
        z = max(np.flatnonzero(warm), key=lambda z: (over(run)[z], run['felt'][:, z].max()))
        case_rows.append([name, zones[z]['name'], round(float(run['felt'][:, z].max()), 1), int(over(run)[z]), int(over(run, 28)[z]), round(float(run['heat'].sum())), round(float(run['cool'].sum()))])
    write_csv(folder, 'cases.csv', case_head, case_rows)
    volume = np.array([z['volume_m3'] for z in zones])
    room_head = ['Room', 'Floor m²', 'Heating kWh', 'Coldest °C', 'Peak °C', 'Above 26°C h', *(['Hot summer h'] if hot else []), 'Busiest airing, air changes']
    room_rows = [[z['name'] + ('' if z['heated'] else ' (unheated)'), round(z['floor_m2'], 1), round(float(first_run['heat'][:, i].sum())), round(float(first_run['felt'][:, i].min()), 1),
                  round(float(free['felt'][:, i].max()), 1), int(over(free)[i]), *([int(over(hot)[i])] if hot else []),
                  round(float(np.quantile(free['vent'][:, i], .999) / 1207 * 3600 / volume[i]), 1)] for i, z in enumerate(zones)]
    write_csv(folder, 'rooms.csv', room_head, room_rows)

    groups = {}
    for f in house.envelope['surfaces']:
        where = f'{f["part"]} to {PLACES[PLACE[f["b"]]].lower()}' if f['b'] < 0 else f['part']
        key = (where, f['name'], f['b'] < 0, round(f['U'], 3), zones[f['a']]['heated'])
        held = sum(d * density * c for _, d, _, density, c in f['layers']) / 3.6e6
        # Only the first 100 mm from a room take part in a day's warming and cooling.
        near = sum(max(0, min(d, .1 - start)) * density * c for start, (_, d, _, density, c) in zip(np.cumsum([0, *(x[1] for x in f['layers'])]), f['layers'])) / 3.6e6 * (1 if f['b'] < 0 else 2)
        text = ', '.join(f'{m.replace("_", " ")} {1000 * d:.0f}' for m, d, *_ in f['layers']) or 'as a U-value'
        row = groups.setdefault(key, [text, 0., 0.])
        row[1] += f['area']
        row[2] += f['area'] * min(near, held)
    part_head = ['Part', 'Construction', 'Layers from inside, mm', 'Area m²', 'U W/m²K', 'Loses W/K', 'Stores kWh/K']
    part_rows = [[k[0].capitalize() + ('' if k[4] else ', unheated'), k[1], text, round(area, 1), k[3], round(area * k[3], 1) if k[2] else '–', round(held, 2)] for k, (text, area, held) in sorted(groups.items(), key=lambda g: not g[0][4])]
    write_csv(folder, 'constructions.csv', part_head, part_rows)
    total = sum((g['kWh'] for g in gains if g['room'] in {house.rooms[i]['id'] for z in zones if z['heated'] for i in z['rooms']}), np.zeros(8760))
    write_csv(folder, 'hourly.csv', ['Month', 'Day', 'Hour', 'Outside C', 'Sun into heated rooms kWh', *(f'{n} lx' for n in dict.fromkeys(names)), 'Heating kWh', 'Cooling kWh',
                                     *(f'{z["name"]} C' for z in zones), *(f'{z["name"]} C, {base.lower()}' for z in zones if cooled)],
              ([int(a), int(b), *r] for (a, b, _), r in zip(w.dates, np.round(np.column_stack(
                  [w.hour, w.air, total, *medians, first_run['heat'].sum(1), first_run['cool'].sum(1), first_run['felt'], *([free['felt']] if cooled else [])]), 2).tolist())))

    heated_m2 = sum(z['floor_m2'] for z in zones if z['heated'])
    peak = int(free['felt'][:, worst].argmax())
    summary = dict(house=house.name, weather=w.place, hours=hours, floor_m2=round(heated_m2, 1), solar_kWh=round(total.sum()),
                   heating_kWh=round(float(first_run['heat'].sum())), below_goal_most_of_the_time=dim, daylight_hours={r[0]: r[4] for r in day_rows}, daylight_level=levels_,
                   room_hours_above_26={z['name']: int(v) for z, v in zip(zones, over(free))}, hours_above_26={r[0]: r[3] for r in case_rows}, peak_C={r[0]: r[2] for r in case_rows})
    (folder / 'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    tallest = max(1e-9, max(total[month == m].sum() for m in range(1, 13)))
    bars = ''.join(f'<div><span>{total[month == m].sum():,.0f}</span><i style="height:{130 * total[month == m].sum() / tallest:.0f}px"></i>{calendar.month_abbr[m]}</div>' for m in range(1, 13))
    hours_free = np.zeros(len(house.rooms))
    for z, v in zip(zones, over(free)):
        hours_free[z['rooms']] = v
    week = max(0, min(8760 - 168, 24 * (peak // 24 - 3)))
    lines = [(zones[worst]['name'], free['felt'][:, worst], '#a04426'), ('Outside', w.air, '#286580')]
    without = ' without cooling' if cooled else ''
    outcome = f'{zones[worst]["name"]} is the warmest heated room' + (f', above 26°C for {over(free)[worst]:,} hours{without}' if over(free)[worst] else f'. It never passes 26°C{without}')
    if hot:
        outcome += f' and for {over(hot)[worst]:,} hours in a summer {house.heat["hot_summer"]:g}°C hotter'
    when = f'{int(w.dates[peak, 1])} {calendar.month_name[int(w.dates[peak, 0])]}, {int(w.hour[peak]):02d}:00'
    body = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(house.name)} · A year in the house</title><style>
:root{{color-scheme:light;--ink:#203c37;--soft:#46625a;--line:#cfd6cb;--paper:#fcfbf6;--mark:#a04426}}
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:1120px;padding:48px 28px 80px;background:var(--paper);color:var(--ink);font:16px/1.55 Arial,"Helvetica Neue",Helvetica,sans-serif;font-variant-numeric:tabular-nums}}
h1,h2,h3,dd{{font-family:Georgia,serif;font-weight:400}}h1{{font-size:clamp(30px,4.5vw,46px);line-height:1.1;margin:0 0 12px;text-wrap:balance}}h2{{font-size:27px;line-height:1.2;margin:64px 0 8px;color:var(--mark)}}p{{max-width:70ch;margin:8px 0 18px}}
.soft,small{{color:var(--soft)}}dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:22px 32px;margin:34px 0;border-top:2px solid var(--ink);padding-top:18px}}dt{{color:var(--soft);font-size:14px}}dd{{margin:2px 0 0;font-size:29px}}
svg{{width:100%;height:auto;max-height:680px;display:block;margin:18px 0}}h3{{font-size:19px;margin:36px 0 4px}}.week{{position:relative;min-width:720px}}svg .grid{{stroke:var(--line)}}svg .limit{{stroke:var(--ink);stroke-width:1}}svg .cross{{stroke:var(--soft);opacity:0}}.tip{{position:absolute;top:22px;background:#fffef9;border:1px solid var(--line);border-radius:6px;padding:7px 10px;font-size:13px;white-space:pre;pointer-events:none}}svg.line text{{font-size:13px;fill:var(--soft)}}svg.line .tick{{text-anchor:middle}}svg.line .side{{text-anchor:end}}svg.line .name{{text-anchor:start;fill:var(--ink)}}
.scroll{{overflow-x:auto;margin:14px 0 26px}}table{{border-collapse:collapse;width:100%;font-size:14px;white-space:nowrap}}th,td{{text-align:right;padding:8px 10px;border-bottom:1px solid var(--line)}}th{{color:var(--soft);font-weight:500}}th:first-child,td:first-child{{text-align:left;padding-left:0}}.words{{white-space:normal;min-width:220px}}
.bars{{display:flex;align-items:end;gap:6px;min-width:520px;margin:20px 0;text-align:center;font-size:13px}}.bars div{{flex:1}}.bars i{{display:block;background:var(--mark);margin:3px 0 5px}}a{{color:var(--mark);margin-right:16px;display:inline-block}}
.key b{{display:inline-block;width:11px;height:11px;border-radius:50%;margin:0 5px 0 14px}}@media print{{body{{padding:0}}h2{{break-after:avoid}}*{{print-color-adjust:exact}}}}
</style><h1>{e(house.name)}: a year in the house</h1>
<p>Hour-by-hour estimates of daylight, sun and temperature for one weather year. Use them to compare design options. They do not certify performance or size equipment.</p>
<dl><div><dt>Heated floor</dt><dd>{heated_m2:.0f} m²</dd></div><div><dt>Heating over the year</dt><dd>{first_run['heat'].sum():,.0f} kWh</dd></div>
<div><dt>Warmest room above 26°C{without}</dt><dd>{over(free)[worst]:,} h</dd></div><div><dt>Hottest indoors{without}</dt><dd>{free['felt'][:, worst].max():.1f}°C</dd></div></dl>
<p class="soft">Weather: {e(w.place)}. Hours are standard time all year. The hottest hour is {when}.</p>
<h2>Where daylight is enough</h2><p>Each dot is a measuring point. Its colour shows how much of the time from {first:02g}:00 to {last:02g}:00 daylight alone reaches the goal set for that room or task.</p>
<p class="soft key"><b style="background:#35475a;margin-left:0"></b>never<b style="background:#e0a93a"></b>always</p>{storeys(house, reach=reach)}
{table(day_head, day_rows)}<p><small>Middle point of each grid, {hours:,} hours in the year. Give or take is how far the count moves between repeat light traces. Early and late sun count hours before 10:00 or from 16:00 when direct sun above 1,000 lx falls on at least a tenth of the points. EN 17037 is the European standard for daylight in buildings. It asks for 300 lx over half the floor and 100 lx over 95% of it, through half of the 4,380 brightest hours. The two last columns show what each room gets then. The points here start {min(r["margin"] for r in house.rooms):.2f} m from the walls and leave out furniture, so read the level as a guide and not as a certificate. {"Expect light to be needed for over half the time in " + e(", ".join(dim)) + "." if dim else "Every room reaches its goal for at least half the time."}</small></p>
<h2>Sun through the glass</h2><p>Heat brought in by the sun each month, in kWh, for all windows of heated rooms. The table lists every window.</p><div class="scroll"><div class="bars">{bars}</div></div>{table(win_head, win_rows)}
<h2>How warm each room gets</h2><p>{e(outcome)}. The plan shows hours above 26°C in each room{without}, and the darker the colour the more there are.</p>{storeys(house, hours=hours_free)}
{table(room_head, room_rows)}<p><small>Temperature as felt, half air and half the surfaces around you.</small></p>
<h3>The hottest week</h3>{chart(w, week, lines)}<p><small>The thin line marks 26°C.</small></p>
<h2>What each choice is worth</h2><p>The first row is the design. The others change one thing at a time. Each row shows its warmest heated room.</p>{table(case_head, case_rows)}
<p><small>Windows that open are used when a room passes {house.heat['open_above']:g}°C and it is cooler outside, day and night. Real use is less tidy, so read the row with windows shut as the other end of the range. Humidity and air layering under high ceilings are not covered.</small></p>
<h2>What the house is made of</h2><p>Heat loss and stored heat follow from the layers. A further {sum(float(v) for v in bridges):.0f} W/K is allowed for junctions. Stores counts the first 100 mm behind each face, about what warms and cools within a day.</p>{table(part_head, part_rows)}
{"".join(f"<p><small>Note: {e(n)}.</small></p>" for n in house.envelope['notes'])}
<h2>Files</h2><p>{''.join(f'<a href="{f.replace(" ", "%20")}">{f}</a>' for f in FILES[1:])}</p>{SCRIPT}</html>'''
    (folder / 'index.html').write_text(body, encoding='utf-8')
    return summary

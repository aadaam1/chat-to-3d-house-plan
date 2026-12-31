"""Command line. Run "python3 -m houseplan --help"."""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

import numpy as np

from . import __version__
from .around import START, around_file, merged, overlay, read_around, tell as tell_around, terrain, trace
from .bim import ifc
from .book import make
from .checklist import checklist_file, known, read_checklist, rows as points, sheet, show as show_checklist, start as start_checklist
from .cost import blank, estimate, price_file, read_prices, show
from .drawing import cuts, elevation, elevations, plan, section, site_plan, tags
from .edit import CLIMATES, furnish, pretty, start, uneven
from .export import dxf, obj
from .facts import gather, read_facts
from .ground import from_words
from .heat import scenarios
from .house import LOOKS, House, HouseError, load
from .light import Tracer, solve
from .local import apply_set, compare as compare_rules, degrees, fetch_weather, local_file, middle, plot_from_corners, plot_from_size, read_local, show as show_place, write_local
from .measure import areas, step_free, write_tables
from .model import levels
from .page import Editor, page, read_sketch
from .pages import browser, fill, inspect, look, photograph, pictures, printed
from .report import FILES, write
from .review import plans, prompts, things
from .rooms import advice, study
from .scan_steps import scan
from .share import clean, names
from .standards import SETS, find, money
from .systems import FUELS, RAIN, SOLAR, WARMTH, people, read_systems, systems_file
from .units import words
from .weather import read, weather_path


# Results go out of date when one of these changes. Drawings and the editor can change freely.
PHYSICS = ('house', 'fabric', 'heat', 'light', 'scene', 'weather', 'report')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(house):
    """Everything the results depend on: the house, its weather and this code."""
    code = b''.join((Path(__file__).parent / f'{n}.py').read_bytes() for n in PHYSICS)
    data = {k: v for k, v in house.data.items() if k not in LOOKS}
    return dict(house=digest(json.dumps(data, sort_keys=True).encode()), weather=digest(weather_path(house).read_bytes()), code=digest(code))


def changed(house, folder):
    """What differs between the results in a folder and the house now. Empty when they match."""
    try:
        record = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        out = [k for k, v in fingerprint(house).items() if record['inputs'].get(k) != v]
        return out + [f for f in FILES if not (folder / f).is_file() or digest((folder / f).read_bytes()) != record['outputs'].get(f)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ['no complete results yet']


def check(house):
    zones, surfaces = house.envelope['zones'], house.envelope['surfaces']
    print(f'{house.name}: {len(house.rooms)} rooms, {len(house.walls)} walls, {len(house.openings)} openings, {len(house.sensors)} light points')
    print(f'Heated floor {sum(z["floor_m2"] for z in zones if z["heated"]):.1f} m², volume {sum(z["volume_m3"] for z in zones if z["heated"]):.0f} m³')
    a = areas(house)
    print(f'With walls {a["gross"]:.1f} m², built volume {a["built"]:.0f} m³, outer surface {a["compact"]:.2f} m² for each m³ of heated air')
    for part in ('wall', 'roof', 'floor', 'window', 'door'):
        own = [f for f in surfaces if f['part'] == part and f['b'] < 0 and zones[f['a']]['heated']]
        area = sum(f['area'] for f in own)
        if area:
            print(f'  {part:8}{area:7.1f} m²   average U {sum(f["area"] * f["U"] for f in own) / area:.2f}')
    for z in zones:
        if len(z['rooms']) > 1:
            print(f'  Shared air: {", ".join(house.rooms[i]["id"] for i in z["rooms"])}')
    for note in house.envelope['notes']:
        print(f'  Note: {note}')
    for o in house.openings:
        if not o.rooms:
            print(f'  Note: {o.kind} {o.id} touches no room')
    for name, tops in uneven(house):
        print(f'  Note: window and door tops on {name} differ: {", ".join(f"{t:.2f}" for t in tops)} m')
    for r in house.rooms:
        if not any(r['id'] in o.rooms for o in house.openings):
            print(f'  Note: {r["id"]} has no window or door')


def tell(house):
    """Prints in feet when the house is for a place that uses them."""
    return (lambda text: print(words(text))) if house.us else print


def rooms(house, everything):
    """How each room works, the ways through the house, and the points to look at."""
    found, print = study(house), tell(house)
    signs = dict(good='ok   ', tight='tight', poor='FIX  ', note='note ')
    for r in found['rooms']:
        shown = [c for c in r['checks'] if everything or c['mark'] in ('tight', 'poor')]
        print(f'{r["id"]}, {r["area"]:.1f} m²' + ('' if shown else ': nothing to fix'))
        for c in shown:
            print(f'  {signs[c["mark"]]} {c["text"]}')
    print('The house as a whole')
    for c in found['house']:
        print(f'  {signs[c["mark"]]} {c["text"]}')
    for t in found['walk']['trips']:
        print(f'  walk  {t["name"]}: {t["metres"]:.1f} m')
    if free := step_free(house, found['walk']):
        print('Without steps, by rules of thumb')
        for c in free:
            print(f'  {signs[c["mark"]]} {c["text"]}')


def cost(house, args):
    path = args.prices or price_file(args.house)
    if args.template:
        out = args.prices or args.house.with_name(f'{args.house.stem} prices.json')
        here = read_local(args.house)
        place = args.region or ', '.join(v for v in (here['region'], here['country']) if v)
        data, old = blank(house, place, args.currency or money(here['country']) or 'EUR'), read_prices(out) if out.exists() else None
        if old:
            # Keep every price already there and add only what is new.
            data.update({k: v for k, v in old.items() if k != 'items'})
            data['region'] = args.region or data['region'] or place
            data['items'] = {k: old['items'].get(k, v) for k, v in data['items'].items()} | {k: v for k, v in old['items'].items() if k not in data['items']}
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        need = [k for k, v in data['items'].items() if v['low'] is None]
        print(f'{out}\n{len(need)} of {len(data["items"])} prices to fill in: {", ".join(need)}' if need else f'{out}\nEvery item has a price')
        return
    if not path:
        raise HouseError(f'there is no price file yet. Start one with: houseplan cost "{args.house}" --template')
    result = estimate(house, read_prices(path))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else show(result))


def run(house, folder, fresh=False, quick=False, say=lambda text: print(text, flush=True)):
    before = fingerprint(house)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        temp = Path(temp)
        weather = read(house)
        tracer = Tracer(temp)
        solved = solve(tracer, house, weather, folder / '.cache', fresh, quick=quick, say=say)
        say('Stepping through the year…')
        runs, bridges = scenarios(house, weather, solved)
        summary = write(temp, house, weather, solved, runs, bridges)
        if fingerprint(house) != before:
            raise HouseError('The weather or code changed during the run. Run it again')
        record = dict(inputs=before, outputs={f: digest((temp / f).read_bytes()) for f in FILES}, version=__version__, quick=quick, radiance=tracer.version,
                      numpy=np.__version__, created=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'))
        (temp / 'manifest.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        # The manifest goes last, so an interrupted run is never taken for a finished one.
        for f in [*FILES, 'manifest.json']:
            os.replace(temp / f, folder / f)
    return summary


def compare(old, new):
    a, b = (json.loads((Path(p) / 'summary.json').read_text(encoding='utf-8')) for p in (old, new))
    if a['weather'] != b['weather'] or a['hours'] != b['hours']:
        print('Note: weather or hours differ, so part of any change comes from that')
    for key in ('floor_m2', 'solar_kWh', 'heating_kWh'):
        print(f'{key:34}{a[key]:>10,}{b[key]:>10,}{b[key] - a[key]:>+10,.4g}')
    for key in ('daylight_hours', 'room_hours_above_26', 'hours_above_26', 'peak_C'):
        print(f'\n{key.replace("_", " ")}')
        for name in dict.fromkeys([*a.get(key, {}), *b.get(key, {})]):
            x, y = a.get(key, {}).get(name), b.get(key, {}).get(name)
            print(f'  {name:32}{x if x is not None else "–":>10}{y if y is not None else "–":>10}' + (f'{y - x:>+10.4g}' if None not in (x, y) else ''))


def new(args):
    """Write a first house file to change from there."""
    if args.house.exists():
        raise HouseError(f'{args.house} already exists. Choose another name')
    if args.house.suffix != '.json':
        raise HouseError('The house file needs a name that ends in .json')
    cold, hot = abs(args.latitude) > 58, abs(args.latitude) < 24
    climate = args.climate or ('cold' if cold else 'hot' if hot else 'warm' if abs(args.latitude) < 40 else 'temperate')
    data = start(args.name or args.house.stem.replace('-', ' ').capitalize(), args.shape, args.length, args.depth, args.roof, args.pitch, args.latitude, args.longitude, args.weather, args.storeys, climate, not args.empty)
    House(data, args.house.parent)
    args.house.write_text(pretty(data), encoding='utf-8')
    print(args.house)


def place(args, house):
    """Set or show where the house stands, its plot and the local rules."""
    local, data = read_local(args.house), None
    before = json.dumps(local, sort_keys=True)
    if args.skip:
        local.update(skipped=True, rules={}, based_on='')
    if args.country is not None or args.region is not None:
        local['country'], local['region'] = args.country if args.country is not None else local['country'], args.region if args.region is not None else local['region']
        local['skipped'] = False
        known = find(local['country'], local['region'])
        if not args.rules and known and (not local['rules'] or local['based_on']):
            apply_set(local, known)
        elif not args.rules and not known:
            print(f'No starting rules are known for {local["region"] or local["country"]}. Give a document, or choose a set with --rules.')
    if args.rules == 'none':
        local.update(rules={}, based_on='')
    elif args.rules:
        apply_set(local, args.rules)
    if args.units:
        local['units'] = args.units
    at = degrees(args.at) if args.at else None
    if args.corners:
        local['plot'], centre = {}, None
        local['plot']['outline'], centre = plot_from_corners(house, [degrees(c, 'corners') for c in args.corners.split(';') if c.strip()])
        at = at or centre
    elif args.plot:
        local['plot'] = dict(outline=plot_from_size(house, args.plot))
    if args.falls:
        local['terrain'] = from_words(house, args.falls, middle(house))
    if at:
        data = json.loads(json.dumps(house.data))
        # A tenth of a degree is about 10 km, plenty for the sun and the weather.
        data['site']['latitude'], data['site']['longitude'] = round(at[0], 1), round(at[1], 1)
        house = House(data, args.house.parent)
    if args.get_weather:
        out = args.house.with_name(f'{args.house.stem} weather.epw')
        if out.exists():
            raise HouseError(f'{out.name} already exists. Move it away first')
        print(f'Asking the European Commission\'s PVGIS service for a typical year at {house.site["latitude"]:.1f}, {house.site["longitude"]:.1f}. Nothing else is sent.')
        fetch_weather(house, out)
        data = data or json.loads(json.dumps(house.data))
        data['site']['weather'] = out.name
        try:
            house = House(data, args.house.parent)
            read(house)
        except HouseError:
            out.unlink()
            raise
    if json.dumps(local, sort_keys=True) != before:
        write_local(args.house, local)
    if data:
        args.house.with_name(f'{args.house.stem}.before.json').write_bytes(args.house.read_bytes())
        args.house.write_text(pretty(data), encoding='utf-8')
        print(f'Saved in {args.house}. The file as it was is in {args.house.stem}.before.json')
    house.us = local['units'] == 'us'
    if args.json:
        print(json.dumps(dict(place=dict(country=local['country'], region=local['region']), based_on=local['based_on'], rules=compare_rules(house, local)), ensure_ascii=False, indent=2))
    else:
        tell(house)(show_place(house, local, price_file(args.house)))


def review(args, house):
    """Everything someone needs to look at a plan with fresh eyes."""
    out = args.output or args.house.with_name(f'{args.house.stem} review')
    out.mkdir(parents=True, exist_ok=True)
    (out / 'what stands where.md').write_text(things(house), encoding='utf-8')
    made = [photograph(drawn, out / name) for name, drawn in plans(house)]
    try:
        made += pictures(house, out, wide=1500, high=1000)
    except HouseError as err:
        print(f'No 3D pictures: {err}')
    print('\n'.join(str(p) for p in made))
    print(f'{out / "what stands where.md"}\nLook at the pictures first, then answer the questions at the top of that file. skills/house-review/SKILL.md says how.')


def around(args, house):
    """Neighbours and trees from a traced picture, put into the house file."""
    file = around_file(args.house)
    if args.template:
        if file.exists():
            raise HouseError(f'{file.name} already exists')
        file.write_text(json.dumps(START, indent=2) + '\n', encoding='utf-8')
        print(f'{file}\nHOUSE-FILE.md says what goes in it, and skills/house-surroundings/SKILL.md how to read a picture.')
        return
    if not file.exists() and house.neighbours:
        tell(house)(tell_around(house))
        return
    traced = read_around(args.house)
    near, trees, plot, notes, picture = trace(house, traced)
    data, written = merged(house, traced, near, trees)
    new = House(data, args.house.parent)
    new.us = house.us
    if not args.check:
        if data != house.data:
            args.house.with_name(f'{args.house.stem}.before.json').write_bytes(args.house.read_bytes())
            args.house.write_text(pretty(data), encoding='utf-8')
            print(f'Saved in {args.house}. The file as it was is in {args.house.stem}.before.json')
        if traced['written'] != written:
            file.write_text(pretty(traced | dict(written=written)), encoding='utf-8')
        local = read_local(args.house)
        if plot and not local['plot']:
            local['plot'] = dict(outline=plot)
            write_local(args.house, local)
            print('The plot as traced is kept in the local file')
        if traced['heights']:
            local['terrain'] = terrain(house, traced)
            write_local(args.house, local)
            print('The heights as traced are kept in the local file. "place" says what they mean')
    tell(house)(tell_around(new, notes))
    drawn = overlay(new, traced, near, trees, picture, args.house.parent) if picture else None
    if drawn:
        print('Look at this before you trust it: ' + str(photograph(drawn, args.house.with_name(f'{args.house.stem} around'))))


def listed(path, house=None):
    """The checklist of the plot with everything known so far. Works before there is a house."""
    files = systems_file(path), price_file(path)
    return points(read_checklist(path), known(house, read_local(path), read_systems(path) if files[0].is_file() else None, read_prices(files[1]) if files[1] else None))


def checklist(args):
    """What is worth knowing about the plot, before and while a house is drawn."""
    house, file, local = load(args.house) if args.house.is_file() else None, checklist_file(args.house), read_local(args.house)
    if args.template:
        if file.exists():
            raise HouseError(f'{file.name} already exists')
        file.write_text(json.dumps(start_checklist(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'{file}\nHOUSE-FILE.md says what goes in it, and skills/plot-checklist/SKILL.md how to find the answers.\n')
    name, us = house.name if house else args.house.stem.replace('-', ' ').capitalize(), local['units'] == 'us'
    if house:
        house.us = us
    if local['skipped'] and not args.all and not args.print and not args.json:
        print('Questions about the place are switched off for this house. Use --all to see the list anyway.')
        return
    own = listed(args.house, house)
    if args.json:
        print(json.dumps(own, ensure_ascii=False, indent=2))
        return
    print((words if us else str)(show_checklist(name, own, args.all)))
    if args.print:
        page_ = sheet(name, own, us)
        page_ = re.sub(r'>[^<>]+<', lambda t: words(t[0]), page_) if us else page_
        out = args.house.with_name(f'{args.house.stem} checklist.pdf')
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            src = Path(temp) / 'checklist.html'
            src.write_text(page_, encoding='utf-8')
            if browser():
                printed(src, out, temp)
            else:
                out = out.with_suffix('.html')
                out.write_text(page_, encoding='utf-8')
        print(f'\n{out}')


def edit(args, folder):
    editor = Editor(args.house, folder, args.port)
    editor.load()
    print(f'Editing {args.house} at {editor.url}\nOnly this computer can reach it. Press Ctrl+C here to stop.', flush=True)
    if not args.quiet:
        webbrowser.open(editor.url)
    try:
        editor.server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped')


def facts(args, house, folder, prices):
    """Write every number about the house to one file, and show the main ones."""
    s = read_systems(args.house)
    fresh = not changed(house, folder) if house.site['weather'] else False
    data, _ = gather(house, folder, s, prices, fresh)
    out = args.output or args.house.with_name(f'{args.house.stem} facts.json')
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    shown = data['facts'] if args.all or args.find else {k: v for k, v in data['facts'].items() if k.split('.')[0] in ('house', 'heating', 'peak', 'energy', 'solar', 'air', 'rain') and k.count('.') < 2 or k in ('summer.design', 'cost.all', 'people', 'loss.all')}
    for k, v in shown.items():
        if not args.find or all(w.lower() in f'{k} {v["label"]}'.lower() for w in args.find.split()):
            print(f'{k:40} {v["text"]:26} {v["how"]:11} {v["label"]}')
    print(f'\n{len(data["facts"])} facts in {out}. The simulated results {"match the house" if fresh else "are missing or out of date"}.')
    for gap in data['gaps']:
        print(f'  Not known yet: {gap}')


def systems(args, house):
    """Start or check the file about people, heating, panels and rain."""
    file = systems_file(args.house)
    s = read_systems(args.house)
    if args.template and not file.exists():
        start = dict(format=1, people=None, household_kWh=None, hot_water_l=40, coldest_C=None, heating=WARMTH, solar=SOLAR, rain=RAIN, energy_prices={}, currency='', spots={}, notes='')
        file.write_text(json.dumps(start, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    count, given = people(house, s)
    print(f'{file}{"" if file.exists() else " does not exist yet. Start it with --template"}')
    print(f'  People: {count}{"" if given else ", counted from the beds"}\n  Heating: {s["heating"]["kind"]}\n  Panels: {s["solar"]["kW"]:g} kW\n  Energy prices: {", ".join(s["energy_prices"]) or "none yet"}, from {", ".join(FUELS)}')
    ask = [text for text, there in (('how many people will live there', given), ('how the house will be heated', file.exists()), ('how much power they use in a year, from a bill', s['household_kWh'] is not None),
                                    ('how much it rains in a year', s['rain']['year_mm'] or s['rain']['months_mm']), ('what energy costs there', s['energy_prices'])) if not there]
    if ask:
        print('  Still worth asking: ' + '; '.join(ask))


def handmade(args):
    """Fill, check and print a page made by hand."""
    page = args.page
    data = read_facts(args.facts)
    if data.get('results') != 'match the house':
        print('Note: the simulated results behind these facts are missing or out of date')
    text, changed_, _ = fill(page.read_text(encoding='utf-8'), data['facts'])
    if not args.check:
        page.write_text(text, encoding='utf-8')
        for k, old, new in changed_:
            print(f'  Updated {k}: {old} is now {new}')
    elif changed_:
        for k, old, new in changed_:
            print(f'  Out of date: {k} says {old}, the fact is {new}')
    found = inspect(text, data['facts'], page.parent)
    for kind, title in (('wrong', 'Must be put right'), ('loose', 'Numbers nobody can trace'), ('note', 'Typed by hand')):
        own = [(line, said) for line, k, said in found if k == kind]
        if own:
            print(f'{title}: {len(own)}')
            for line, said in own[:40]:
                print(f'  {f"line {line}: " if line else ""}{said}')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        seen = look(page, temp)
        if seen['out']:
            print(f'Layout: {len(seen["out"])}')
            for sheet, said in seen['out'][:40]:
                print(f'  sheet {sheet}: {said}')
        bad = any(k in ('wrong', 'loose') for _, k, _ in found) or bool(seen['out']) or bool(args.check and changed_)
        if args.check:
            print('Something to put right' if bad else f'All fine: {seen["sheets"]} sheets')
            return int(bad)
        out = args.output or page.with_suffix('.pdf')
        count = printed(page, out, temp)
        print(f'{out}: {count} pages' + (f', although the page has {seen["sheets"]} sheets. One of them runs over' if seen['sheets'] and count != seen['sheets'] else ''))
    return int(bad)


def share(args, folder, house, prices):
    """A folder with the study that can be passed on without giving away the place."""
    out = args.output or args.house.with_name(f'{args.house.stem} to share')
    data, said = clean(house.data, args.name)
    if out.exists() and any(out.iterdir()):
        raise HouseError(f'{out} already has files in it. Choose another folder with -o, or empty it first')
    # Results are matched by the house's own data, so only the title changes.
    house.name, house.sketch = data['name'], ''
    out.mkdir(parents=True, exist_ok=True)
    (out / 'house.json').write_text(pretty(data), encoding='utf-8')
    (out / '3D.html').write_text(page(house, folder, prices=prices), encoding='utf-8')
    make(house, folder, out / 'study.pdf', prices)
    print(f'{out}\nChanged in the copy: {", ".join(said) or "nothing"}.\nThese names can be read in it: {", ".join(names(data))}.')
    print('Local rules, the plot, its checklist, the systems file and any hand-drawn sketch are left out.')
    print('Look through them before you pass it on. The sun, the shape of the house and any price region still hint at the wider area.')


def draw(house, folder, scale=100):
    """Every drawing as an SVG at true scale."""
    folder.mkdir(parents=True, exist_ok=True)
    numbers = tags(house)
    out = {f'plan level {i}' if i else 'plan': plan(house, i, scale, names=numbers, lines=() if i else cuts(house)[:2]) for i in range(len(levels(house)))}
    out |= {f'{name} elevation': elevation(house, way, scale, numbers) for name, way in elevations(house)}
    if house.neighbours or house.trees:
        out['site'] = site_plan(house, 200)
    out |= {f'section {i + 1}': section(house, c, scale) for i, c in enumerate(cuts(house))}
    for name, svg in out.items():
        (folder / f'{name}.svg').write_text(svg, encoding='utf-8')
    for i in range(len(levels(house))):
        (folder / (f'plan level {i}.dxf' if i else 'plan.dxf')).write_bytes(dxf(house, i).encode('ascii', 'replace'))
    solid, colours = obj(house)
    (folder / 'house.obj').write_text(solid, encoding='utf-8')
    (folder / 'house.mtl').write_text(colours, encoding='utf-8')
    (folder / 'house.ifc').write_text(ifc(house), encoding='ascii')
    lists = write_tables(house, folder)
    print(f'In {folder}\n  {len(out)} drawings as SVG, at 1:{scale}\n  {len(levels(house))} plan{"s" if len(levels(house)) > 1 else ""} as DXF for CAD, with sizes and numbers on their own layers'
          f'\n  house.ifc for BIM programs, with walls, windows, doors, rooms and their properties\n  house.obj for 3D programs\n  {len(lists)} lists as CSV: {", ".join(p.stem for p in lists)}')


def main(argv=None):
    # Names and signs such as m² have to survive a terminal with an old alphabet.
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, 'reconfigure'):
            out.reconfigure(encoding='utf-8', errors='replace')
    p = argparse.ArgumentParser(prog='houseplan', description='Early studies of a house described in one file: layout, drawings, 3D, light, sun and heat.')
    p.add_argument('--version', action='version', version=__version__)
    sub = p.add_subparsers(dest='command', required=True)
    for name, text in (('new', 'write a first house file'), ('edit', 'change the layout in your browser'), ('review', 'pictures and plain facts for judging a plan with fresh eyes'), ('check', 'check the house file and measure it'),
                       ('rooms', 'how each room works, and the ways through the house'), ('furnish', 'put furniture into empty rooms'), ('cost', 'estimate the cost from your own price file'), ('place', 'the plot, local building rules and weather'), ('checklist', 'what is worth knowing about the plot before drawing, and what is still open'),
                       ('around', 'neighbours and trees from a traced satellite picture, and the sun they take'), ('scan', 'a house that stands already, from recordings of a phone with LiDAR'),
                       ('run', 'simulate a year'), ('status', 'say whether results still match the house'), ('draw', 'save drawings as SVG, plans for CAD, the house for BIM and 3D programs, and lists of windows, rooms and areas'),
                       ('view', 'make a 3D page to open or share'), ('book', 'make the study as a PDF'), ('systems', 'who lives there, heating, panels, rain and energy prices'), ('facts', 'write every number to one file, for pages made by hand'),
                       ('pictures', 'save the 3D views as pictures'), ('share', 'make a copy without the exact place and notes')):
        s = sub.add_parser(name, help=text)
        s.add_argument('house', type=Path)
        if name in ('draw', 'view', 'book', 'share', 'facts', 'pictures', 'review'):
            s.add_argument('-o', '--output', type=Path, help='where to save. The default sits next to the house file')
        if name in ('run', 'status', 'edit', 'view', 'book', 'share', 'facts'):
            s.add_argument('-r', '--results', type=Path, help='results folder. The default sits next to the house file')
        if name in ('new', 'share'):
            s.add_argument('--name', help='title of the study')
        if name == 'new':
            s.add_argument('--shape', choices=('bar', 'L'), default='bar')
            s.add_argument('--length', type=float, help='outside length, m')
            s.add_argument('--depth', type=float, help='outside depth, m')
            s.add_argument('--roof', choices=('gable', 'shed', 'flat'), default='gable')
            s.add_argument('--pitch', type=float, default=35, help='degrees')
            s.add_argument('--latitude', type=float, default=50)
            s.add_argument('--longitude', type=float, default=10)
            s.add_argument('--weather', help='weather file (.epw), needed only to simulate a year')
            s.add_argument('--storeys', type=int, choices=(1, 2), default=1)
            s.add_argument('--climate', choices=tuple(CLIMATES), help='guessed from the latitude when left out')
            s.add_argument('--empty', action='store_true', help='leave the rooms without furniture')
        if name == 'place':
            s.add_argument('--country', help='name of the country, in English')
            s.add_argument('--region', help='state, region or town, where rules differ within a country')
            s.add_argument('--at', metavar='LAT,LON', help='where the plot is, in decimal degrees. Kept to a tenth of a degree')
            s.add_argument('--corners', metavar='"LAT,LON; LAT,LON; …"', help='corners of the plot in order. Only its shape in metres is kept')
            s.add_argument('--plot', metavar='30x45', help='size of the plot in metres, with the house in the middle')
            s.add_argument('--falls', metavar='"2 over 30 towards south"', help='how the ground slopes: metres down, over how many metres, and which way')
            s.add_argument('--rules', choices=(*SETS, 'none'), help='start from a published set of rules')
            s.add_argument('--units', choices=('metric', 'us'), help='metres, or feet and inches in drawings and texts')
            s.add_argument('--get-weather', action='store_true', help='fetch a typical year from the PVGIS service of the European Commission. Sends the rounded position')
            s.add_argument('--skip', action='store_true', help='design without local rules, and stop asking')
            s.add_argument('--json', action='store_true', help='print the comparison as data')
        if name == 'around':
            s.add_argument('--template', action='store_true', help='write an empty file to trace into')
            s.add_argument('--check', action='store_true', help='only show the result. Changes nothing in the house file')
        if name == 'scan':
            s.add_argument('--template', type=Path, metavar='FOLDER', help='write a scan file for the recordings in this folder')
            s.add_argument('--check', action='store_true', help='only say how good the recordings are')
            s.add_argument('--measure', action='store_true', help='put the rooms in the scan file on what was measured')
            s.add_argument('--house', dest='write', action='store_true', help='measure, and write the house file')
            s.add_argument('--fresh', action='store_true', help='replace a house file that is there already. A copy is kept')
        if name == 'checklist':
            s.add_argument('--template', action='store_true', help='write the file for the answers')
            s.add_argument('--all', action='store_true', help='show the later questions in full as well')
            s.add_argument('--print', action='store_true', help='make a page to take to the plot and the municipality')
            s.add_argument('--json', action='store_true', help='print the list as data')
        if name == 'rooms':
            s.add_argument('--all', action='store_true', help='show what works as well')
        if name == 'furnish':
            s.add_argument('--room', help='only this room')
            s.add_argument('--fresh', action='store_true', help='clear the furniture first')
        if name == 'cost':
            s.add_argument('--prices', type=Path, help='price file. The default is "<house> prices.json" or prices.json next to the house file')
            s.add_argument('--template', action='store_true', help='write a price file with every item this house needs, and keep prices already in it')
            s.add_argument('--region', help='where the prices are for. A country or region is enough')
            s.add_argument('--currency', help='such as EUR')
            s.add_argument('--json', action='store_true', help='print the estimate as data')
        if name == 'edit':
            s.add_argument('--port', type=int, default=0)
            s.add_argument('--quiet', action='store_true', help='do not open the browser')
        if name == 'run':
            s.add_argument('--fresh', action='store_true', help='trace the sky again instead of using kept results')
            s.add_argument('--quick', action='store_true', help='fewer light rays, for drafts')
        if name == 'draw':
            s.add_argument('--scale', type=int, default=100, choices=(20, 25, 50, 75, 100, 125, 150, 200, 250, 500), help='100 means 1:100')
        if name == 'systems':
            s.add_argument('--template', action='store_true', help='write the file with everything still open')
        if name == 'facts':
            s.add_argument('--all', action='store_true', help='show every fact')
            s.add_argument('--find', metavar='WORDS', help='show facts whose name or label holds these words')
        if name == 'pictures':
            s.add_argument('--month', type=int, choices=range(1, 13), metavar='1-12', help='June unless a view has its own')
            s.add_argument('--hour', type=float, help='by the sun, so 12 is when it stands highest. 15 unless a view has its own')
            s.add_argument('--size', default='2000x1333', help='in dots')
            s.add_argument('--only', action='append', default=[], metavar='VIEW', help='only this view. Can be given again')
    s = sub.add_parser('print', help='fill in, check and print a page made by hand')
    s.add_argument('page', type=Path)
    s.add_argument('--facts', type=Path, required=True, help='the facts file of the house')
    s.add_argument('--check', action='store_true', help='only check. Changes and prints nothing')
    s.add_argument('-o', '--output', type=Path)
    s = sub.add_parser('compare', help='compare two results folders')
    s.add_argument('old', type=Path)
    s.add_argument('new', type=Path)
    args = p.parse_args(argv)
    try:
        if args.command == 'compare':
            compare(args.old, args.new)
            return 0
        if args.command == 'print':
            return handmade(args)
        if args.command == 'new':
            new(args)
            return 0
        if args.command == 'checklist':
            checklist(args)
            return 0
        if args.command == 'scan':
            scan(args)
            return 0
        folder = getattr(args, 'results', None) or args.house.parent / f'{args.house.stem} results'
        house = load(args.house)
        local = read_local(args.house)
        house.us, house.sketch = local['units'] == 'us', read_sketch(args.house)
        if args.command == 'place':
            place(args, house)
            return 0
        prices = read_prices(price_file(args.house)) if args.command in ('view', 'book', 'share', 'facts') and price_file(args.house) else None
        if args.command == 'check':
            check(house)
            for text in advice(study(house))[:12]:
                tell(house)(f'  Look at: {text}')
            for r in compare_rules(house, local):
                if r['mark'] == 'poor':
                    tell(house)(f'  Local rule: {r["label"]} is {r["need"]}, here {r["found"]} ({r["where"]})')
        elif args.command == 'rooms':
            rooms(house, args.all)
        elif args.command == 'review':
            review(args, house)
        elif args.command == 'around':
            around(args, house)
        elif args.command == 'cost':
            cost(house, args)
        elif args.command == 'facts':
            facts(args, house, folder, prices)
        elif args.command == 'systems':
            systems(args, house)
        elif args.command == 'pictures':
            try:
                wide, high = (int(v) for v in args.size.split('x'))
            except ValueError:
                raise HouseError('size: write it as 2000x1333') from None
            if not (200 <= wide <= 6000 and 200 <= high <= 6000 and 0 <= (args.hour or 0) <= 23.5):
                raise HouseError('pictures: sizes go from 200 to 6000 dots, and hours from 0 to 23.5')
            made = pictures(house, args.output or args.house.with_name(f'{args.house.stem} pictures'), args.month, args.hour, wide, high, args.only)
            told = made[0].with_name('prompts for an image generator.md')
            told.write_text(prompts(house, [p.stem for p in made], args.month, args.hour), encoding='utf-8')
            print('\n'.join(str(p) for p in [*made, told]))
        elif args.command == 'share':
            share(args, folder, house, prices)
        elif args.command == 'furnish':
            data = furnish(house.data, args.room, args.fresh)
            House(data, args.house.parent)
            args.house.with_name(f'{args.house.stem}.before.json').write_bytes(args.house.read_bytes())
            args.house.write_text(pretty(data), encoding='utf-8')
            print(f'{len(data["boxes"])} pieces in {args.house}')
        elif args.command == 'edit':
            edit(args, folder)
        elif args.command == 'draw':
            draw(house, args.output or args.house.with_name(f'{args.house.stem} drawings'), args.scale)
        elif args.command == 'view':
            out = args.output or args.house.with_name(f'{args.house.stem} 3D.html')
            out.write_text(page(house, folder, prices=prices, local=local), encoding='utf-8')
            print(out)
        elif args.command == 'book':
            out = make(house, folder, args.output or args.house.with_name(f'{args.house.stem} study.pdf'), prices, local, read_systems(args.house), listed(args.house, house))
            print(out if out.suffix == '.pdf' else f'{out}\nNo Chrome, Edge or Chromium found to print with. Open this page and print it to PDF, A3 landscape.')
        elif args.command == 'status':
            delta = changed(house, folder)
            print(f'Out of date: {", ".join(delta)}' if delta else 'Results match the house file')
            return 1 if delta else 0
        else:
            check(house)
            summary = run(house, folder, args.fresh, args.quick)
            print(f'Heating {summary["heating_kWh"]:,} kWh. Warmest room, hours above 26°C: ' + ', '.join(f'{k} {v}' for k, v in list(summary['hours_above_26'].items())[:2]))
            print(folder / 'index.html')
        return 0
    except (HouseError, ArithmeticError, OSError, subprocess.SubprocessError) as err:
        print(f'houseplan: {err}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())

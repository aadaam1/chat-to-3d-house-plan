"""The scan command, step by step."""
import json

from .edit import pretty as house_text
from .house import HouseError, load
from .scan import LEVEL, Cloud, Look, measure, pretty, read_scan, recordings, scan_file, scan_folder, template, work
from .scan_house import write_house
from .scan_pictures import plans, sides

ASK = 'Look at the pictures, write rough corners for each room into the levels of {0}, and run scan with --measure. skills/house-scan/SKILL.md says how'


def scan(args):
    house = args.house
    if args.template:
        file, found = template(house, args.template)
        print(f'{file}: {len(found)} recording{"s" if len(found) > 1 else ""}. Give them names you will know again, then run scan with --check')
        return
    data = read_scan(house)
    if args.check:
        for r in recordings(house, data):
            t = r.report()
            print(f'{t["name"]}: {t["seconds"]} s, {t["metres"]:g} m walked, {t["sure"]:.0%} of the depth is sure')
            for note in t['notes'] or ['Nothing to worry about']:
                print(f'  {note}')
        return
    if args.write:
        targets = [(house, [v for v in data['levels'] if not v['cellar']]), (house.with_name(f'{house.stem} cellar.json'), [v for v in data['levels'] if v['cellar']])]
        targets = [(f, {v['id'] for v in own if v['rooms']}) for f, own in targets]
        if there := [f.name for f, own in targets if own and f.exists() and not args.fresh]:
            raise HouseError(f'{" and ".join(there)} already exists. What was changed in it by hand would be lost. Add --fresh to replace it and keep a copy, or give another name')
    if not (args.measure or args.write):
        first(house, data)
        return
    told, grids = measure(house, data)
    look = Look(house, data)
    made = [*plans(house, data, Cloud.load(scan_folder(house)), told), *sides(house, told, grids, look)]
    show(told)
    print('\n'.join(str(p) for p in made))
    if not args.write:
        return
    for file, own in targets:
        levels = [v for v in told['levels'] if v['id'] in own]
        if not levels:
            continue
        site = data['site']
        if file.exists():
            old = load(file)
            site = {k: old.site[k] if site[k] is None else site[k] for k in site}
        last = max(v['floor'] for v in levels)
        above = min((v['floor'] for v in data['levels'] if v['floor'] > last + 1), default=None)
        new, notes = write_house(file.stem.replace('-', ' ').capitalize(), levels, data['outside_wall'], site, min(v['floor'] for v in levels), told['stairs'], above)
        if file.exists():
            file.with_name(f'{file.stem}.before.json').write_bytes(file.read_bytes())
        file.write_text(house_text(new), encoding='utf-8')
        print(f'\n{file}: {len(new["rooms"])} rooms, {len(new["walls"])} walls, {sum(len(w["openings"]) for w in new["walls"])} openings')
        for note in notes:
            print(f'  {note}')


def first(house, data):
    told = work(house, data)
    p = told['path']
    if p.get('before'):
        print(f'Places seen twice: {p["places"]}. They lay {p["before"][0]:g} cm apart, one in ten more than {p["before"][1]:g} cm')
    if p.get('after'):
        print(f'After bending: {p["after"][0]:g} cm, one in ten more than {p["after"][1]:g} cm. Counted on {p["kept_out"]} places that were kept out of it')
    else:
        print('Too few places were seen twice to say how good the path is. Walk back through rooms you have been in, and end where you began')
    had = bool(data['levels'])
    if not had:
        data['levels'] = [LEVEL | dict(id=f'Level {i + 1}', floor=v['floor'], ceiling=v['ceiling']) for i, v in enumerate(told['levels'])]
        scan_file(house).write_text(pretty(data), encoding='utf-8')
    for v in told['levels']:
        print(f'Floor at {v["floor"]:.2f} m' + (f', ceiling {v["ceiling"] - v["floor"]:.2f} m above it' if v['ceiling'] else ', no level ceiling seen'))
    print('\n'.join(str(q) for q in plans(house, data, Cloud.load(scan_folder(house)))))
    print('The rooms already written down may sit a little differently now. Check them on the pictures' if had else ASK.format(scan_file(house).name))


def show(told):
    for v in told['levels']:
        for r in v['rooms']:
            print(f'{r["id"]}: {r["area"]:.1f} m²' + (f', {r["height"]:.2f} m high' if r['height'] else ', no ceiling seen'))
            print('  Sides: ' + ', '.join(f'{s["side"]}: {s["m"]:.2f} m' + (f' ±{s["sure"] * 100:.0f} cm' if s['how'] == 'measured' else f' ({"open" if s["how"] == "open" else "not measured"})') for s in r['sides']))
            for s in r['sides']:
                if 'askew' in s:
                    print(f'  Look at side {s["side"]}: it came out {s["askew"]:g}° askew. Does the wall slant, or is that a curtain or a shelf? Naming it in near looks closer to your line')
                if s['how'] == 'measured' and (s['cover'] < .2 or s['others']):
                    print(f'  Look at side {s["side"]}: ' + (f'only {s["cover"]:.0%} of it was seen' if s['cover'] < .2 else f'there are more surfaces, {", ".join(f"{abs(q) * 100:.0f} cm farther in" for q in s["others"])}') + '. Is this the wall, or something in front of it?')
                if s['how'] == 'given' and s['m'] > .3:
                    print(f'  Side {s["side"]} stays where it was drawn. No wall was seen there')
            for o in r['openings']:
                print(f'  {o["id"] or o["kind"]}: {o["to"] - o["from"]:.2f} m wide, from {o["sill"] - v["floor"]:.2f} to {o["head"] - v["floor"]:.2f} m' + (f'. Not measured, check these edges: {", ".join(o["kept"])}' if o['kept'] else ''))
    for s in told['stairs']:
        print(f'Stairs from {s["from"]} to {s["to"]}')
        for f in s['flights']:
            print(f'  {f["steps"]} steps up of {f["rise"] * 100:.1f} cm, {f["going"] * 100:.1f} cm deep and {f["width"]:.2f} m wide, beginning at the {f["faces"]}')
        for q in s['landings']:
            print(f'  Landing {q["max"][0] - q["min"][0]:.2f} by {q["max"][1] - q["min"][1]:.2f} m')
        for note in s['notes']:
            print(f'  {note[0].upper()}{note[1:]}')
    if told['tape']:
        print('Against the tape')
        for t in told['tape']:
            print(f'  {t["room"]}, {t["what"]}: {t["tape"]:.3f} m by tape, ' + (f'{t["here"]:.3f} m here, {t["off"] * 100:+.1f} cm' if t['here'] else 'not measured here'))
    else:
        print('Nothing was checked with a tape or a laser yet. The ± says how well the looks at a wall agree, not how true the size is')

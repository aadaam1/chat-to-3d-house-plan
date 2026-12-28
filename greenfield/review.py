"""What a fresh pair of eyes needs to judge a plan: large pictures, and where each thing stands, in plain words and without a verdict.

The room checks measure what they were told to measure. Whether a layout is odd is for someone who looks at it. This gives them the
facts, so that they judge what is there and not what they think they see.
"""
import colorsys
import re

import numpy as np

from .drawing import compass, plan
from .furniture import blocks, front, hinge, right_of, spots, under_glass
from .house import inside
from .model import colour, finish, levels, make_up, views
from .rooms import m, swing, use, within
from .walk import AHEAD, walk

QUESTIONS = '''Look at the pictures first, as if someone else had drawn them. Then go through this for every room.

1. **Use it.** Walk in, open everything that opens, take something out and put it down. Which way does it open? Who or what is in the way?
2. **Look at what stands beside what.** Would you put these two next to each other in your own home? Think of hot and cold, wet and dry, noise and sleep.
3. **Look at the windows.** What stands in front of them, inside and outside? What do you see from the sofa, the table, the bed and the sink?
4. **Is each thing in its place?** What stands at the edge that belongs in the middle of life, and the other way round? Why here and not there?
5. **Can you get to everything?** Both sides of a bed for two, the far cupboard, the window you want to open, the thing that needs repair.
6. **What is missing?** Coats, shoes, bins, brooms, laundry, a place to put down shopping.
7. **What would a visitor find strange?** Say it, even when every check is green.'''


def beside(house, f, b, way):
    """The nearest thing next to a piece in one direction, as words."""
    way = np.array(way, float)
    low, high = np.array(b['min'][:2], float), np.array(b['max'][:2], float)
    mid, half = (low + high) / 2, (high - low) / 2
    across = np.array([-way[1], way[0]])
    out, side = abs(half @ way), abs(half @ across)
    best = (9., None)
    for c in house.boxes:
        if c is b or c['kind'] in (None, 'rug') or c['min'][2] > b['max'][2] - .02 or c['max'][2] < b['min'][2] + .05:
            continue
        p, q = np.array(c['min'][:2], float), np.array(c['max'][:2], float)
        gap = abs(((p + q) / 2 - mid) @ way) - out - abs((q - p) / 2 @ way)
        shared = side + abs((q - p) / 2 @ across) - abs(((p + q) / 2 - mid) @ across)
        if ((p + q) / 2 - mid) @ way > 0 and gap > -.1 and shared > .15 * min(2 * side, 2 * abs((q - p) / 2 @ across)) and gap < best[0]:
            best = (max(0., gap), c['id'])
    # Walls, measured from the middle of that side.
    free = 0.
    while free < 6 and house.room_at(*(np.array([v]) for v in mid + way * (out + free + .02)), b['min'][2] + .1)[0] >= 0:
        free += .05
    if best[1] is None or free < best[0]:
        for o in house.openings:
            at = mid + way * (out + free)
            u, v = (at - o.wall.a) @ o.wall.along, abs((at - o.wall.a) @ o.wall.left)
            if v < o.wall.thickness / 2 + .3 and o.left < u < o.right:
                return f'{o.id} ({ {"open": "an opening"}.get(o.kind, "a " + o.kind)}) at {m(free)}'
        return 'the wall' + (f' at {m(free)}' if free > .06 else '') if free < 6 else 'open floor'
    return best[1] + (f' at {m(best[0])}' if best[0] > .06 else ', touching')


def things(house):
    """Every room and piece in words, as Markdown."""
    walked = walk(house)
    floors = {i: f for f in walked['floors'] for i in f.members}
    out = [f'# {house.name}, what stands where', '', 'Measured from the house file. Nothing here is a verdict. Left and right are as seen by someone who stands in front of the piece.', '', QUESTIONS, '']
    for i, r in enumerate(house.rooms):
        own = [b for b in house.boxes if b['kind'] and within(r, b)]
        f = floors[i]
        out += [f'## {r["id"]}', '', f'{r["area"]:.1f} m², {finish(house, r)} floor, ' + ('open to the roof' if r['open_to_roof'] else f'{r["height"]:.2f} m high') + (f'. Used as: {use(house, r)}.' if use(house, r) else '.'), '']
        for o in house.openings:
            if r['id'] not in o.rooms and i not in o.sides:
                continue
            low, high = min(z for _, z in o.outline) - r['floor'], max(z for _, z in o.outline) - r['floor']
            other = next((house.rooms[j]['id'] for j in o.sides if j >= 0 and j != i), 'outside')
            if o.kind == 'window':
                n = np.array(o.normal[:2], float)
                mid = np.array(o.wall.point((o.left + o.right) / 2, 0)[:2])
                line = [mid + n * d for d in np.arange(.5, 40, .5)]
                seen = next(((d, k['id']) for d, p in zip(np.arange(.5, 40, .5), line) for k in house.neighbours if inside_of(k, p)), None)
                fore = [b['id'] for b in own if any(covers(o, l, h) for l, h, *_ in blocks(house, b) if h[2] - r['floor'] > low + .05 and l[2] - r['floor'] < high - .05)]
                out.append(f'- Window **{o.id}**, {m(o.right - o.left)} wide, from {m(max(0, low))} to {m(high)} above the floor, faces {compass(house, o.normal[:2]).lower()}. '
                           + (f'Straight ahead: {seen[1]} at {seen[0]:.0f} m. ' if seen else '') + (f'In front of it inside: {", ".join(fore)}.' if fore else 'Nothing stands in front of it.'))
            elif o.kind == 'door':
                s = swing(house, o)
                here = bool(((s['min'] + s['max']) / 2 >= np.min(r['outline'], 0)).all() and ((s['min'] + s['max']) / 2 <= np.max(r['outline'], 0)).all())
                out.append(f'- Door **{o.id}** to {other}, {m(o.right - o.left)} wide, opens {"into this room" if here else "away from this room"}.')
            else:
                out.append(f'- Opening **{o.id}** to {other}, {m(o.right - o.left)} wide.')
        for b in own:
            if b['kind'] in ('rug', 'wall units'):
                continue
            d, right = AHEAD[front(house, b)], right_of(house, b)
            size = np.subtract(b['max'], b['min'])
            wide, deep = (size[1], size[0]) if d[0] else (size[0], size[1])
            text = f'- **{b["id"]}** ({b["kind"]}, {wide:.2f} wide, {deep:.2f} deep, {size[2]:.2f} high) faces {compass(house, np.array(d, float)).lower()}'
            text += f'. Left: {beside(house, f, b, -right)}. Right: {beside(house, f, b, right)}. Behind: {beside(house, f, b, -np.array(d, float))}. Free floor in front: {m(min(f.ahead(b), 6))}.'
            if b['kind'] == 'fridge':
                side = hinge(house, b)
                text += f' Its door hangs on the {side}, so you reach in from the {dict(left="right", right="left")[side]}.'
            if b['kind'] == 'kitchen' and wide > 1.5:
                for name, at in zip(('sink', 'hob'), spots(house, b)):
                    o = under_glass(house, b, at)
                    text += f' The {name} is {m(at)} from its left end' + (f', under {o.id}.' if o else ', with wall behind it.')
            out.append(text)
        if not own:
            out.append('- No furniture.')
        out.append('')
    if walked['trips']:
        out += ['## Ways', ''] + [f'- {t["name"]}: {t["metres"]:.1f} m' for t in walked['trips']]
    return '\n'.join(out) + '\n'


def inside_of(n, p):
    return bool(inside(n['outline'], *p))


def covers(o, low, high):
    p = np.array([(x, y) for x in (low[0], high[0]) for y in (low[1], high[1])], float) - o.wall.a
    u, v = p @ o.wall.along, np.abs(p @ o.wall.left)
    return v.min() < o.wall.thickness / 2 + .6 and min(u.max(), o.right) - max(u.min(), o.left) > .08


def plans(house, wide=2000):
    """Each storey as a drawing sized for looking at, as (name, (width, height, svg))."""
    for i in range(len(levels(house))):
        svg = plan(house, i, 50)
        w, h = (float(v) for v in re.search(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"', svg).groups())
        high = round(wide * h / w)
        svg = re.sub(r'<svg [^>]*?viewBox="([^"]*)"[^>]*>', rf'<svg xmlns="http://www.w3.org/2000/svg" viewBox="\1" width="{wide}" height="{high}" style="background:#fff">', svg, count=1)
        yield f'plan level {i}' if i else 'plan', (wide, high, svg)


# Words for a generator that paints over a picture.

KEEP = ('Turn this model view into a photograph. Keep the camera, the walls, the roof, every window and door, and the place and size of every piece exactly as they are. '
        'Do not add or remove windows, doors, walls, floors or furniture. Do not change proportions. ')
SAY = {'tv': 'a television on a low bench', 'kitchen': 'a kitchen worktop with sink and hob', 'wall units': 'wall cupboards', 'table': 'a dining table with chairs', 'round table': 'a round dining table with chairs', 'cupboard': 'a wardrobe or low cupboard',
       'stove': 'a small dark wood stove with a straight flue', 'shelves': 'bookshelves', 'coats': 'coat hooks over a bench', 'basin': 'a washbasin', 'washer': 'a washing machine', 'tank': 'a hot water tank', 'island': 'a kitchen island with stools', 'stairs': 'a straight timber stair'}


def shade_name(hexed):
    """A plain name for a colour."""
    r, g, b = (int(hexed[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    tone = 'dark ' if l < .32 else 'pale ' if l > .78 else ''
    if s < .1 or l > .93:
        return 'white' if l > .85 else 'black' if l < .15 else f'{tone}grey'
    for limit, name in ((.04, 'red'), (.105, 'warm brown'), (.17, 'sand'), (.24, 'olive'), (.45, 'green'), (.52, 'blue-green'), (.7, 'blue'), (.9, 'plum'), (1.01, 'red')):
        if h < limit:
            return tone + name


def prompts(house, names, month=None, hour=None):
    """A prompt for each picture, as Markdown."""
    # Layers run from inside out, so the last one of an outer wall is what you see from the garden.
    skin = next((layers[-1][0] for layers, side in (make_up(house, w) for w in house.walls) if side), house.walls[0].material)
    roofs = [s for s in house.surfaces if s['roof']]
    made = {re.sub(r'[^\w\- ]', '', v['name']): v for v in views(house)}
    outside = 'A small house with walls of ' + ('' if skin == 'wood' and skin not in house.colours else shade_name(colour(house, skin)) + ' ') + skin.replace('_', ' ') + (f' and a {shade_name(colour(house, "roof"))} roof' if roofs else '') + '. '
    near = f'{len(house.neighbours)} neighbouring buildings stand around it, plain and out of focus. ' if house.neighbours else ''
    month = month or 6
    season = ('winter', 'spring', 'summer', 'autumn')[((month + (6 if house.site['latitude'] < 0 else 0)) % 12) // 3]
    out = [f'# {house.name}, prompts for an image generator', '', 'Give the generator the picture and the text below it. The picture carries the design, and the text only says what must stay.', '',
           '- **Compare what comes back with the original.** Count the windows. Generators like to move them, add doors and widen rooms.',
           '- **Say what it is.** Write “artist\'s impression” under it. Sizes, light and numbers come from the study and never from such a picture.',
           '- **Ask first.** An online generator receives the picture. Leave out anything that shows where the house will stand.', '']
    for name in names:
        v = made.get(name)
        room = None
        if v is not None:
            at = int(house.room_at(np.array([v['eye'][0]]), np.array([v['eye'][1]]), v['eye'][2] - .5)[0])
            room = house.rooms[at] if at >= 0 and v['roof'] else None
        if room:
            own = [SAY.get(b['kind'], ('an ' if b['kind'][0] in 'aeiou' else 'a ') + b['kind']) for b in house.boxes if b['kind'] and within(room, b)]
            seen = list(dict.fromkeys(own))
            text = f'{room["id"]} of a small house, {room["area"]:.0f} m², {finish(house, room)} floor, light walls' + (', ceiling open to the roof' if room['open_to_roof'] else '') + '. ' + (f'In the room: {", ".join(seen)}. Some of them are outside this view. ' if seen else '')
            look = 'Soft daylight from the windows, natural colours, things of daily use, no people.'
        elif v is not None and not v['roof']:
            text, look = 'The house seen from above with its roof lifted off, like a physical model on a table. ', 'Even studio light, fine paper and timber model.'
        else:
            text, look = outside + near, f'A clear {season} day, planting that has grown for a few years, natural colours, no people.'
        when = f' The sun stands as at {int(hour)}:{round(hour % 1 * 60):02d} by the sun.' if hour else ''
        out += [f'## {name}', '', f'Picture: `{name}.jpg`', '', f'> {KEEP}{text}{look}{when}', '']
    return '\n'.join(out)

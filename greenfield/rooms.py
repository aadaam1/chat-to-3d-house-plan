"""How well each room works for what is done in it: cooking, eating, sitting, sleeping, washing, working and storing.

These are rules of thumb for early plans. They start conversations. They are not building rules, which differ by country.
"""
import math
import re

import numpy as np

from .drawing import compass
from .furniture import KINDS, blocks, front, hinge, places, right_of, spots, under_glass
from .house import edge_distance, inside
from .model import levels
from .walk import AHEAD, NARROW, TIGHT, walk

USES = [('bath', r'bath|shower|wet room|ensuite|en suite'), ('toilet', r'\bwc\b|toilet|cloakroom'), ('bedroom', r'bed ?room|guest|child|nursery'), ('hall', r'hall|passage|corridor|landing|entry|entrance|lobby'),
        ('living', r'living|day room|lounge|family'), ('kitchen', r'kitchen'), ('study', r'study|office'),
        ('service', r'utility|laundry|plant|pantry|store|storage|workshop|garage|shed|loft|dressing|clothes|cellar|spare')]
# Smallest comfortable width and floor area, m and m2.
LEAST = dict(bath=(1.6, 3.5), toilet=(.9, 1.2), bedroom=(2.4, 7), hall=(1.0, 0), living=(3.2, 14), kitchen=(1.8, 5), study=(2.0, 5))
# Pieces that are low or slight enough to stand at a window.
LOW = {None, 'rug', 'lamp', 'plant', 'table', 'round table', 'coffee table', 'sofa', 'armchair', 'bench', 'bed', 'bedside table', 'desk', 'kitchen', 'island', 'stairs', 'bath', 'basin', 'toilet'}
GOOD, SO, POOR, NOTE = 'good', 'tight', 'poor', 'note'


def m(v):
    return f'{v:.1f} m' if v >= 2 else f'{v:.2f} m'


def use(house, r):
    """What a room is for, from its name and then from its furniture."""
    for kind, words in USES:
        if re.search(words, r['id'], re.I):
            return kind
    kinds = {b['kind'] for b in house.boxes if b['kind'] and within(r, b)}
    for kind, own in (('bath', {'bath', 'shower'}), ('toilet', {'toilet'}), ('bedroom', {'bed'}), ('living', {'sofa'}), ('kitchen', {'kitchen'}), ('study', {'desk'})):
        if kinds & own:
            return kind
    return None


def within(r, b):
    return r['floor'] - .3 <= b['min'][2] < r['floor'] + 2 and bool(inside(r['outline'], *(np.add(b['min'][:2], b['max'][:2]) / 2)))


def width(outline):
    """The widest circle that fits, near enough: twice the largest distance to an edge."""
    p = np.array(outline)
    x, y = (g.ravel() for g in np.meshgrid(*(np.linspace(a, b, 41)[1:-1] for a, b in zip(p.min(0), p.max(0)))))
    keep = inside(outline, x, y)
    return 2 * float(edge_distance(outline, x[keep], y[keep]).max()) if keep.any() else 0.


def overlap(a, b):
    """Shared footprint of two boxes, m2."""
    return math.prod(max(0, min(a['max'][i], b['max'][i]) - max(a['min'][i], b['min'][i])) for i in (0, 1))


def door_side(house, o):
    """Which side of its wall a door leaf opens to: 1 for the left, -1 for the right."""
    a, b = o.sides
    if min(a, b) < 0:
        return 1 if a >= 0 else -1
    doors = [sum(r['id'] in q.rooms and q.kind == 'door' for q in house.openings) for r in house.rooms]
    return 1 if doors[a] < doors[b] or doors[a] == doors[b] and house.rooms[a]['area'] >= house.rooms[b]['area'] else -1


def swing(house, o):
    """The square a door needs to open."""
    size, w, side = o.right - o.left, o.wall, door_side(house, o)
    size = size / 2 if size >= 1.4 else size
    pts = np.array([w.point(u, 0, side * (w.thickness / 2 + d))[:2] for u in (o.left, o.right) for d in (.02, size)])
    return dict(min=pts.min(0), max=pts.max(0))


def along(house, b, share):
    """A point on a piece of furniture, by distance from its left end, at half its depth."""
    (x, y, _), (X, Y, _) = b['min'], b['max']
    return np.array(dict(south=(x + share, (y + Y) / 2), north=(X - share, (y + Y) / 2), east=((x + X) / 2, y + share), west=((x + X) / 2, Y - share))[front(house, b)])


def span(house, b):
    """Width of a piece along its front, and its depth."""
    x, y = b['max'][0] - b['min'][0], b['max'][1] - b['min'][1]
    return (y, x) if front(house, b) in ('east', 'west') else (x, y)


def seats(house, b):
    """People who can sit at a table, on a sofa or at an island."""
    w, d = b['max'][0] - b['min'][0], b['max'][1] - b['min'][1]
    if b['kind'] == 'round table':
        return 4
    w = span(house, b)[0]
    return 2 * max(1, int(w / .62)) if b['kind'] == 'table' else max(1, int(w / .65)) if b['kind'] == 'island' else max(1, round((w - .3) / .75))


def sleeps(b):
    return 1 if min(b['max'][0] - b['min'][0], b['max'][1] - b['min'][1]) < 1.3 else 2


class Study:
    def __init__(self, house, walked=None):
        self.house, self.walk = house, walked or walk(house)
        self.uses = [use(house, r) for r in house.rooms]
        self.boxes = [b for b in house.boxes if b['kind']]
        self.sleepers = sum(sleeps(b) for b in self.boxes if b['kind'] == 'bed')
        self.floors = {i: f for f in self.walk['floors'] for i in f.members}
        self.rooms, self.house_notes = [], []
        for i, r in enumerate(house.rooms):
            if min(np.ptp(np.array(r['outline']), 0)) < .7:
                continue
            self.items = []
            self.room(i, r)
            order = {POOR: 0, SO: 1, GOOD: 2, NOTE: 3}
            self.rooms.append(dict(id=r['id'], use=self.uses[i], area=r['area'], level=self.floors[i].level, checks=sorted(self.items, key=lambda c: order[c['mark']])))
        self.items = self.house_notes
        self.whole()

    def say(self, mark, text, topic):
        self.items.append(dict(mark=mark, text=text, topic=topic))

    def measure(self, value, good, least, text, topic, tail):
        """A width against what is comfortable and what is the least that works."""
        mark = GOOD if value >= good - .02 else SO if value >= least - .02 else POOR
        self.say(mark, f'{text} {m(value)}.' + ('' if mark == GOOD else f' {tail}'), topic)

    def room(self, i, r):
        house, f, kind = self.house, self.floors[i], self.uses[i]
        own = [b for b in self.boxes if within(r, b)]
        has = {k: [b for b in own if b['kind'] == k] for k in KINDS}
        windows = [o for o in house.windows if r['id'] in o.rooms]
        zone = next(z for z in house.envelope['zones'] if i in z['rooms'])
        if r['id'] in self.walk['unreached']:
            self.say(POOR, 'There is no way in from the front door that is wide enough to walk.', 'Way in')
        for p in self.walk['pinches']:
            if p['room'] == r['id']:
                self.say(POOR if p['width'] < TIGHT else SO, f'The way narrows to {m(p["width"])} between {p["between"][0]} and {p["between"][1]}. {NARROW} m is comfortable.', 'Way through')
        for o in house.openings:
            if o.kind == 'door' and r['id'] in o.rooms:
                size = o.right - o.left
                mine = o.sides[0 if door_side(house, o) > 0 else 1] == i
                if size < .75 and mine:
                    self.say(SO, f'{o.id} is {m(size)} wide. Furniture and wheelchairs need 0.80 m.', 'Doors')
                if mine:
                    for b in own:
                        if b['kind'] not in ('rug', 'wall units') and overlap(swing(house, o), b) > .05:
                            self.say(POOR, f'{o.id} hits {b["id"]} when it opens.', 'Doors')
        if kind in LEAST and r['heated']:
            wide, (least, area) = width(r['outline']), LEAST[kind]
            if wide < least - .02:
                self.say(SO if wide > least * .85 else POOR, f'{m(wide)} across at its widest. {least:.2f} m or more is comfortable.', 'Size')
            elif r['area'] < area:
                self.say(SO, f'{r["area"]:.1f} m² of floor. {area:g} m² or more is comfortable.', 'Size')
        if kind in ('living', 'bedroom', 'study', 'kitchen'):
            glass = sum(o.area for o in windows)
            shared = [house.rooms[j]['id'] for j in zone['rooms'] if j != i]
            if not windows and not any(inside(r['outline'], *t['centre'][:2]) for t in house.tubes):
                self.say(NOTE if shared else POOR, 'No window of its own.' + (f' Its light comes from {" and ".join(shared[:2])}.' if shared else ''), 'Daylight')
            elif windows:
                share = glass / r['area']
                self.say(GOOD if share >= .095 else SO if share >= .06 else POOR, f'{glass:.1f} m² of window for {r["area"]:.0f} m² of floor, or {100 * share:.0f}%.' + ('' if share >= .095 else ' 10% or more is a usual start.'), 'Daylight')
        for b in own:
            for c in own[own.index(b) + 1:]:
                if overlap(b, c) > .04 and min(b['max'][2], c['max'][2]) - max(b['min'][2], c['min'][2]) > .08 and 'rug' not in (b['kind'], c['kind']):
                    self.say(POOR, f'{b["id"]} and {c["id"]} overlap.', 'Furniture')
            for o in windows if b['kind'] not in LOW else ():
                # Measured on the piece as drawn, so a stove pipe or a tap counts as well.
                low, high = (f(z for _, z in o.outline) for f in (min, max))
                parts = [dict(min=l, max=h) for l, h, *_ in blocks(house, b) if h[2] > low + (.3 if h[2] < high else .1) and l[2] < high - .1]
                if any(self.covers(p, o) for p in parts):
                    self.say(SO, f'{b["id"]} stands in front of {o.id}, in the way of its light and view.', 'Furniture')
        if has['kitchen'] or has['island']:
            self.cook(i, r, f, has, windows)
        elif kind == 'kitchen':
            self.say(NOTE, 'No kitchen drawn yet.', 'Cooking')
        if has['table'] or has['round table']:
            self.eat(r, f, has['table'] + has['round table'])
        if has['sofa'] or has['armchair'] and kind == 'living':
            self.sit(r, f, has)
        if has['bed']:
            self.sleep(i, r, f, has, windows)
        elif kind == 'bedroom':
            own or self.say(NOTE, 'No furniture drawn yet, so only size, light and doors were checked.', 'Furniture')
            own and self.say(NOTE, 'No bed drawn yet.', 'Sleeping')
        if kind in ('bath', 'toilet') or has['toilet'] or has['bath'] or has['shower']:
            self.wash(i, r, f, has, windows)
        for b in has['desk']:
            self.work(r, f, b, windows)
        for b in has['fridge']:
            self.measure(f.ahead(b), .95, .75, f'Space to open {b["id"]}:', 'Cooking', '0.95 m lets you open it and step back.')
            self.hung(b)
        for b in has['stove']:
            self.measure(f.ahead(b), .8, .6, f'Space in front of {b["id"]}:', 'Furniture', '0.80 m lets you kneel and load it. The maker names the distance to anything that burns.')
        for b in has['washer']:
            self.measure(f.ahead(b), .9, .7, f'Space in front of {b["id"]}:', 'Laundry', '0.90 m makes loading easy.')
        if kind == 'hall':
            self.hall(i, r, has)
        if not own and kind not in ('hall', 'service', 'bedroom', 'bath', 'toilet', None) or kind is None and not own and r['heated']:
            plain = any(b['kind'] is None and within(r, b) for b in house.boxes)
            self.say(NOTE, 'Its furniture is drawn as plain blocks. Give them kinds, such as sofa or bed, to check how they work.' if plain else 'No furniture drawn yet, so only size, light and doors were checked.', 'Furniture')

    def hung(self, b):
        """Whether the fridge door opens away from the worktop, and can open fully."""
        house, side = self.house, hinge(self.house, b)
        if b['hinge'] and side != hinge(house, dict(b, hinge=None)) and any(c['kind'] in ('kitchen', 'island') for c in self.boxes):
            self.say(SO, f'{b["id"]} is hinged on the {side}, so its open door stands between you and the worktop.', 'Cooking')
        way = right_of(house, b) * (1 if side == 'right' else -1)
        half = abs((np.subtract(b['max'][:2], b['min'][:2]) / 2) @ way)
        mid = np.add(b['min'][:2], b['max'][:2]) / 2
        out = np.array(AHEAD[front(house, b)], float) * (span(house, b)[1] / 2 + .3)
        z = b['min'][2] + .5
        for d in (.0, .03):
            x, y = mid + way * (half + d) + out
            if house.room_at(np.array([x]), np.array([y]), z)[0] < 0:
                return self.say(NOTE, f'{b["id"]} is hinged right against a wall. Leave about 0.05 m, or its drawers may not pull out.', 'Cooking')

    def covers(self, b, o):
        w, half = o.wall, o.wall.thickness / 2
        p = np.array([(x, y) for x in (b['min'][0], b['max'][0]) for y in (b['min'][1], b['max'][1])]) - w.a
        u, v = p @ w.along, np.abs(p @ w.left)
        return v.min() < half + .45 and min(u.max(), o.right) - max(u.min(), o.left) > .1

    def cook(self, i, r, f, has, windows):
        house, runs, topic = self.house, has['kitchen'], 'Cooking'
        fridge = has['fridge'] or [b for b in self.boxes if b['kind'] == 'fridge' and abs(b['min'][2] - r['floor']) < 1]
        main = max(runs + has['island'], key=lambda b: span(house, b)[0])
        for b in runs:
            self.measure(f.ahead(b), 1.05, .9, f'Standing room in front of {b["id"]}:', topic, '1.05 m lets a second person pass.')
        length = sum(span(house, b)[0] for b in runs + has['island'])
        if runs:
            w = span(house, main)[0] if main['kind'] == 'kitchen' else span(house, runs[0])[0]
            run = main if main['kind'] == 'kitchen' else runs[0]
            free = length - (1.13 if w > 1.5 else 0)
            self.say(GOOD if free >= 1.8 else SO if free >= 1.2 else POOR, f'{m(free)} of free worktop beside the sink and hob.' + ('' if free >= 1.8 else ' 1.80 m is comfortable for a household.'), topic)
            if w > 1.5:
                at = spots(house, run)
                sink, hob = along(house, run, at[0]), along(house, run, at[1])
                gap = abs(at[1] - at[0]) - .56
                if gap < .55:
                    self.say(SO, f'Only {m(max(0, gap))} between sink and hob. 0.60 m gives a place to chop.', topic)
                if fridge:
                    cold = min((np.add(b['min'][:2], b['max'][:2]) / 2 for b in fridge), key=lambda p: np.linalg.norm(p - sink))
                    sides = [float(np.linalg.norm(a - b)) for a, b in ((cold, sink), (sink, hob), (hob, cold))]
                    total = sum(sides)
                    self.say(GOOD if total <= 7.9 else SO, f'Fridge, sink and hob lie {m(total)} apart as a round trip.' + ('' if total <= 7.9 else ' Under 7.90 m saves steps.'), topic)
                else:
                    self.say(NOTE, 'No fridge drawn yet.', topic)
                behind = under_glass(house, run, at[1])
                if behind:
                    self.say(SO, f'The hob stands under {behind.id}. Steam and grease reach the glass, and there is no wall for a hood.', topic)
                if any(np.linalg.norm(sink - o.wall.point((o.left + o.right) / 2, 0)[:2]) < 1.6 for o in windows):
                    self.say(GOOD, 'The sink has daylight from a window close by.', topic)
                d = np.array(AHEAD[front(house, run)], float)
                crossing = set()
                for way in self.walk['ways']:
                    if way['level'] == f.level and way['room'] != r['id']:
                        q = way['points'] - hob
                        if ((np.abs(q @ [-d[1], d[0]]) < .5) & (q @ d > .2) & (q @ d < .95)).any():
                            crossing.add(way['room'])
                if crossing:
                    self.say(SO, f'The way to {" and ".join(sorted(crossing)[:2])} passes right in front of the hob.', topic)
        meal = next((t for t in self.walk['trips'] if t['kind'] == 'meal'), None)
        if meal and meal['start'] in {b['id'] for b in runs}:
            self.say(GOOD if meal['metres'] <= 5 else SO, f'{m(meal["metres"])} to carry food to the table.', topic)

    def eat(self, r, f, tables):
        topic, total = 'Eating', sum(seats(self.house, b) for b in tables)
        islands = sum(seats(self.house, b) for b in self.boxes if b['kind'] == 'island')
        self.say(GOOD if total + islands >= self.sleepers or not self.sleepers else SO, f'{total} places at the table' + (f' and {islands} at the island' if islands else '') + (f', for {self.sleepers} who sleep here.' if self.sleepers else '.'), topic)
        for b in tables:
            x, y, X, Y = *b['min'][:2], *b['max'][:2]
            mid, half = np.array([(x + X) / 2, (y + Y) / 2]), np.array([X - x, Y - y]) / 2
            sides = [(1, 0), (-1, 0), (0, 1), (0, -1)] if b['kind'] == 'round table' else [(0, 1), (0, -1)] if X - x >= Y - y else [(1, 0), (-1, 0)]
            room = min(f.reach(mid + np.array(d) * half + np.array([-d[1], d[0]]) * half * s, d, (b['id'],)) for d in sides for s in (-.7, 0, .7))
            self.measure(room, .75, .6, f'Space to pull out the chairs at {b["id"]}:', topic, '0.75 m is comfortable, and 0.90 m lets someone pass behind.')

    def sit(self, r, f, has):
        house, topic, own = self.house, 'Sitting', has['sofa'] + has['armchair']
        total = sum(seats(house, b) for b in own)
        self.say(GOOD if total >= max(2, self.sleepers) or not self.sleepers else SO, f'{total} soft seats' + (f' for {self.sleepers} who sleep here.' if self.sleepers else '.'), topic)
        for b in has['coffee table']:
            near = min((max(0, max(max(b['min'][k] - s['max'][k], s['min'][k] - b['max'][k]) for k in (0, 1))) for s in own), default=None)
            if near is not None and near < .28:
                self.say(SO, f'Only {m(near)} between the seats and {b["id"]}. 0.35 to 0.45 m leaves space for knees.', topic)
        for s in has['sofa']:
            d = np.array(AHEAD[front(house, s)], float)
            mid = np.add(s['min'][:2], s['max'][:2]) / 2
            for b in has['tv']:
                q = np.add(b['min'][:2], b['max'][:2]) / 2 - mid
                if q @ d > 1 and abs(q @ [-d[1], d[0]]) < .6 * (q @ d):
                    self.say(GOOD if 2 <= q @ d <= 4.5 else SO, f'{s["id"]} faces the screen from {m(float(q @ d))}.', topic)
            views = [o for o in house.windows if r['id'] in o.rooms and o.area > 2 and (np.array(o.wall.point((o.left + o.right) / 2, 0)[:2]) - mid) @ d > .5]
            if views:
                self.say(GOOD, f'{s["id"]} looks out through {views[0].id}, to the {compass(house, views[0].normal[:2]).lower()}.', topic)

    def sleep(self, i, r, f, has, windows):
        house, topic = self.house, 'Sleeping'
        for b in has['bed']:
            free = sorted(f.beside(b))
            tables = has['bedside table']
            # A bedside table stands beside the pillow and takes nothing from the space to get in.
            if sleeps(b) == 2:
                self.measure(free[0], .6, .45, f'Space to get in on the tighter side of {b["id"]}:', topic, '0.60 m on both sides suits two people.')
            else:
                self.measure(free[1], .7, .55, f'Space beside {b["id"]}:', topic, '0.70 m makes it easy to get in and to change the sheets.')
            night = next((t for t in self.walk['trips'] if t['kind'] == 'night' and t['start'] == b['id']), None)
            if night:
                through = []
                for p in night['points']:
                    j = self.floors[i].room[self.floors[i].cell(p)]
                    if j >= 0 and j != i and self.uses[j] not in ('hall', 'bath', 'toilet') and house.rooms[j]['id'] not in through:
                        through.append(house.rooms[j]['id'])
                self.say(SO if night['metres'] > 12 or through else GOOD, f'{m(night["metres"])} from {b["id"]} to the toilet at night' + (f', through {" and ".join(through)}.' if through else '.'), topic)
            elif any(q['kind'] == 'toilet' for q in self.boxes):
                self.say(SO, f'No toilet can be reached from {b["id"]} on the same floor.', topic)
        people = sum(sleeps(b) for b in has['bed'])
        long = sum(span(house, b)[0] for b in has['cupboard'])
        dressing = any(re.search('dressing|clothes|wardrobe', q['id'], re.I) for q in house.rooms)
        if not dressing:
            self.say(GOOD if long >= .8 * people else SO, (f'{m(long)} of wardrobe for {people}.' if long else f'No wardrobe for {people}.') + ('' if long >= .8 * people else ' About 0.80 m each is usual.'), topic)
        for b in has['cupboard']:
            self.measure(f.ahead(b), .7, .55, f'Space in front of {b["id"]}:', topic, '0.70 m lets its doors open and someone stand there.')
        if windows and not any(o.right - o.left > .5 and o.area > .5 for o in windows):
            self.say(SO, 'No window is large enough to climb out of in a fire.', topic)
        for w in house.walls:
            for o in w.openings:
                if o.kind == 'door' and set(o.sides) == {i, *(j for j in o.sides if j != i)} and i in o.sides:
                    j = next((k for k in o.sides if k != i), -1)
                    if j >= 0 and self.uses[j] == 'living':
                        self.say(NOTE, f'Its door opens straight to {house.rooms[j]["id"]}, so sound carries.', topic)

    def wash(self, i, r, f, has, windows):
        house, topic, kind = self.house, 'Washing', self.uses[i]
        fixtures = has['toilet'] + has['basin'] + has['bath'] + has['shower']
        if not fixtures:
            return self.say(NOTE, 'No fittings drawn yet.', topic)
        if not has['basin']:
            self.say(SO, 'No washbasin drawn.', topic)
        if kind == 'bath' and not has['bath'] + has['shower']:
            self.say(SO, 'No bath or shower drawn.', topic)
        for b in has['toilet']:
            self.measure(f.ahead(b), .6, .5, f'Space in front of {b["id"]}:', topic, '0.60 m is comfortable.')
            side = min(f.beside(b)) + span(house, b)[0] / 2
            self.measure(min(side, 9), .4, .35, f'From the middle of {b["id"]} to the nearest thing beside it:', topic, '0.40 m gives elbows space.')
        for b in has['basin']:
            self.measure(f.ahead(b), .7, .55, f'Space in front of {b["id"]}:', topic, '0.70 m lets one bend over it.')
        for b in has['bath'] + has['shower']:
            self.measure(f.ahead(b, True), .7, .55, f'Space to step out of {b["id"]}:', topic, '0.70 m gives space to dry off.')
        p, q = np.array(r['outline']).min(0), np.array(r['outline']).max(0)
        turn = 2 * float(np.where(f.room == i, f.clear, 0).max())
        if turn >= 1.5:
            self.say(GOOD, 'A wheelchair can turn here, with 1.50 m of clear floor.', topic)
        if not windows:
            self.say(NOTE, 'No window, so it needs a fan or ventilation.', topic)
        for o in house.openings:
            if o.kind == 'door' and i in o.sides:
                j = next((k for k in o.sides if k != i), -1)
                if j >= 0 and self.uses[j] in ('living', 'kitchen'):
                    self.say(NOTE, f'Its door opens straight to {house.rooms[j]["id"]}. A small hall between them gives more privacy.', topic)

    def work(self, r, f, b, windows):
        self.measure(f.ahead(b), .8, .65, f'Space for the chair at {b["id"]}:', 'Working', '0.80 m lets it roll back.')
        d = np.array(AHEAD[front(self.house, b)], float)
        mid = np.add(b['min'][:2], b['max'][:2]) / 2
        near = min(windows, key=lambda o: np.linalg.norm(o.wall.point((o.left + o.right) / 2, 0)[:2] - mid), default=None)
        if near is not None:
            q = np.array(near.wall.point((near.left + near.right) / 2, 0)[:2]) - mid
            far = float(np.linalg.norm(q))
            if far > 3.5:
                self.say(SO, f'{b["id"]} is {m(far)} from the nearest window.', 'Working')
            elif abs(near.normal[:2] @ d) < .5:
                self.say(GOOD, f'{b["id"]} gets daylight from the side, {m(far)} away.', 'Working')
            elif near.normal[:2] @ d > .5:
                self.say(NOTE, f'The window is behind the chair at {b["id"]}, so it may reflect in a screen.', 'Working')

    def hall(self, i, r, has):
        entry = self.walk['entrance']
        if entry is not None and i in entry.sides:
            if has['coats'] or has['cupboard']:
                self.say(GOOD, 'There is a place for coats by the front door.', 'Coming in')
            else:
                near = {j for o in self.house.openings if i in o.sides for j in o.sides if j >= 0 and self.uses[j] == 'service'}
                self.say(NOTE, f'No place for coats drawn. {self.house.rooms[min(near)]["id"]} next door could take them.' if near else 'No place for coats and shoes drawn.', 'Coming in')

    def misplaced(self):
        """Furniture that stands partly in a wall, or in another piece."""
        own = [b for b in self.house.boxes if b['kind'] and b['kind'] not in ('rug', 'stairs', 'wall units')]
        for b in own:
            x, y = np.meshgrid(*(np.linspace(b['min'][k] + .04, b['max'][k] - .04, 7) for k in (0, 1)))
            at = self.house.room_at(x, y, b['min'][2] + .1)
            if (at >= 0).any() and (at < 0).any():
                self.say(POOR, f'{b["id"]} stands partly in a wall.', 'Furniture')
        for i, b in enumerate(own):
            for c in own[i + 1:]:
                if (np.minimum(b['max'], c['max']) - np.maximum(b['min'], c['min']) > .04).all():
                    self.say(POOR, f'{b["id"]} and {c["id"]} stand in the same place.', 'Furniture')

    def whole(self):
        house, uses = self.house, self.uses
        warm = [r for r in house.rooms if r['heated']]
        floor = sum(r['area'] for r in warm)
        if not floor:
            return
        self.misplaced()
        for z, own in levels(house)[1:]:
            # A small store above another room is reached by a ladder.
            if any(house.rooms[i]['heated'] and (house.rooms[i]['area'] >= 6 or uses[i] in ('bedroom', 'living')) for i in own) and not any(b['kind'] == 'stairs' and abs(b['max'][2] - z) < .5 for b in house.boxes):
                self.say(POOR, f'No stairs lead up to {" and ".join(house.rooms[i]["id"] for i in own[:2])}. A straight flight takes about 0.9 by 4 m on both floors.', 'Way through')
        for r, k in zip(house.rooms, uses):
            if k in ('living', 'bedroom', 'study', 'kitchen') and r['height'] is not None and r['height'] < 2.4:
                self.say(SO, f'The ceiling of {r["id"]} is {m(r["height"])} high. 2.50 m or more feels roomier and lets daylight reach further.', 'Size')
        halls = sum(r['area'] for r, k in zip(house.rooms, uses) if k == 'hall' and r['heated'])
        self.say(GOOD if halls <= .125 * floor else SO, f'Halls and landings take {100 * halls / floor:.0f}% of the floor.' + ('' if halls <= .125 * floor else ' 12% or less leaves more for rooms.'), 'Floor')
        toilets = sum(b['kind'] == 'toilet' for b in self.boxes)
        if self.sleepers:
            self.say(GOOD if toilets * 4 >= self.sleepers else SO, f'{self.sleepers} can sleep here, with {toilets} toilet{"" if toilets == 1 else "s"}.', 'People')
        long = sum(span(house, b)[0] for b in self.boxes if b['kind'] in ('cupboard', 'shelves', 'coats'))
        store = sum(r['area'] for r, k in zip(house.rooms, uses) if k == 'service')
        if self.boxes:
            self.say(GOOD if store >= .06 * floor or long >= .05 * floor else SO, f'{m(long)} of cupboards and shelves, and {store:.0f} m² of store and utility rooms.', 'Storage')
        shop = next((t for t in self.walk['trips'] if t['kind'] == 'shopping'), None)
        if shop:
            self.say(GOOD if shop['metres'] <= 12 else SO, f'{m(shop["metres"])} to carry shopping from {shop["start"]} to {shop["end"]}.', 'Coming in')
        wet = [(house.rooms[i]['id'], np.mean(r['outline'], 0)) for i, r in enumerate(house.rooms) if uses[i] in ('bath', 'toilet', 'kitchen')] + [(b['id'], np.add(b['min'][:2], b['max'][:2]) / 2) for b in self.boxes if b['kind'] == 'kitchen']
        if len(wet) > 1:
            far = max(((float(np.linalg.norm(p - q)), a, b) for a, p in wet for b, q in wet), key=lambda v: v[0])
            self.say(GOOD if far[0] <= 9 else SO, f'{far[1]} and {far[2]} are the wet rooms furthest apart, at {m(far[0])}.' + ('' if far[0] <= 9 else ' Closer together means shorter pipes and hot water sooner.'), 'Pipes')
        heated = [z['heated'] for z in house.envelope['zones']]
        outer = sum(s['area'] for s in house.envelope['surfaces'] if s['b'] < 0 and s['b'] != -3 and heated[s['a']])
        self.say(GOOD if outer / floor <= 3.6 else SO, f'{outer / floor:.1f} m² of outer surface for each m² of floor.' + ('' if outer / floor <= 3.6 else ' A more compact shape costs less to build and to heat.'), 'Shape')
        facing = {}
        for o in house.windows:
            way = compass(house, o.normal[:2])
            facing[way] = facing.get(way, 0) + o.area
        side = 'south' if house.site['latitude'] >= 0 else 'north'
        low, high = facing.get('East', 0) + facing.get('West', 0), sum(v for k, v in facing.items() if side in k.lower())
        if low > 6 and low > 1.5 * high:
            self.say(SO, f'Most large windows face east or west ({low:.0f} m²), where low sun is hard to shade in summer.', 'Sun')
        elif high:
            self.say(GOOD, f'{100 * high / sum(facing.values()):.0f}% of the window area faces towards the {side}, where eaves can shade it in summer.', 'Sun')


def plain(result):
    """The study without its geometry, ready to send to a page or to save."""
    walk = result['walk']
    return dict(rooms=result['rooms'], house=result['house'], trips=[dict(name=t['name'], metres=round(t['metres'], 1), kind=t['kind'], level=t['level']) for t in walk['trips']],
                narrow=[dict(room=p['room'], width=round(p['width'], 2), between=p['between'], level=p['level']) for p in walk['pinches']], unreached=walk['unreached'])


def study(house):
    """The function study as plain data, together with the ways through the house."""
    s = Study(house)
    return dict(rooms=s.rooms, house=s.house_notes, walk=s.walk)


def advice(result):
    """The points to look at, as sentences, the most pressing first."""
    out = []
    for mark in (POOR, SO):
        out += [f'{r["id"]}: {c["text"]}' for r in result['rooms'] for c in r['checks'] if c['mark'] == mark] + [c['text'] for c in result['house'] if c['mark'] == mark]
    return out

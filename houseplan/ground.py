"""How the plot rises and falls, from a few heights read off a contour map, a survey or a walk with a level.

A flat slope is laid through the heights. That is enough to see which way the ground falls and how much of it the house has to
take up. The drawings, the light and the heat still treat the ground as level.
"""
import math
import re

import numpy as np

from .house import HouseError, edge_distance, inside, polygon_area
from .scene import rotation

WAYS = ('north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west')
SHORT = dict(zip(('n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw'), range(0, 360, 45)))
# What a fall under the house usually asks for. Rules of thumb of this library, in metres.
STEPS = ((.3, 'About level under the house. A plain ground floor works.'),
         (.9, 'A plinth or some digging and filling takes this up. Decide early which door and which terrace meet the ground.'),
         (1.8, 'Too much for one level floor without a high plinth or a deep cut. Try the long side along the slope, or a floor in two heights.'),
         (math.inf, 'Close to a whole storey. Think about a lower floor that opens downhill, or another place on the plot.'))


def bad(text):
    raise HouseError(f'Heights of the ground: {text}')


def check_terrain(t):
    """Heights as [x, y, height] in metres on the axes of the house. The height may count from the sea or from any fixed point."""
    if not isinstance(t, dict) or any(k not in ('points', 'how') for k in t):
        bad('give {"points": [[x, y, height], …], "how": "where they come from"}')
    p = t.get('points')
    if not isinstance(p, list) or len(p) < 3 or any(not isinstance(q, (list, tuple)) or len(q) != 3 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in q) for q in p):
        bad('points is a list of three or more [x, y, height] in metres')
    if not isinstance(t.get('how', ''), str):
        bad('how is text')
    flat = np.array(p, float)[:, :2]
    if np.linalg.matrix_rank(flat - flat.mean(0), tol=.5) < 2:
        bad('the points lie on one line, so the slope across it is unknown. Add one to the side')
    return t


def compass(degrees):
    return WAYS[round(degrees / 45) % 8]


def way(text):
    """Degrees clockwise from north for a word such as south-west, SW or 225."""
    text = text.strip().lower().replace(' ', '-').rstrip('°')
    joined = text.replace('-', '')
    for i, w in enumerate(WAYS):
        if joined == w.replace('-', ''):
            return 45. * i
    if text in SHORT:
        return float(SHORT[text])
    try:
        return float(text) % 360
    except ValueError:
        bad(f'"{text}" is no direction. Use one such as south-west, or degrees from north')


def from_words(house, text, centre):
    """Three heights from "2 over 30 towards south-west": it falls 2 m over 30 m that way."""
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*m?\s+(?:over|in)\s+(\d+(?:\.\d+)?)\s*m?\s*,?\s+(?:to|towards?)\s+(?:the\s+)?(.+?)\s*', text, re.I)
    if not m or float(m[2]) <= 0:
        raise HouseError('falls: write it as "2 over 30 towards south-west", in metres')
    fall, long, a = float(m[1]), float(m[2]), math.radians(way(m[3]))
    if fall > long:
        raise HouseError('falls: it falls more than it is long. Check the two numbers')
    down = np.array([math.sin(a), math.cos(a)]) @ rotation(house.site['bearing'])[:2, :2]
    side, half = np.array([-down[1], down[0]]), long / 2
    rows = [(-down * half, fall), (down * half, 0), (side * half, fall / 2)]
    return dict(points=[[round(float(v), 2) for v in (*(np.array(centre) + p), z)] for p, z in rows], how=f'as told: {text.strip()}')


def hull(points):
    """The outline around a set of points."""
    p = sorted(set(map(tuple, np.round(points, 6).tolist())))

    def half(run):
        out = []
        for q in run:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]
    return np.array(half(p) + half(p[::-1]))


def buildings(house):
    """The rooms near the ground, one list for each building, the house itself first. Rooms with no more than a wall between them stand together."""
    lowest = min(r['floor'] for r in house.rooms)
    left, out = [r for r in house.rooms if r['floor'] < lowest + 1.5], []
    wall = max((w.thickness for w in house.walls), default=0) + .3

    def close(r, s):
        for a, b in ((r['outline'], s['outline']), (s['outline'], r['outline'])):
            x, y = np.array(a, float).T
            if inside(b, x, y).any() or edge_distance(b, x, y).min() < wall:
                return True
        return False
    while left:
        group = [left.pop(0)]
        for r in group:
            near = [s for s in left if close(r, s)]
            group += near
            left = [s for s in left if s not in near]
        out.append(group)
    size = lambda g, warm: sum(abs(polygon_area(r['outline'])) for r in g if r['heated'] or not warm)
    return sorted(out, key=lambda g: (size(g, True), size(g, False)), reverse=True)


def slope(house, terrain, outline=None):
    """The slope through the heights, which way it falls, and what it does under the house and across the plot."""
    p = np.array(terrain['points'], float)
    middle = p.mean(0)
    (a, b), *_ = np.linalg.lstsq(p[:, :2] - middle[:2], p[:, 2] - middle[2], rcond=None)
    off = p[:, 2] - middle[2] - (p[:, :2] - middle[:2]) @ (a, b)
    east, north = rotation(house.site['bearing'])[:2, :2] @ (-a, -b)
    # A shed across the yard stands on ground of its own, so it does not make the house longer.
    groups = buildings(house)
    feet, *others = [np.array([q for r in g for q in r['outline']], float) for g in groups]
    span = lambda q: float(np.ptp(np.array(q, float) @ (a, b)))
    steep, under = math.hypot(a, b), span(feet)
    faces = math.degrees(math.atan2(east, north)) % 360
    sunny = 180 if house.site['latitude'] >= 0 else 0
    turned = abs((faces - sunny + 180) % 360 - 180)
    return dict(percent=100 * steep, towards=faces, way=compass(faces), house=under, plot=span(outline) if outline else None, rough=float(np.abs(off).max()), count=len(p),
                # Heights read beside the house say little about the ground beneath it.
                beside=not inside(hull(p[:, :2]), *feet.mean(0)),
                apart=[dict(rooms=[r['id'] for r in g], fall=span(f), higher=float((f.mean(0) - feet.mean(0)) @ (a, b))) for g, f in zip(groups[1:], others)], advice=next(t for most, t in STEPS if under < most),
                sun='' if steep < .05 or 60 < turned < 120 else 'It falls towards the midday sun, which shortens shadows and helps the rows of windows and panels behind.' if turned <= 60 else 'It falls away from the midday sun, so shadows are longer than on level ground.')


def told(house, terrain, outline=None):
    """The slope as a few sentences."""
    s = slope(house, terrain, outline)
    if s['percent'] < 1:
        out = ['The ground is about level.']
    else:
        out = [f'The ground falls {s["percent"]:.0f}% towards the {s["way"]}: {s["house"]:.1f} m under the house' + (f' and {s["plot"]:.1f} m across the plot' if s['plot'] is not None else '') + '.']
    out.append(s['advice'])
    for o in s['apart'] if s['percent'] >= 1 else ():
        names = o['rooms'] if len(o['rooms']) < 4 else [*o['rooms'][:2], f'{len(o["rooms"]) - 2} more rooms']
        step = f', on ground about {abs(o["higher"]):.1f} m {"higher" if o["higher"] > 0 else "lower"} than the house' if abs(o['higher']) >= .15 else ''
        out.append(f'{", ".join(names[:-1])}{" and " if names[1:] else ""}{names[-1]} {"stand" if names[1:] else "stands"} apart, with {o["fall"]:.1f} m of fall underneath{step}.')
    if s['sun']:
        out.append(s['sun'])
    if s['rough'] > .3:
        out.append(f'The ground is uneven: some heights lie up to {s["rough"]:.1f} m off this slope.')
    if s['beside']:
        out.append('The heights were read beside the house and not around it, so this is a guess for the ground beneath it.')
    return out

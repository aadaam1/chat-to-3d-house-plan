"""What is worth knowing about a plot before a house is drawn on it, and what is known so far.

The list works before there is any house file. What the other files already hold counts as known. The rest is answered by the
person, looked up by whoever helps them, or asked at an office, and is kept in "<house> checklist.json".
"""
import datetime
import html
import json
import re

from .ground import told as told_ground
from .house import HouseError, polygon_area
from .standards import SETS
from .systems import WARMTH

WHEN = {'first': 'Before the first sketch', 'layout': 'Before the layout settles', 'permit': 'Before you pay for drawings'}
WHO = {'you': 'Ask the person', 'look': 'Look up', 'office': 'Ask the municipality', 'expert': 'Ask a professional'}
ON_PAPER = {'you': 'You', 'look': 'Look up', 'office': 'Municipality', 'expert': 'Professional'}
KINDS = {'told': 'as told', 'law': 'law', 'guidance': 'guidance', 'seen': 'seen on a map or photo', 'assumed': 'assumed'}

# key: when, who can answer, name, the question, what it changes in the design.
ITEMS = {
    'place': ('first', 'you', 'Place', 'Which country, region and municipality is the plot in?', 'It leads to the rules, the climate, the prices and the way people build there.'),
    'size': ('first', 'you', 'Size and shape', 'How large is the plot, and what shape is it?', 'It limits the footprint and decides whether a long house fits.'),
    'allowed': ('first', 'office', 'What may be built', 'Is it building land, and what does the local plan allow: how many buildings, for what use, how much of the plot, how high, and between which lines?', 'A house in the wrong place or a storey too high means starting again.'),
    'character': ('first', 'look', 'How houses look there', 'Is there a local design guide or decree? What do the older houses nearby share: alone or around a yard, along the street or set back, long or square, roof shape and slope, materials and colours?', 'It sets the shape, the roof and where the house stands. Some places require it.'),
    'protected': ('first', 'look', 'Limits on the land', 'Does anything keep part of the plot free: protected landscape, a listed neighbour, a flood zone, the edge of a forest, water, a road, pipes, power lines, or someone else\'s right of way?', 'Strips that must stay empty decide where the house can go.'),
    'ground': ('first', 'look', 'Slope and heights', 'How does the ground rise and fall? Contours, a few heights, or "about 2 m from the road to the back" will do.', 'It decides the floor level, where the terrace and the front door meet the ground, and part of the cost.'),
    'around': ('first', 'look', 'Neighbours and trees', 'What stands around the plot, how tall is it, and how close?', 'It decides where there is sun and where people can look in.'),
    'keep': ('first', 'you', 'What is there already', 'What stands or grows on the plot now, and what should stay?', 'An old barn, a well or a good tree can be the reason for the whole plan.'),
    'arrive': ('first', 'you', 'Way in', 'Where is the road, is there a legal right to use it, and where would cars and bins stand?', 'The entrance, hall and kitchen follow from the side people arrive on.'),
    'feel': ('first', 'you', 'Views, noise and wind', 'What is worth looking at, what should stay out of sight, and where do noise, smells and wind come from?', 'It turns living rooms and the terrace one way and quiet rooms the other.'),
    'heating': ('first', 'you', 'Heating and energy', 'How would you like to heat, and what is there to use: a heat pump, wood, pellets, district heating, gas? Do you want a stove, panels, or both?', 'A stove needs a chimney and a place in the middle. A boiler or tank needs a room. Panels want a roof that faces the sun.'),
    'rules': ('layout', 'look', 'Sizes the rules ask for', 'Which sizes does the building code ask for: ceilings, rooms, windows, stairs, distances to the boundary?', 'These are cheap to meet now and expensive later.'),
    'energy': ('layout', 'look', 'Energy rules for new homes', 'What must a new home reach: U-values, energy for each m² in a year, a share from renewable sources, an air tightness test?', 'It sets how thick walls and roofs are, so it takes floor area.'),
    'services': ('layout', 'office', 'Water, waste, power', 'Where can the house connect to water, sewer, electricity and internet, and what happens if it cannot: a well, a treatment plant?', 'Long trenches cost money. A well and a drain field each need room and distance.'),
    'rain': ('layout', 'office', 'Rainwater', 'What must happen to rain from the roof: soak away on the plot, a tank, a drain?', 'A soakaway or tank needs a place away from the house.'),
    'soil': ('layout', 'expert', 'Soil and water in it', 'What is the ground made of, how high does water stand, and is there radon, old filling or mining?', 'It decides the foundations and whether anything can go below ground.'),
    'weather': ('layout', 'look', 'Climate', 'Is there a weather file for the place, and how much snow, wind and driving rain does it get?', 'A simulated year needs the first. Roof, eaves and cladding depend on the rest.'),
    'builders': ('layout', 'look', 'Builders and materials nearby', 'What do builders in the area know well, and what is made close by: timber frames, brick, stone, clay, straw?', 'A way of building nobody nearby knows costs more and takes longer.'),
    'prices': ('layout', 'look', 'Prices', 'What do houses and parts cost in the region now?', 'It tells you early whether the size fits the budget.'),
    'support': ('permit', 'look', 'Grants and loans', 'Are there grants or cheap loans, and what do they ask for?', 'Many must be asked for before work starts, and set a stricter energy level.'),
    'permit': ('permit', 'office', 'Permit', 'Which permit does this house need, who has to draw and sign it, and how long does it take?', 'It decides whom you need next and when you could start.'),
    'survey': ('permit', 'expert', 'Survey', 'Is there a measured plan with the boundary, heights and pipes?', 'Every figure here from a map or a photo has to be replaced by a measured one.'),
}
ANSWER = dict(answer='', means='', kind='told', source={}, checked='', title='', ask='', when='first', who='')


def bad(text):
    raise HouseError(f'Checklist: {text}')


def checklist_file(path):
    return path.with_name(f'{path.stem} checklist.json')


def start():
    return dict(format=1, answers={k: dict(answer='', means='', kind='told', source={}, checked='') for k in ITEMS})


def check_list(data):
    """The answers with everything left out filled in, or a plain message."""
    if not isinstance(data, dict) or data.get('format') != 1 or not isinstance(data.get('answers', {}), dict) or any(k not in ('format', 'answers') for k in data):
        bad('expected {"format": 1, "answers": {…}}')
    out = {}
    for key, own in data.get('answers', {}).items():
        if not isinstance(own, dict) or any(k not in ANSWER for k in own):
            bad(f'{key}: accepted are {", ".join(ANSWER)}')
        a = ANSWER | own
        if any(not isinstance(a[k], str) for k in ANSWER if k != 'source') or not isinstance(a['source'], dict):
            bad(f'{key}: everything is text, and source is {{"name", "url", "date"}}')
        if key not in ITEMS and not (a['title'] and a['ask']):
            bad(f'{key} is not on the list. Give it a title and an ask to add it. The list has {", ".join(ITEMS)}')
        if a['kind'] not in KINDS:
            bad(f'{key}: kind is {", ".join(KINDS)}')
        if a['when'] not in WHEN:
            bad(f'{key}: when is {", ".join(WHEN)}')
        if a['who'] and a['who'] not in WHO:
            bad(f'{key}: who is {", ".join(WHO)}')
        if any(not isinstance(v, str) for v in a['source'].values()) or a['source'].get('url') and not re.match(r'https?://', a['source']['url']):
            bad(f'{key}: a source is text, and its link starts with https://')
        if a['checked']:
            try:
                datetime.date.fromisoformat(a['checked'])
            except ValueError:
                bad(f'{key}: checked is a day such as 2026-12-25')
        if a['answer'].strip() and a['kind'] in ('law', 'guidance') and not a['source'].get('name'):
            bad(f'{key}: name the source of a {a["kind"]}, or call it told or assumed')
        out[key] = a
    return out


def read_checklist(path):
    file = checklist_file(path)
    if not file.is_file():
        return {}
    try:
        return check_list(json.loads(file.read_text(encoding='utf-8')))
    except json.JSONDecodeError as err:
        raise HouseError(f'{file.name} is not valid JSON at line {err.lineno}') from None


def known(house=None, local=None, systems=None, prices=None):
    """What the other files already say, as sentences. A starting set of rules is a start and not an answer."""
    out = {}
    if local:
        if local['country']:
            out['place'] = ', '.join(v for v in (local['region'], local['country']) if v)
        if local['plot']:
            out['size'] = f'{abs(polygon_area(local["plot"]["outline"])):,.0f} m²'
        real = [r for k, r in local['rules'].items() if r.get('value') is not None and r.get('kind', 'law') != 'rule of thumb' and not k.startswith('u_')]
        if real:
            out['rules'] = f'{len(real)} sizes to compare with, from {SETS[local["based_on"]]["name"] if local["based_on"] in SETS else "rules you gave"}'
        thick = [k for k, r in local['rules'].items() if k.startswith('u_') and r.get('value') is not None]
        if thick:
            out['energy'] = f'U-values for {", ".join(k[2:] for k in thick)} to compare with'
        if local['terrain'] and house:
            out['ground'] = ' '.join(told_ground(house, local['terrain'], local['plot'] and local['plot']['outline']))
    # Every starter house comes with a few trees, so trees alone say nothing about the place.
    if house and house.neighbours:
        n, t = len(house.neighbours), len(house.trees)
        out['around'] = ' and '.join(f'{v} {word}{"" if v == 1 else "s"}' for v, word in ((n, 'building'), (t, 'tree')) if v) + ' drawn around the house'
    if house and house.site['weather']:
        out['weather'] = 'There is a weather file for a simulated year'
    # An untouched file says heat pump because it has to say something.
    if systems and (systems['heating'] != WARMTH or systems['solar']['kW']):
        out['heating'] = systems['heating']['kind'].capitalize() + (f', with {systems["solar"]["kW"]:g} kW of panels' if systems['solar']['kW'] else '')
    if prices:
        out['prices'] = 'There is a price file' + (f' for {prices["region"]}' if prices.get('region') else '')
    return out


def ended(text):
    text = text.strip()
    return text if not text or text[-1] in '.!?' else text + '.'


def rows(answers, found):
    """Every point in order, each with its state: known, assumed or open."""
    out = []
    extra = {k: (a['when'], 'you', a['title'], a['ask'], '') for k, a in answers.items() if k not in ITEMS}
    for key, (when, who, title, ask, why) in (ITEMS | extra).items():
        a = answers.get(key, ANSWER)
        # Both are kept when both are there: the file holds the figure, the person the reason.
        said = ' '.join(ended(v) for v in (a['answer'], found.get(key, '')) if v.strip())
        state = 'open' if not said else 'assumed' if a['answer'].strip() and a['kind'] == 'assumed' else 'known'
        out.append(dict(key=key, when=when, who=a['who'] or who, title=title, ask=ask, why=why, state=state, answer=said, means=ended(a['means']), kind=KINDS[a['kind']] if a['answer'].strip() else 'from the files of the house',
                        source=a['source'], checked=a['checked']))
    return sorted(out, key=lambda r: list(WHEN).index(r['when']))


def show(name, listed, everything=False):
    """The list as text: what is known, and what to ask whom."""
    count = lambda s: sum(r['state'] == s for r in listed)
    out = [f'{name}: {count("known")} of {len(listed)} points about the plot are known' + (f', {count("assumed")} assumed' if count('assumed') else '')]
    sure = [r for r in listed if r['state'] != 'open']
    if sure:
        out += ['', 'So far']
        for r in sure:
            out.append(f'  {"ok     " if r["state"] == "known" else "assumed"} {r["title"]}: {r["answer"]}' + (f' For the design: {r["means"]}' if r['means'] else ''))
    missing = [r for r in listed if r['state'] == 'open']
    first = next((w for w in WHEN if any(r['when'] == w for r in missing)), None)
    for when, title in WHEN.items():
        own = [r for r in missing if r['when'] == when]
        if not own:
            continue
        if when != first and not everything:
            out += ['', f'{title}, later: {", ".join(r["title"].lower() for r in own)}']
            continue
        out += ['', title]
        for who, label in WHO.items():
            for i, r in enumerate(r for r in own if r['who'] == who):
                out += ([f'  {label}'] if not i else []) + [f'    [ ] {r["title"]}: {r["ask"]}' + (f'\n        {r["why"]}' if r['why'] else '')]
    if not missing:
        out += ['', 'Nothing on the list is open.']
    return '\n'.join(out)


STYLE = '''@page{size:%s;margin:15mm 14mm 14mm}*{box-sizing:border-box}html{print-color-adjust:exact;-webkit-print-color-adjust:exact}
body{margin:0 auto;max-width:182mm;color:#203c37;font:3.4mm/1.4 Arial,"Helvetica Neue",Helvetica,sans-serif}h1,h2{font-family:Georgia,serif;font-weight:400;margin:0}h1{font-size:9mm;line-height:1.15}
h2{font-size:5.4mm;color:#a04426;margin:7mm 0 1mm;break-after:avoid}.lead{font-size:3.8mm;margin:2mm 0 0;max-width:150mm}
.row{display:grid;grid-template-columns:5mm 1fr 34mm;gap:3mm;padding:2mm 0;border-bottom:.2mm solid #cfd6cb;break-inside:avoid}.box{width:4.2mm;height:4.2mm;border:.35mm solid #203c37;border-radius:.6mm;font:700 3.4mm/3.5mm Arial;text-align:center}
.done .box{background:#e3eeda;color:#3f6a3d}.half .box{background:#f8e6b8;color:#7a5300}b{font-size:3.9mm}.why{color:#46625a}.who{color:#46625a;font-size:3.1mm;text-align:right}.said{margin-top:.4mm}.line{border-bottom:.2mm solid #a2afa1;height:6.5mm}
footer{margin-top:6mm;font-size:3.1mm;color:#46625a}'''


def sheet(name, listed, us=False):
    """The list as a page to print, with room to write by hand."""
    e, today, out = html.escape, datetime.date.today(), []
    for when, title in WHEN.items():
        out.append(f'<h2>{title}</h2>')
        for r in (r for r in listed if r['when'] == when):
            mark, look = {'known': ('✓', 'done'), 'assumed': ('?', 'half'), 'open': ('', '')}[r['state']]
            said = f'<div class="said">{e(r["answer"])}' + (f' <i>For the house: {e(r["means"])}</i>' if r['means'] else '') + '</div>' if r['answer'] else ''
            # What is known needs no question any more.
            asked = '' if r['state'] == 'known' else f'<br>{e(r["ask"])}' + (f' <span class="why">{e(r["why"])}</span>' if r['why'] else '')
            source = e(r['source'].get('name', '')) or (e(r['kind']) if r['answer'] else '')
            out.append(f'<div class="row {look}"><div class="box">{mark}</div><div><b>{e(r["title"])}</b>{asked}' + said + ('<div class="line"></div>' if r['state'] != 'known' else '')
                       + f'</div><div class="who">{ON_PAPER[r["who"]] if r["state"] == "open" else source}</div></div>')
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{e(name)}, plot checklist</title><style>{STYLE % ("letter" if us else "A4")}</style><h1>{e(name)}: the plot</h1>'
            f'<p class="lead">Take this to the plot and to the municipality. What is known now is cheap to design for. What turns up later is not.</p>{"".join(out)}'
            f'<footer>{today.day} {today:%B %Y}. A list for a first study. It does not replace a survey, a ground engineer or the building office.</footer></html>')

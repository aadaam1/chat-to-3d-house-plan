"""A copy of the study that is safe to show others: no notes, no names of neighbours, no exact place, no weather file name, and a neutral name if you give one."""
import copy
import re

from .house import House

EXACT = re.compile(r'\d+\.\d{3,}')


def clean(data, name=None):
    """Returns the cleaned house file and a list of what changed."""
    out, said = copy.deepcopy(data), []
    site = out['site']
    for key in ('latitude', 'longitude'):
        if site[key] != round(site[key]):
            site[key] = round(site[key])
            said.append(f'{key} rounded to a whole degree')
    if site.get('bearing', 0) % 5:
        site['bearing'] = 5 * round(site['bearing'] / 5) % 360
        said.append('direction rounded to 5 degrees')
    for key in ('weather', 'elevation'):
        if site.pop(key, None):
            said.append(f'{key} left out')
    near = out.get('neighbours', []) + [b for b in out.get('boxes', []) if b.get('material') == 'building' and not b.get('kind')]
    if near:
        # Names such as "Smith's barn" and where a height came from can give a place away.
        for i, n in enumerate(near):
            n['id'] = f'Neighbour {i + 1}'
            n.pop('how', None)
        said.append('neighbours renamed')
    if out.pop('notes', None):
        said.append('notes left out')
    if name and name != out['name']:
        out['name'] = name
        said.append('name replaced')
    House(out)
    return out, said


def names(data):
    """Every word a reader will see, so its owner can look them over."""
    out = [data['name']] + [r['id'] for r in data['rooms']]
    out += [b['id'] for b in data.get('boxes', []) if not b.get('kind')]
    out += [s['id'] for s in data.get('surfaces', [])]
    out += [t['name'] for key in ('trials', 'screens', 'views') for t in data.get(key, [])]
    return list(dict.fromkeys(out))

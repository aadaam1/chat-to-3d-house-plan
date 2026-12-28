"""One self-contained page with the plan and the 3D view, and the small local server that makes it an editor."""
import html
import json
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .cost import estimate, price_file, read_prices
from .drawing import plan, spread
from .edit import do, footprint, loose_walls, pretty, uneven
from .fabric import FOR, LEVELS
from .furniture import KINDS, front
from .house import House, HouseError
from .local import apply_set, compare, read_local, write_local
from .model import levels, model, name_point
from .rooms import plain, study
from .standards import SETS
from .units import words

WEB = Path(__file__).parent / 'web'


def choices(house):
    """What each part can be made of, as lists for the menus."""
    own = [k for k, v in house.data.get('constructions', {}).items() if k not in ('wall', 'roof', 'floor', 'inner wall', 'inner floor', 'door')]
    return {part: own + names for part, names in FOR.items()} | dict(
        furniture=list(KINDS), glazing=list(house.glazing), insulation=list(LEVELS))


def results(house, folder):
    """Headline results from an earlier run, marked when the house has changed since."""
    from .__main__ import changed
    try:
        s = json.loads((folder / 'summary.json').read_text(encoding='utf-8'))
        rooms = s['room_hours_above_26']
        heated = {r['id'] for r in house.rooms if r['heated']}
        free = 'Cooling off' if 'Cooling off' in s['hours_above_26'] else 'Design'
        hot = 'Hot summer, cooling off' if free == 'Cooling off' else 'Hot summer'
        zone = {house.rooms[i]['id']: z['name'] for z in house.envelope['zones'] for i in z['rooms']}
        worst = max((z for z in rooms if z in {zone[r] for r in heated}), key=rooms.get)
        return dict(heating=s['heating_kWh'], room=worst, worst=s['hours_above_26'][free], hot=s['hours_above_26'].get(hot), hours={r: rooms.get(z, 0) for r, z in zone.items()},
                    daylight={k: round(100 * v / s['hours']) for k, v in s['daylight_hours'].items()}, stale=bool(changed(house, folder)))
    except (OSError, ValueError, KeyError, TypeError, HouseError):
        return None


def content(house, folder=None, live=False, prices=None, full=True, local=None):
    """The plan of each storey and the model, ready to send to the page."""
    m = model(house)
    walls, scale = spread(house), 100
    m['boxes'] = [dict(id=b['id'], kind=b['kind'], min=list(b['min']), max=list(b['max']), faces=front(house, b) if b['kind'] else 'south') for b in house.boxes]
    for r, own in zip(m['rooms'], house.rooms):
        r['name_at'] = [round(v, 2) for v in name_point(house, own)]
    m['uneven'], m['can_roof'] = uneven(house) if live else [], footprint(house) is not None if live else False
    m['loose'] = bool(loose_walls(house)) if live else False
    m['results'] = results(house, folder) if folder else None
    if m['results'] and m['results']['stale'] and not live:
        m['results'] = None
    scale = max(50, 1000 * float(max(walls[1] - walls[0])) / 170)
    # The study takes a moment, so a drag goes without it until the piece is dropped.
    found = study(house) if full else None
    m['study'] = plain(found) if found else None
    m['cost'] = estimate(house, prices) if prices else None
    m['rules'] = compare(house, local) if full and local and local['rules'] else None
    m['local'] = dict(set=local['based_on'], units=local['units'], own=bool(local['rules']) and local['based_on'] not in SETS) if local else dict(set='', units='metric', own=False)
    m['rules_note'] = SETS[local['based_on']]['name'] if local and local['based_on'] in SETS else 'your own rules'
    if house.us and m['study']:
        for c in [c for r in m['study']['rooms'] for c in r['checks']] + m['study']['house']:
            c['text'] = words(c['text'])
    if house.us and m['rules']:
        for r in m['rules']:
            r.update({k: words(r[k]) for k in ('need', 'found', 'where', 'notes')})
    drawn = (lambda svg: re.sub(r'>[^<>]+<', lambda t: words(t[0]), svg)) if house.us else str
    return dict(model=m, plans=[drawn(plan(house, i, scale, live=True, ways=found and found['walk'])) for i, (_, rooms) in enumerate(levels(house)) if not i or live or sum(house.rooms[r]['area'] for r in rooms) > 9])


def sketch_of(house):
    """The hand-drawn layer as scripts for a page. The editor goes without it, since its page is allowed to save files."""
    text = getattr(house, 'sketch', '')
    safe = (text or '').replace('</script', '<\\/script')
    return f'<script>{(WEB / "kit.js").read_text(encoding="utf-8")}</script><script>{safe}</script>' if text else ''


def read_sketch(path):
    file = path.with_name(f'{path.stem} sketch.js')
    return file.read_text(encoding='utf-8') if file.is_file() else ''


def page(house, folder=None, token=None, prices=None, local=None):
    start = content(house, folder, bool(token), prices, local=local)
    if token:
        start.update(data=house.data, token=token, choices=choices(house) | dict(rules=[[k, v['name']] for k, v in SETS.items()]))
    part = {n: (WEB / n).read_text(encoding='utf-8') for n in ('app.css', 'three.js', 'view.js', 'app.js')}
    data = json.dumps(start, ensure_ascii=False).replace('<', '\\u003c')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(house.name)}</title><style>{part["app.css"]}</style>
<header><h1></h1><span class="live"><button id="undo">Undo</button> <button id="redo">Redo</button></span>
<span class="pick" role="group" aria-label="Show"><button data-show="plan" aria-pressed="false">Plan</button><button data-show="both" aria-pressed="true">Both</button><button data-show="three" aria-pressed="false">3D</button></span>
<button id="photo">Save a picture</button><span class="live"><button id="book">Make the PDF</button> <button id="year">Run a year</button> <button id="save" class="main">Save</button></span></header>
<main id="stage" data-show="both"><section id="plan" aria-label="Plan"><div id="storeys"><span id="floors"></span><label><input type="checkbox" id="ways"> Walking paths</label></div><div id="sheet"></div><p id="key" hidden><b>Green</b> leads from the front door to every room. <b>Dashed blue</b> goes from bed to toilet at night. <b>Red</b> marks a gap under 0.80 m.</p></section>
<section id="three" aria-label="3D view"><div id="view"></div><div id="places"></div><div id="sun">
<label>The 21st of <output></output><input id="month" type="range" min="0" max="11" value="5"></label>
<label>Sun time <output></output><input id="hour" type="range" min="0" max="47" value="30"></label>
<label>Cut away above <output></output><input id="cut" type="range" min="0.4" max="9" step="0.1" value="9"></label>
<label>Colour by <select id="colours" style="display:block;margin-top:5px;width:100%;min-height:28px"><option value="materials">Materials</option><option value="heat">Heat loss</option><option value="summer">Hours above 26°C</option></select></label><span id="legend"></span></div></section></main>
<aside aria-label="Details"></aside><div id="say" role="status" hidden></div>
<script type="application/json" id="start">{data}</script><script>{part["three.js"]}</script><script>{part["view.js"]}</script>{"" if token else sketch_of(house)}<script>{part["app.js"]}</script></html>'''


class Editor:
    """Serves the page to this computer only, and changes nothing but the house file it was opened with."""

    def __init__(self, path, folder, port=0):
        self.path, self.folder, self.token = Path(path), Path(folder), secrets.token_urlsafe(18)
        self.state, self.lock = dict(running=False, step='', error=''), threading.Lock()
        self.first = self.path.read_bytes()
        editor = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, body, kind='application/json', status=200):
                body = body if isinstance(body, bytes) else body.encode()
                self.send_response(status)
                self.send_header('Content-Type', kind + ('; charset=utf-8' if kind.startswith(('text', 'application/json')) else ''))
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(body)

            def local(self):
                # Refuse other names for this address, which a hostile page could use to reach in.
                return self.headers.get('Host', '') in (f'127.0.0.1:{editor.port}', f'localhost:{editor.port}')

            def do_GET(self):
                if not self.local():
                    return self.reply('Not here', 'text/plain', 403)
                try:
                    if self.path == '/':
                        return self.reply(page(editor.load(), editor.folder, editor.token, editor.prices(), read_local(editor.path)), 'text/html')
                    kinds = {'.html': 'text/html', '.pdf': 'application/pdf', '.csv': 'text/csv', '.json': 'application/json'}
                    if self.path == '/favicon.ico':
                        return self.reply(b'', 'image/x-icon')
                    if self.path.startswith(('/report/', '/study/')):
                        base = editor.folder if self.path.startswith('/report/') else editor.path.parent
                        name = self.path.split('/', 2)[2].split('?')[0]
                        from urllib.parse import unquote
                        file = base / unquote(name)
                        allowed = editor.study() if base != editor.folder else [f for f in editor.folder.iterdir() if f.is_file()] if editor.folder.is_dir() else []
                        if file in allowed and file.suffix in kinds and file.is_file():
                            return self.reply(file.read_bytes(), kinds[file.suffix])
                except HouseError as err:
                    return self.reply(f'<meta charset="utf-8"><p style="font:18px Arial;margin:60px">The house file needs a correction. {html.escape(str(err))}.</p>', 'text/html', 422)
                self.reply('Not found', 'text/plain', 404)

            def do_POST(self):
                if not self.local() or not secrets.compare_digest(self.headers.get('X-Houseplan', ''), editor.token):
                    return self.reply('{"error": "This page is out of date. Reload it"}', status=403)
                try:
                    size = int(self.headers.get('Content-Length', 0))
                    if size > 8_000_000:
                        raise HouseError('The house file is too large')
                    ask = json.loads(self.rfile.read(size) or b'{}')
                    self.reply(json.dumps(editor.answer(self.path, ask), ensure_ascii=False))
                except HouseError as err:
                    self.reply(json.dumps(dict(error=str(err)[:1].upper() + str(err)[1:])), status=422)
                except Exception as err:  # Whatever happens, the page gets an answer and the editor goes on.
                    self.reply(json.dumps(dict(error=f'That did not work: {err}')), status=400)
        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.port = self.server.server_address[1]
        self.url = f'http://127.0.0.1:{self.port}/'

    def load(self):
        try:
            house = House(json.loads(self.path.read_text(encoding='utf-8')), self.path.parent)
            house.us = read_local(self.path)['units'] == 'us'
            house.sketch = read_sketch(self.path)
            return house
        except json.JSONDecodeError as err:
            raise HouseError(f'{self.path.name} is not valid JSON at line {err.lineno}') from None

    def prices(self):
        file = price_file(self.path)
        return read_prices(file) if file else None

    def study(self):
        return [self.path.with_name(f'{self.path.stem} study{end}') for end in ('.pdf', '.html')]

    def answer(self, path, ask):
        if path == '/do':
            data = ask['data']
            data, house = do(data, ask['action'], ask.get('args', {})) if ask.get('action') else (data, House(data))
            house.folder, local = self.path.parent, read_local(self.path)
            house.us = local['units'] == 'us'
            return dict(data=data, **content(house, self.folder, True, self.prices(), not ask.get('drag'), local))
        if path == '/place':
            # The rules and units belong to the place, so they are kept beside the house file and not in it.
            with self.lock:
                local = read_local(self.path)
                if ask.get('units'):
                    local['units'] = ask['units']
                if ask.get('rules') == 'none':
                    local.update(rules={}, based_on='', skipped=True)
                elif ask.get('rules'):
                    apply_set(local, ask['rules'])
                write_local(self.path, local)
            return dict(saved=True)
        if path == '/save':
            House(ask['data'], self.path.parent)
            with self.lock:
                self.save(ask['data'])
            return dict(saved=True)
        if path == '/progress':
            return self.state
        if path == '/run':
            with self.lock:
                if self.state['running']:
                    raise HouseError('A run is already going')
                house = self.load()
                from .weather import weather_path
                weather_path(house)
                self.state = dict(running=True, step='Starting…', error='')
            threading.Thread(target=self.year, args=(house,), daemon=True).start()
            return dict(started=True)
        if path == '/book':
            from .__main__ import listed
            from .book import make
            from .systems import read_systems
            out = make(self.load(), self.folder, self.study()[0], self.prices(), read_local(self.path), read_systems(self.path), listed(self.path, self.load()))
            return dict(url='/study/' + out.name.replace(' ', '%20'), message=f'Saved as {out.name}' if out.suffix == '.pdf' else 'Open this page and print it to PDF')
        raise HouseError('Not known')

    def save(self, data):
        """Keep the file as it was before this session, then replace it in one step."""
        kept = self.path.with_name(f'{self.path.stem}.before{self.path.suffix}')
        if self.first is not None:
            kept.write_bytes(self.first)
            self.first = None
        part = self.path.with_name(self.path.name + '.part')
        part.write_text(pretty(data), encoding='utf-8')
        part.replace(self.path)

    def year(self, house):
        from .__main__ import run
        error = ''
        try:
            run(house, self.folder, say=lambda text: self.state.update(step=text))
        except Exception as err:  # The page has to hear about any failure.
            error = str(err) or type(err).__name__
        self.state = dict(running=False, step='', error=error)

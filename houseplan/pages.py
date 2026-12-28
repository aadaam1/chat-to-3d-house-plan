"""Help for pages made by hand, or by an AI: numbers filled in from the facts, a check for the rest, pictures to use, and printing.

A number belongs to a page like this:   <b data-fact="heating.year">6,215 kWh</b>
Its text is replaced by the fact each time the page is printed, so it cannot go out of date.
A bar in a chart takes its size from a fact:   <i data-bar="solar.months.jan"></i>   with a height of calc(var(--v) * .1mm).
A number from elsewhere names its source:   <span data-source="Maker's sheet, March 2026">5 kW</span>
"""
import base64
import html
import json
import re
import shutil
import subprocess
import tempfile
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

from .book import PATIENCE, browser, WEB
from .house import HouseError
from .model import model
from .page import sketch_of

SLOT = re.compile(r'(<([a-z][a-z0-9]*)\b[^<>]*?\bdata-fact="([^"]*)"[^<>]*>)([^<]*)(</\2>)', re.I)
BAR = re.compile(r'data-bar="([^"]*)"(?: style="--v:[^"]*")?')
UNITS = r'kWh/m²|kWh|MWh|kWp?|W/m²K?|BTU/h ft² °F|W/K|W|m³/h|m³|m²|sq ft|mm|cm|km|m|°C|°F|°|%|hours?|h|lx|l|litres?|EUR|USD|GBP|CZK|CHF|PLN|SEK|NOK|DKK|HUF|€|\$|£|Kč|zł|Ft'
NUMBER = re.compile(rf'(?P<before>[€$£]\s?)?(?<![\w.,:/-])(?P<n>[−-]?\d[\d,  \u00a0]*(?:\.\d+)?)(?:\s?(?:to|–|-)\s?(?P<m>\d[\d,\u00a0]*(?:\.\d+)?))?(?P<gap>\s|\u00a0)?(?P<unit>{UNITS})?(?![\w²³])')
SAME = {'kWp': 'kW', 'hour': 'hours', 'h': 'hours', 'litre': 'l', 'litres': 'l', '€': 'EUR', '$': 'USD', '£': 'GBP', 'Kč': 'CZK', 'zł': 'PLN', 'Ft': 'HUF'}
SCALE = {'MWh': ('kWh', 1000), 'cm': ('m', .01), 'mm': ('m', .001), 'W': ('kW', .001)}
SILENT = {'script', 'style', 'svg', 'title', 'template', 'noscript'}
EMPTY = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


def fill(text, facts):
    """The page with every fact written in fresh. Returns it, the facts that changed and the names that do not exist."""
    changed, unknown = [], []

    def size(m):
        fact = facts.get(m[1])
        if not fact or not isinstance(fact['value'], (int, float)):
            unknown.append(m[1])
            return m[0]
        return f'data-bar="{m[1]}" style="--v:{fact["value"]:g}"'

    def put(m):
        opening, _, key, old, closing = m.groups()
        fact = facts.get(key)
        if not fact:
            unknown.append(key)
            return m[0]
        new = html.escape(fact['text'], quote=False)
        if re.search(r'\bdata-as="number"', opening):
            new = re.sub(r'\s?[^\d.,\s].*$', '', new) if fact.get('unit') else new
        if old.strip() and html.unescape(old).strip() != html.unescape(new):
            changed.append((key, old.strip(), new))
        return opening + new + closing
    return BAR.sub(size, SLOT.sub(put, text)), changed, unknown


class Reader(HTMLParser):
    """Collects the words a reader sees with the line they are on, and what each belongs to."""

    def __init__(self):
        super().__init__()
        self.open, self.words, self.files, self.slots, self.count = [], [], [], [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for k in ('src', 'href', 'poster'):
            if a.get(k) and (tag != 'a'):
                self.files.append((self.getpos()[0], tag, a[k]))
        if 'data-fact' in a:
            self.slots.append(a['data-fact'])
        if tag not in EMPTY:
            self.open.append((tag, a))

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, -1, -1):
            if self.open[i][0] == tag:
                del self.open[i:]
                return

    def handle_data(self, data):
        if not data.strip() or any(t in SILENT for t, _ in self.open):
            return
        held = next((k for _, a in reversed(self.open) for k in ('data-fact', 'data-source') if k in a), None)
        if held == 'data-source' and not next(a['data-source'] for _, a in reversed(self.open) if 'data-source' in a):
            held = None
        self.words.append((self.getpos()[0], data, held))


def plain(v):
    return float(re.sub(r'[,\s\u00a0]', '', v).replace('−', '-'))


def matches(number, unit, facts):
    """Facts that this number could be quoting: the same unit, and equal once rounded as printed."""
    shown = re.sub(r'[,\s\u00a0−-]', '', number)
    value, digits = abs(plain(number)), len(shown.split('.')[1]) if '.' in shown else 0
    size = 10. ** -digits
    # 6,200 is a fair way to write 6,215.
    zeros = len(shown) - len(shown.rstrip('0')) if not digits and len(shown) > 2 else 0
    size *= 10 ** min(zeros, max(0, len(shown) - 2))
    out = []
    for key, f in facts.items():
        own = f.get('unit', '')
        for v in f['value'] if isinstance(f['value'], list) else [f['value']]:
            if isinstance(v, str):
                continue
            a, b, x, y = value, abs(v), unit, own
            step = size
            if x in SCALE:
                x, k = SCALE[x]
                a, step = a * k, step * k
            if y in SCALE:
                y, k = SCALE[y]
                b *= k
            if x == y and abs(a - b) <= step / 2 + 1e-9:
                out.append(key)
                break
        else:
            if f'{number.strip()} {unit}' == f['text']:
                out.append(key)
    return out


def inspect(text, facts, folder):
    """Problems on a hand-made page, as (line, kind, message). Kinds are wrong, loose and note."""
    out, reader = [], Reader()
    reader.feed(text)
    simple = [m[3] for m in SLOT.finditer(text)]
    for m in BAR.finditer(text):
        if not isinstance(facts.get(m[1], {}).get('value'), (int, float)):
            out.append((text.count('\n', 0, m.start()) + 1, 'wrong', f'There is no number called {m[1]} for this bar'))
    for key in reader.slots:
        if key not in facts:
            near = [k for k in facts if key.split('.')[-1] in k][:4]
            out.append((0, 'wrong', f'There is no fact called {key}.' + (f' Close ones: {", ".join(near)}' if near else '')))
        elif key in simple:
            simple.remove(key)
        else:
            out.append((0, 'wrong', f'The element for {key} holds other tags. Keep only the number in it'))
    for line, words, held in reader.words:
        if held:
            continue
        for m in NUMBER.finditer(words):
            unit = m['unit'] or (m['before'] or '').strip()
            unit = SAME.get(unit, unit)
            if not unit:
                continue
            for n in (v for v in (m['n'], m['m']) if v):
                near = matches(n, unit, facts)
                said = f'{n.strip()} {unit}'
                where = ' '.join(words[max(0, m.start() - 30):m.end() + 20].split())
                if near:
                    out.append((line, 'note', f'{said} is typed by hand. It fits {", ".join(near[:3])}, so mark it with data-fact: “{where}”'))
                else:
                    out.append((line, 'loose', f'{said} is not among the facts. Correct it, or name where it comes from with data-source: “{where}”'))
    for line, tag, src in reader.files:
        if src.startswith(('data:', '#', 'mailto:')):
            continue
        if re.match(r'(https?:)?//', src):
            out.append((line, 'wrong', f'{tag} is loaded from the internet: {src[:80]}. Keep a copy next to the page'))
        elif not (folder / urllib.parse.unquote(src.split('?')[0].split('#')[0])).is_file():
            out.append((line, 'wrong', f'{src[:80]} was not found next to the page'))
    return out


# Runs in the page once fonts and pictures are there. A sheet is any element with the class "sheet", or else each section.
LOOK = r'''addEventListener('load',()=>{const tell=d=>{const p=document.createElement('pre');p.id='houseplan-look';p.textContent=JSON.stringify(d);document.body.append(p)};try{
const out=[],sheets=document.querySelectorAll('.sheet').length?document.querySelectorAll('.sheet'):document.querySelectorAll('body section'),mm=96/25.4
const said=e=>(e.textContent||e.alt||e.tagName).trim().replace(/\s+/g,' ').slice(0,50)
sheets.forEach((s,i)=>{const b=s.getBoundingClientRect(),n=i+1,add=(e,t)=>out.push([n,t+': “'+said(e)+'”'])
let worst=null,past=0;const texts=[]
for(const e of s.querySelectorAll('*')){const c=getComputedStyle(e),r=e.getBoundingClientRect();if(!r.width||!r.height||c.visibility==='hidden')continue
if(!e.closest('svg')||e.tagName==='svg'){const d=Math.max(r.right-b.right,r.bottom-b.bottom,b.left-r.left,b.top-r.top);if(d>past+1&&!crop(e,s)&&!e.hasAttribute('data-bleed')&&!e.closest('[data-bleed]')){past=d;worst=e}}
const own=[...e.childNodes].some(k=>k.nodeType===3&&k.textContent.trim())
if(own){const g=e.closest('svg'),k=g&&g.viewBox.baseVal.width?g.getBoundingClientRect().width/g.viewBox.baseVal.width:1,f=parseFloat(c.fontSize)*k/mm;if(f<2.2)out.push([n,'Text only '+f.toFixed(1)+' mm high, hard to read on paper: “'+said(e)+'”'])
if(!g)for(const k of e.childNodes)if(k.nodeType===3&&k.textContent.trim()){const q=document.createRange();q.selectNodeContents(k);for(const t of q.getClientRects()){const h=Math.min(t.height,parseFloat(c.fontSize))*.7,y=(t.top+t.bottom)/2;texts.push([e,{left:t.left,right:t.right,top:y-h/2,bottom:y+h/2}])}}}
if(c.overflow!=='visible'&&e.textContent.trim()&&e.scrollHeight>e.clientHeight+3&&!g_(e))add(e,'Cut off inside its box by '+Math.round((e.scrollHeight-e.clientHeight)/mm)+' mm')}
if(worst)add(worst,'Runs '+Math.round(past/mm)+' mm past the edge of the page')
const told=new Set;for(let a=0;a<texts.length;a++)for(let c=a+1;c<texts.length;c++){const[x,p]=texts[a],[y,q]=texts[c];if(x===y||told.has(x))continue
const w=Math.min(p.right,q.right)-Math.max(p.left,q.left),h=Math.min(p.bottom,q.bottom)-Math.max(p.top,q.top);if(w>3&&h>2&&told.add(x))out.push([n,'Text on top of text: “'+said(x)+'” and “'+said(y)+'”'])}
s.querySelectorAll('img').forEach(i=>{if(!i.naturalWidth)add(i,'Picture did not load '+i.src.slice(-40));else{const r=i.getBoundingClientRect(),dpi=i.naturalWidth/(Math.min(r.width,r.height*i.naturalWidth/i.naturalHeight)/96);if(dpi<100&&!/svg/.test(i.src))add(i,'Picture is only '+Math.round(dpi)+' dots an inch, use a larger one: '+i.src.slice(-40))}})})
function g_(e){return e.closest('svg')}
// A picture inside a smaller frame that hides the rest is a crop, made on purpose.
function crop(e,s){if(e.tagName!=='IMG')return false;for(let p=e.parentElement;p&&p!==s;p=p.parentElement)if(getComputedStyle(p).overflow!=='visible')return true;return false}
tell({sheets:sheets.length,out:out.slice(0,80)})}catch(e){tell({sheets:0,out:[],error:String(e)})}})'''


def chrome(source, *more, temp, wait=PATIENCE):
    tool = browser()
    if not tool:
        raise HouseError('No Chrome, Edge or Chromium was found. Open the page in any browser and print it from there')
    call = [tool, '--headless=new', f'--user-data-dir={temp}/profile', '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-background-networking',
            '--enable-unsafe-swiftshader', *more, Path(source).resolve().as_uri()]
    try:
        return subprocess.run(call, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=wait)
    except subprocess.TimeoutExpired:
        raise HouseError('The browser took too long') from None


def look(page, temp):
    """What the browser sees on each sheet: words that do not fit, overlap or are too small, and missing pictures."""
    # The copy sits beside the page so that its pictures are found.
    with tempfile.NamedTemporaryFile('w', suffix='.html', dir=page.parent, prefix='.look-', delete=False, encoding='utf-8') as f:
        f.write(page.read_text(encoding='utf-8') + f'<script>{LOOK}</script>')
    try:
        done = chrome(f.name, '--window-size=1588,1123', '--virtual-time-budget=20000', '--dump-dom', temp=temp)
    finally:
        Path(f.name).unlink()
    found = re.search(r'<pre id="houseplan-look">(.*?)</pre>', done.stdout, re.S)
    if not found:
        raise HouseError('The browser could not lay out the page. Try again, or open it in a browser to see what is wrong')
    data = json.loads(html.unescape(found[1]))
    if data.get('error'):
        raise HouseError(f'The page could not be checked: {data["error"]}')
    return data


def photograph(drawn, out):
    """A drawing saved as a picture, or as SVG where no browser is found. Returns the file."""
    wide, high, svg = drawn
    if not browser():
        out = out.with_name(out.name + '.svg')
        out.write_text(svg, encoding='utf-8')
        return out
    out = out.with_name(out.name + '.png')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        src, made = Path(temp) / 'drawn.html', Path(temp) / 'drawn.png'
        src.write_text(f'<!doctype html><meta charset="utf-8"><style>body{{margin:0}}svg{{display:block}}</style>{svg}', encoding='utf-8')
        chrome(src, f'--window-size={wide},{high}', '--hide-scrollbars', '--force-device-scale-factor=1', f'--screenshot={made}', temp=temp)
        if not made.exists():
            raise HouseError('The browser could not draw the picture')
        shutil.copyfile(made, out)
    return out


def printed(page, out, temp):
    made = Path(temp) / 'page.pdf'
    done = chrome(page, '--no-pdf-header-footer', f'--print-to-pdf={made}', temp=temp)
    if not made.exists() or made.stat().st_size < 1000:
        raise HouseError(f'The browser could not print the page. {done.stderr.strip()[-300:]}')
    shutil.copyfile(made, out)
    return len(re.findall(rb'/Type\s*/Page\b(?!s)', out.read_bytes()))


# Draws every view, the sketch's own included, and leaves each as a picture in the page.
SHOOT = """const M=JSON.parse(document.getElementById('model').textContent),box=document.getElementById('dark'),S=JSON.parse(document.getElementById('ask').textContent)
try{const v=createView(box);v.set(M);for(const w of M.views){if(S.only.length&&!S.only.includes(w.name))continue;const i=document.createElement('img');i.dataset.name=w.name;i.src=v.still(w,S.wide,S.high,{month:(S.month??w.month??6)-1,half:Math.round((S.hour??w.hour??15)*2)});document.body.append(i)}}
catch(err){box.dataset.problem=err.message}"""


def pictures(house, folder, month=None, hour=None, wide=2000, high=1333, only=()):
    """Every view of the model as a JPEG, for pages made by hand."""
    encode = lambda v: json.dumps(v, ensure_ascii=False).replace('<', '\\u003c')
    ask = dict(month=month, hour=hour, wide=wide, high=high, only=list(only))
    parts = ''.join(f'<script>{(WEB / n).read_text(encoding="utf-8")}</script>' for n in ('three.js', 'view.js'))
    text = (f'<!doctype html><meta charset="utf-8"><div id="dark" style="width:300px;height:200px"></div><script type="application/json" id="model">{encode(model(house))}</script>'
            f'<script type="application/json" id="ask">{encode(ask)}</script>{parts}{sketch_of(house)}<script>{SHOOT}</script>')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        src = Path(temp) / 'views.html'
        src.write_text(text, encoding='utf-8')
        # The pictures are drawn while the page loads, by the real clock, so that a slow computer can take fewer passes.
        done = chrome(src, '--dump-dom', temp=temp)
    wrong = re.search(r'data-problem="([^"]+)"', done.stdout)
    if wrong:
        raise HouseError(html.unescape(wrong[1]))
    found = re.findall(r'<img data-name="([^"]*)" src="data:image/jpeg;base64,([^"]+)"', done.stdout)
    if not found:
        raise HouseError('No pictures came out. Check the view names, or whether the sketch file has a mistake in its code')
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, raw in found:
        path = folder / (' '.join(re.sub(r'[^\w .-]+', ' ', html.unescape(name)).split()) + '.jpg')
        path.write_bytes(base64.b64decode(raw))
        out.append(path)
    return out

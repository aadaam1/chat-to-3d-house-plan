/* The page around the plan and the 3D view. With a server it edits the house, without one it only shows it. */
'use strict'
const $ = s => document.querySelector(s), START = JSON.parse($('#start').textContent), LIVE = !!START.token
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
let now = START, picked = null, storey = 0, past = [], ahead = [], saved = JSON.stringify(START.data), before = START.model.facts.losses, busy = false, waiting = null
let view = null
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]))
let hush
function say(text, bad) {
  const box = $('#say')
  box.textContent = text; box.className = bad ? 'bad' : ''; box.hidden = false
  clearTimeout(hush); hush = setTimeout(() => { box.hidden = true }, bad ? 6500 : 3200)
}
async function ask(path, body) {
  let r
  try { r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Houseplan': START.token}, body: JSON.stringify(body)}) }
  catch { throw new Error('The editor has stopped. Start it again from the terminal, then reload. Your last save is safe') }
  const out = await r.json()
  if (!r.ok || out.error) throw new Error(out.error || 'Something went wrong')
  return out
}
/* One change at a time. base lets a drag keep starting from the house as it was when the drag began. */
async function act(action, args, {base, keep = true, quiet = false} = {}) {
  if (quiet && busy) { waiting = [action, args, {base, keep, quiet}]; return false }
  // A drag only needs its latest step. Everything else waits its turn.
  while (busy) await new Promise(r => setTimeout(r, 15))
  busy = true
  base = base || now.data
  let ok = false
  try {
    const next = await ask('/do', {data: base, action, args, drag: quiet})
    if (keep) { past.push(base); ahead = [] }
    take(next); ok = true
    if (action === 'change' && args.key === 'id') picked = {kind: args.kind, id: args.value}
  } catch (e) { if (!quiet) say(e.message, true) }
  busy = false
  render()
  if (waiting) { const w = waiting; waiting = null; return act(...w) }
  return ok
}
function take(next) { if (!next.model.study) { next.model.study = now.model.study; next.model.moving = true } now = {...now, ...next}; if (view) view.set(now.model) }
const find = p => p && ({wall: now.model.walls, opening: now.model.openings, room: now.model.rooms, box: now.model.boxes}[p.kind] || []).find(x => x.id === p.id)
function pick(p) { picked = find(p) ? p : null; if (view) { view.state.picked = picked && picked.id; view.apply() } render() }
async function back(from, to) {
  if (busy || !from.length) return
  const target = from.pop()
  to.push(now.data)
  try { take(await ask('/do', {data: target})) } catch (e) { say(e.message, true) }
  render()
}

/* Panel */
const field = (label, input, wide) => `<label class="row${wide ? ' wide' : ''}"><span>${label}</span>${input}</label>`
const num = (key, v, step = .05, more = '') => `<input type="number" step="${step}" data-key="${key}" value="${v ?? ''}" ${more}>`
const cap = s => s && s[0].toUpperCase() + s.slice(1)
const list = (key, options, v, blank) => `<select data-key="${key}">${blank ? `<option value="">${blank}</option>` : ''}${options.map(o => { const [a, b] = Array.isArray(o) ? o : [o, cap(o)]; return `<option value="${esc(a)}"${a === v ? ' selected' : ''}>${esc(b)}</option>` }).join('')}</select>`
const tick = (key, v) => `<input type="checkbox" data-key="${key}"${v ? ' checked' : ''}>`
const fact = (label, v) => `<div class="row"><span class="soft">${label}</span><b>${v}</b></div>`
const metres = v => now.model.us ? feet(v) : v.toFixed(2) + ' m'
const feet = v => { const n = Math.round(v / .0254); return n >= 12 ? `${Math.floor(n / 12)}′ ${n % 12}″` : `${n}″` }
const area = v => now.model.us ? Math.round(v / .09290304).toLocaleString('en-GB') + ' sq ft' : v + ' m²'
function layers(w) {
  if (!w.layers.length) return ''
  return `<div class="layers">${w.layers.map(([n, mm, c]) => `<i style="flex:${mm};background:${c}" title="${esc(n)} ${mm} mm"></i>`).join('')}</div><p class="soft">From inside: ${w.layers.map(([n, mm]) => esc(n) + ' ' + mm + ' mm').join(', ')}.</p>`
}
function bars() {
  const l = now.model.facts.losses, total = Object.values(l).reduce((a, b) => a + b, 0), old = Object.values(before).reduce((a, b) => a + b, 0), most = Math.max(...Object.values(l), ...Object.values(before))
  const same = Math.abs(total - old) < .5
  return `<h3>Heat lost for each degree colder outside</h3><p><b>${total.toFixed(0)} W/K</b>${same ? '' : ` <span class="soft">was ${old.toFixed(0)} when opened</span>`}</p><div class="bars">${Object.entries(l).map(([k, v]) => `<div><span>${k}</span><span><i style="width:${100 * v / most}%"></i>${same ? '' : `<i class="was" style="width:${100 * (before[k] || 0) / most}%"></i>`}</span><b>${v.toFixed(0)}</b></div>`).join('')}</div><p class="soft">Lower is better. At −10°C outside and 20°C inside, this house needs about ${(total * 30 / 1000).toFixed(1)} kW before sun and people help.</p>`
}
const MARK = {good: ['✓', 'Works well'], tight: ['!', 'Tight'], poor: ['×', 'Does not work'], note: ['i', 'Note']}
const mark = k => `<i class="mark is-${k}" role="img" aria-label="${MARK[k][1]}">${MARK[k][0]}</i>`
const checks = list => `<ul class="checks">${list.map(c => `<li>${mark(c.mark)}<span>${esc(c.text)}</span></li>`).join('')}</ul>`
function works() {
  const s = now.model.study
  if (!s) return ''
  const row = r => { const n = k => r.checks.filter(c => c.mark === k).length, worst = n('poor') ? 'poor' : n('tight') ? 'tight' : n('good') ? 'good' : 'note', count = n('poor') + n('tight'); return `<button class="room" data-room="${esc(r.id)}">${mark(worst)}<span>${esc(r.id)}</span><span class="soft">${count ? count + (count > 1 ? ' things to look at' : ' thing to look at') : worst === 'good' ? 'works well' : r.checks.length ? 'see notes' : ''}</span></button>` }
  return `<h3>How the rooms work</h3><div class="rooms">${s.rooms.map(row).join('')}</div>${LIVE ? '<div class="buttons"><button data-furnish>Furnish empty rooms</button></div>' : ''}
    <h3>The house as a whole</h3>${checks(s.house)}${s.trips.length ? `<h3>Everyday walks</h3>${s.trips.map(t => fact(esc(t.name), now.model.us ? feet(t.metres) : t.metres.toFixed(1) + ' m')).join('')}` : ''}`
}
const money = v => { if (v <= 0) return '0'; const s = 10 ** Math.max(0, Math.floor(Math.log10(v)) - 2); return (Math.round(v / s) * s).toLocaleString('en-GB') }
function cost() {
  const c = now.model.cost
  if (!c) return ''
  const w = c.whole, whole = w ? `<p class="soft">Published prices for a whole house, ${money(w.low)} to ${money(w.high)} for each ${esc(w.unit)}, would make it ${money(w.total[0])} to ${money(w.total[1])} ${esc(c.currency)}.</p>` : ''
  if (!c.rows.length) return `<h3>Cost</h3>${whole || '<p class="soft">The price file has no prices yet.</p>'}`
  return `<h3>Cost</h3><p><b>${money(c.total[0])} to ${money(c.total[1])} ${esc(c.currency)}</b><br><span class="soft">${money(c.per_m2[0])} to ${money(c.per_m2[1])} for each ${esc(c.area)} of heated floor${c.region ? ', ' + esc(c.region) : ''}</span></p>${whole}
    <details><summary>Item by item</summary>${c.rows.map(r => fact(esc(r.label), `${money(r.total[0])} to ${money(r.total[1])}`)).join('')}${c.shares.map(r => fact(esc(r.label), `${money(r.total[0])} to ${money(r.total[1])}`)).join('')}</details>
    ${c.missing.length ? `<p class="soft">Not in the total, since no price is known yet: ${c.missing.map(esc).join(', ')}.</p>` : ''}${c.doubts.length ? `<p class="soft">${c.doubts.length} price${c.doubts.length > 1 ? 's have' : ' has'} no source, no date or an old one.</p>` : ''}`
}
/* Local rules sit beside the room checks. They compare sizes and never say what a permit office would. */
function rules() {
  const r = now.model.rules, l = now.model.local
  if (!LIVE && !r) return ''
  const sets = [...START.choices?.rules || []], pickers = LIVE ? `<label class="row"><span>Compare with</span><select id="rules">${l.own ? '<option value="" selected>Your own rules</option>' : ''}<option value="none"${l.set || l.own ? '' : ' selected'}>No rules</option>${sets.map(([k, n]) => `<option value="${k}"${k === l.set ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select></label>
    <label class="row"><span>Show sizes in</span><select id="units"><option value="metric">Metres</option><option value="us"${l.units === 'us' ? ' selected' : ''}>Feet and inches</option></select></label>` : ''
  const line = c => `<li>${mark(c.mark)}<span>${esc(c.label)}: ${esc(c.need)}${c.found ? `, here ${esc(c.found)} (${esc(c.where)})` : ''}<br><small class="soft">${esc(c.source.name || 'No source given')}${c.section ? ', ' + esc(c.section) : ''}${c.notes ? '. ' + esc(c.notes) : ''}</small></span></li>`
  const low = r ? r.filter(c => c.mark === 'poor') : [], rest = r ? r.filter(c => c.mark !== 'poor') : []
  return `<h3>Local rules</h3>${pickers}${r ? `<ul class="checks">${low.map(line).join('')}</ul>${low.length ? '' : '<p class="soft">Every size that could be compared meets them.</p>'}<details><summary>${low.length ? `The other ${rest.length}` : 'See the sizes'}</summary><ul class="checks">${rest.map(line).join('')}</ul></details><p class="soft">${LIVE ? '' : esc(now.model.rules_note) + '. '}This compares sizes only. It is not a permit check.</p>` : ''}`
}
function housePanel() {
  const m = now.model, f = m.facts, d = now.data, r = m.results
  let out = `<h2>${LIVE ? 'The whole house' : 'The house'}</h2>${fact('Heated floor', area(f.floor_m2))}${fact('Rooms', f.rooms)}${fact('Windows', area(f.glass_m2))}` + works()
  if (LIVE) {
    const made = d.constructions || {}, named = k => { const v = made[k]; return typeof v === 'string' ? v : v && v.type || '' }
    out += `<h3>Made of</h3>${field('Insulation', list('insulation', [['basic', 'Basic'], ['good', 'Good'], ['passive', 'Passive house']], typeof d.insulation === 'string' ? d.insulation : d.insulation ? '' : 'good', typeof d.insulation === 'object' ? 'Own values' : ''))}`
    for (const [k, label] of [['wall', 'Outside walls'], ['roof', 'Roof'], ['floor', 'Ground floor'], ['inner wall', 'Inner walls']]) out += field(label, list('construction ' + k, START.choices[k], named(k), made[k] && !named(k) ? 'Own layers' : 'Standard'))
    if (m.can_roof) out += `<h3>New roof</h3><div class="row"><span>Shape</span><select id="style"><option value="gable">Gable</option><option value="shed">Single slope</option><option value="flat">Flat</option></select></div><div class="row"><span>Pitch, degrees</span><input id="pitch" type="number" value="35" step="1"></div><div class="row"><span>Wall height at eaves, m</span><input id="eaves" type="number" value="2.8" step=".1"></div><div class="buttons"><button id="roof">Replace the roof</button></div>`
    if (m.uneven.length) out += `<div class="note">Window tops do not line up on ${m.uneven.map(u => esc(u[0])).join(', ')}.<div class="buttons" style="margin-bottom:0"><button data-act="line_up">Line up windows</button></div></div>`
  }
  if (m.loose) out += '<div class="note">Some outside walls are drawn thicker or thinner than their layers.<div class="buttons" style="margin-bottom:0"><button data-act="fit_walls">Fit walls to layers</button></div></div>'
  out += rules() + cost() + bars()
  if (r) out += `<h3>The simulated year</h3>${r.stale ? '<p class="soft">From before your latest changes. Run a year again to update it.</p>' : ''}${fact('Heating', r.heating.toLocaleString('en-GB') + ' kWh')}${fact(esc(r.room) + ' above 26°C', r.worst + ' h')}${r.hot != null ? fact('In a hotter summer', r.hot + ' h') : ''}${LIVE ? '<div class="buttons"><button id="report">Open the full report</button></div>' : ''}`
  if (LIVE) out += `<h3>Add one piece</h3><p class="soft">It lands in the ${picked && picked.kind === 'room' ? 'chosen' : 'largest'} room. Then drag it.</p><div class="furniture">${START.choices.furniture.map(k => `<button data-add="${k}">${k === 'tv' ? 'TV' : k[0].toUpperCase() + k.slice(1)}</button>`).join('')}</div>`
  if (m.notes.length) out += `<h3>Worth checking</h3><ul>${m.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>`
  return out
}
// Left and right are as seen by someone who stands in front of it.
const sides = p => { const own = {fridge: ['hinge', 'Door hangs on the', 'Away from the worktop'], kitchen: ['sink', 'Sink on the', 'By the window']}[p.kind], b = own && now.data.boxes.find(b => b.id === p.id); return b ? field(own[1], list(own[0], [['', own[2]], ['left', 'Left'], ['right', 'Right']], b[own[0]] || '')) : '' }
function panel() {
  const p = find(picked), m = now.model
  if (!p) return housePanel()
  const k = picked.kind, close = `<div class="buttons"><button data-close>Back to the whole house</button></div>`
  if (k === 'wall') {
    const long = Math.hypot(p.b[0] - p.a[0], p.b[1] - p.a[1])
    return `<h2>${esc(p.id)}</h2><p class="soft">${p.outside ? 'Outside wall' : 'Inner wall'}, ${metres(long)} long</p>${LIVE ? '<p>Drag it on the plan, or use the arrow keys for 5 cm steps. Rooms and roof follow.</p>' : ''}
      ${LIVE ? field('Made of', list('construction', START.choices[p.outside ? 'wall' : 'inner wall'], (now.data.walls.find(w => w.id === p.id) || {}).construction || '', 'As the others')) + field('Thickness, m', num('thickness', p.thickness, .01)) : fact('Made of', esc(p.made)) + fact('Thickness', metres(p.thickness))}
      ${fact('Heat loss, U-value', p.U + ' W/m²K')}${layers(p)}
      ${LIVE ? `<div class="buttons"><button data-open="window">Add window</button><button data-open="door">Add door</button>${p.outside ? '' : '<button data-open="open">Add opening</button><button data-remove>Remove wall</button>'}</div>` : ''}${close}`
  }
  if (k === 'opening') {
    const o = now.data && now.data.walls.flatMap(w => w.openings || []).find(o => o.id === p.id)
    return `<h2>${esc(p.id)}</h2><p class="soft">In ${esc(p.wall)}. ${p.area} m²${p.rooms.length ? ', ' + p.rooms.map(esc).join(' to ') : ''}</p>${LIVE && o ? `${field('Name', `<input data-key="id" value="${esc(p.id)}">`)}${field('Kind', list('kind', [['window', 'Window'], ['door', 'Door'], ['open', 'Opening']], p.kind))}
      ${o.outline ? '<p class="soft">This one has a free shape. Edit its outline in the house file.</p>' : field('Width, m', num('width', o.width)) + field('Bottom, m', num('sill', o.sill ?? 0)) + field('Top, m', num('head', o.head))}
      ${p.kind === 'window' ? field('Panes side by side', num('panes', o.panes ?? 1, 1, 'min="1"')) + field('Glass', list('glazing', START.choices.glazing, o.glazing || 'clear')) : ''}
      ${p.kind === 'open' ? '' : field('Share that opens', num('opens', o.opens, .05, `min="0" max="1" placeholder="${p.kind === 'window' ? 'tilted' : 'usual'}"`))}
      <div class="buttons"><button data-remove>Remove</button></div>` : ''}${close}`
  }
  if (k === 'room') {
    const r = now.data && now.data.rooms.find(r => r.id === p.id)
    const own = m.study && m.study.rooms.find(q => q.id === p.id)
    const d = m.results && m.results.daylight[p.id], hot = m.results && m.results.hours[p.id]
    return `<h2>${esc(p.id)}</h2><p class="soft">${p.area} m²${p.shares.length ? ', open to ' + p.shares.map(esc).join(' and ') : ''}</p>${LIVE ? `${field('Name', `<input data-key="id" value="${esc(p.id)}">`)}${field('Open to the roof', tick('open_to_roof', r.open_to_roof))}${r.open_to_roof ? '' : field('Ceiling height, m', num('height', r.height))}${field('Heated', tick('heated', r.heated !== false))}${field('Daylight wanted, lux', num('goal_lx', r.goal_lx ?? 300, 50))}` : ''}
      ${own && own.checks.length ? `<h3>How it works</h3>${checks(own.checks)}` : ''}${LIVE ? '<div class="buttons"><button data-furnish="room">Furnish it</button><button data-furnish="again">Clear and furnish again</button></div>' : ''}
      ${d != null ? fact('Daylight is enough', d + '% of the day') : ''}${hot != null ? fact('Above 26°C', hot + ' h a year') : ''}
      ${LIVE ? `<h3>Split in two</h3><div class="buttons"><button data-split="x">Left and right</button><button data-split="y">Top and bottom</button></div><p class="soft">A new wall goes across the middle. Drag it from there.</p>` : ''}${close}`
  }
  const size = p.max.map((v, i) => v - p.min[i]), side = ['east', 'west'].includes(p.faces)
  return `<h2>${esc(p.id)}</h2>${LIVE ? `${p.kind ? '<p>Drag it on the plan.</p>' : ''}${field('Name', `<input data-key="id" value="${esc(p.id)}">`)}${field('Width, m', num('width', +(size[side ? 1 : 0]).toFixed(2)))}${field('Depth, m', num('depth', +(size[side ? 0 : 1]).toFixed(2)))}${field('Height, m', num('height', +size[2].toFixed(2)))}${sides(p)}<div class="buttons"><button data-act="turn_box">Turn</button><button data-remove>Remove</button></div>` : ''}${close}`
}

/* Drawing the page */
const places = () => { $('#places').innerHTML = now.model.views.map((v, i) => `<button data-view="${i}">${esc(v.name)}</button>`).join('') }
function render() {
  const m = now.model
  $('h1').textContent = m.name
  if (storey >= now.plans.length) storey = 0
  $('#plan').classList.toggle('showways', $('#ways').checked)
  $('#key').hidden = !$('#ways').checked
  $('#floors').innerHTML = now.plans.length > 1 ? now.plans.map((_, i) => `<button data-storey="${i}" aria-pressed="${i === storey}">${i ? 'Level ' + i : 'Ground'}</button>`).join('') : ''
  $('#sheet').innerHTML = now.plans[storey]
  if (picked) document.querySelectorAll(`#sheet [data-${picked.kind}]`).forEach(e => e.classList.toggle('on', e.dataset[picked.kind] === picked.id))
  const side = $('aside'), top = side.scrollTop, focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.key : null
  side.innerHTML = panel()
  side.scrollTop = top
  if (focus && side.contains) { const f = side.querySelector(`[data-key="${focus}"]`); if (f) f.focus() }
  places()
  if (LIVE) {
    $('#undo').disabled = !past.length; $('#redo').disabled = !ahead.length
    const dirty = JSON.stringify(now.data) !== saved
    $('#save').disabled = !dirty; $('#save').textContent = dirty ? 'Save' : 'Saved'
  }
}
function light() {
  if (!view) return
  view.state.month = +$('#month').value; view.state.half = +$('#hour').value
  const h = view.state.half
  $('#sun output').textContent = MONTHS[view.state.month]
  $('#hour').previousElementSibling.textContent = `${String(h >> 1).padStart(2, '0')}:${h % 2 ? '30' : '00'}`
  const top = +$('#cut').max, c = +$('#cut').value
  view.state.cut = c > top - .15 ? null : c
  $('#cut').previousElementSibling.textContent = view.state.cut == null ? 'whole' : c.toFixed(1) + ' m'
}
/* The sliders moved. Trees lose their leaves with the month, so that needs them drawn again. */
function sunlight() { const old = view && view.state.month; light(); if (view) old !== view.state.month && now.model.trees.length ? view.set(now.model) : view.apply() }
/* Goes to a camera. One with its own time of day borrows the sliders, and the next one without gets them back. */
let kept = null
function go(v) {
  const m = $('#month'), h = $('#hour'), own = v.month != null || v.hour != null
  if (own) kept ||= [m.value, h.value]
  if (kept) { [m.value, h.value] = kept; if (!own) kept = null }
  if (v.month != null) m.value = v.month - 1
  if (v.hour != null) h.value = Math.round(v.hour * 2)
  $('#cut').value = $('#cut').max
  sunlight()
  if (view) view.show(v)
}
document.addEventListener('click', e => {
  const b = e.target.closest('button')
  if (!b) return
  const d = b.dataset
  if (d.show) { $('#stage').dataset.show = d.show; document.querySelectorAll('[data-show]').forEach(x => x.tagName === 'BUTTON' && x.setAttribute('aria-pressed', x === b)); if (view) view.fit() }
  if (d.storey) { storey = +d.storey; render() }
  if (d.view) go(now.model.views[+d.view])
  if ('close' in d) pick(null)
  if (d.room) { const r = now.model.study.rooms.find(r => r.id === d.room); storey = Math.min(r.level, now.plans.length - 1); pick({kind: 'room', id: d.room}); const v = now.model.views.find(v => v.name === d.room); if (v) go(v) }
  if ('furnish' in d) act('furnish', d.furnish ? {room: picked.id, fresh: d.furnish === 'again'} : {})
  if ('remove' in d) { const p = picked; picked = null; act('remove', {kind: p.kind, name: p.id}).then(ok => { if (!ok) { picked = p; render() } }) }
  if (d.open) act('add_opening', {wall: picked.id, kind: d.open}).then(ok => ok && pick({kind: 'opening', id: now.model.openings[now.model.openings.findIndex(o => !past.at(-1).walls.some(w => (w.openings || []).some(q => q.id === o.id)))].id}))
  if (d.split) { const r = find(picked), i = d.split === 'x' ? 0 : 1, v = r.outline.map(p => p[i]); act('split_room', {name: picked.id, across: d.split, at: (Math.min(...v) + Math.max(...v)) / 2}) }
  if (d.add) { const r = picked && picked.kind === 'room' ? find(picked) : now.model.rooms.reduce((a, b) => b.area > a.area ? b : a); act('add_box', {kind: d.add, at: r.name_at}).then(ok => ok && pick({kind: 'box', id: now.data.boxes.at(-1).id})) }
  if (d.act) act(d.act, ['line_up', 'fit_walls'].includes(d.act) ? {} : {name: picked.id})
  if (b.id === 'roof') act('roof', {style: $('#style').value, pitch: +$('#pitch').value, eaves: +$('#eaves').value})
  if (b.id === 'undo') back(past, ahead)
  if (b.id === 'redo') back(ahead, past)
  if (b.id === 'save') save()
  if (b.id === 'year') year()
  if (b.id === 'report') window.open('/report/index.html', '_blank')
  if (b.id === 'book') book(b)
  if (b.id === 'photo' && view) { const a = document.createElement('a'); a.href = view.still(null, 2400, 1500); a.download = now.model.name.replace(/[^\w -]/g, '') + '.jpg'; a.click() }
})
document.addEventListener('change', e => {
  const t = e.target, key = t.dataset && t.dataset.key
  if (t.id === 'ways') return render()
  if (t.id === 'rules' || t.id === 'units') return t.value && place({[t.id]: t.value})
  if (t.id === 'colours' && view) { $('#legend').textContent = {heat: 'Pale parts hold heat in. Dark parts let most out.', summer: 'The darker the floor, the more hours above 26°C.'}[t.value] || ''; return view.colours(t.value) }
  if (!key) return
  const value = t.type === 'checkbox' ? t.checked : t.value
  if (picked) act('change', {kind: picked.kind, name: picked.id, key, value})
  else act('change_house', {key, value})
})
document.addEventListener('input', e => { if (e.target.closest('#sun') && e.target.type === 'range') { if (e.target.id !== 'cut') kept = null; sunlight() } })
async function save() { try { await ask('/save', {data: now.data}); saved = JSON.stringify(now.data); say('Saved') } catch (e) { say(e.message, true) } render() }
async function place(change) { try { await ask('/place', change); take(await ask('/do', {data: now.data})) } catch (e) { say(e.message, true) } render() }
async function year() {
  const b = $('#year')
  try {
    if (JSON.stringify(now.data) !== saved) await save()
    await ask('/run', {}); b.disabled = true
    for (;;) {
      await new Promise(r => setTimeout(r, 1200))
      const s = await ask('/progress', {})
      b.textContent = s.running ? s.step || 'Running…' : 'Run a year'
      if (!s.running) { if (s.error) throw new Error(s.error); take(await ask('/do', {data: now.data})); say('The year is done. The results are in the panel'); pick(null); break }
    }
  } catch (e) { say(e.message, true) }
  b.disabled = false; b.textContent = 'Run a year'; render()
}
async function book(b) {
  b.disabled = true; b.textContent = 'Making the PDF…'
  try { if (JSON.stringify(now.data) !== saved) await save(); const r = await ask('/book', {}); say(r.message); window.open(r.url, '_blank') } catch (e) { say(e.message, true) }
  b.disabled = false; b.textContent = 'Make the PDF'
}

/* Picking and dragging on the plan */
let drag = null
const spot = e => { const s = $('#sheet svg'), p = new DOMPoint(e.clientX, e.clientY).matrixTransform(s.getScreenCTM().inverse()); return [p.x / s.dataset.k + +s.dataset.x, +s.dataset.y - p.y / s.dataset.k] }
const kindOf = d => ['opening', 'wall', 'box', 'room'].find(k => k in d)
$('#sheet').addEventListener('pointerdown', e => {
  const hit = e.target.closest('.hit')
  if (!hit) return pick(null)
  const kind = kindOf(hit.dataset), id = hit.dataset[kind]
  const p = {kind, id}
  if (!picked || picked.id !== id || picked.kind !== kind) pick(p)
  if (LIVE && kind !== 'room') { drag = {p, from: spot(e), base: now.data, item: find(p), last: 0, moved: false}; $('#sheet').setPointerCapture(e.pointerId) }
})
$('#sheet').addEventListener('pointermove', e => {
  if (!drag) return
  const q = spot(e), dx = q[0] - drag.from[0], dy = q[1] - drag.from[1], fine = e.altKey ? .01 : .05, snap = v => Math.round(v / fine) * fine
  if (!drag.moved && Math.hypot(dx, dy) < .06) return
  drag.moved = true
  let call
  if (drag.p.kind === 'box') call = ['move_box', {name: drag.p.id, dx: snap(dx), dy: snap(dy)}]
  else {
    const w = drag.p.kind === 'wall' ? drag.item : now.model.walls.find(w => w.id === drag.item.wall), l = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]), a = [(w.b[0] - w.a[0]) / l, (w.b[1] - w.a[1]) / l]
    call = drag.p.kind === 'wall' ? ['move_wall', {name: drag.p.id, distance: snap(dx * -a[1] + dy * a[0])}] : ['move_opening', {name: drag.p.id, distance: snap(dx * a[0] + dy * a[1]), snap: !e.altKey}]
  }
  const key = JSON.stringify(call)
  if (key === drag.last) return
  drag.last = key; drag.call = call
  act(...call, {base: drag.base, keep: false, quiet: true})
})
async function drop() {
  if (!drag) return
  const d = drag
  drag = null
  if (!d.moved || !d.call) return
  waiting = null
  // The last step again, now kept for undo and with any objection said aloud.
  if (!await act(...d.call, {base: d.base})) render()
  else if (JSON.stringify(now.data) === JSON.stringify(d.base)) past.pop()
}
$('#sheet').addEventListener('pointerup', drop)
$('#sheet').addEventListener('pointercancel', drop)
document.addEventListener('keydown', e => {
  if (e.target.closest('input,select,textarea')) return
  if ((e.metaKey || e.ctrlKey) && e.key === 'z') { e.preventDefault(); e.shiftKey ? back(ahead, past) : back(past, ahead) }
  if ((e.metaKey || e.ctrlKey) && e.key === 's' && LIVE) { e.preventDefault(); save() }
  if (e.key === 'Escape') pick(null)
  const way = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1]}[e.key], p = find(picked)
  if (!way || !p || !LIVE || picked.kind === 'room') return
  e.preventDefault()
  const s = e.altKey ? .01 : .05
  if (picked.kind === 'box') return act('move_box', {name: p.id, dx: way[0] * s, dy: way[1] * s})
  const w = picked.kind === 'wall' ? p : now.model.walls.find(w => w.id === p.wall), l = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]), a = [(w.b[0] - w.a[0]) / l, (w.b[1] - w.a[1]) / l]
  const along = way[0] * a[0] + way[1] * a[1], out = way[0] * -a[1] + way[1] * a[0]
  if (picked.kind === 'wall' && Math.abs(out) > .5) act('move_wall', {name: p.id, distance: Math.sign(out) * s})
  if (picked.kind === 'opening' && Math.abs(along) > .5) act('move_opening', {name: p.id, distance: Math.sign(along) * s})
})
addEventListener('beforeunload', e => { if (LIVE && JSON.stringify(now.data) !== saved) e.preventDefault() })

document.body.classList.toggle('edit', LIVE)
document.querySelectorAll('.live').forEach(e => { e.hidden = !LIVE })
$('#cut').max = Math.ceil(START.model.top * 10) / 10 + .1; $('#cut').value = $('#cut').max
try { view = createView($('#view'), g => pick(!g ? null : g.kind === 'wall' ? {kind: 'wall', id: g.id} : ['glass', 'frame', 'door'].includes(g.kind) ? {kind: 'opening', id: g.id} : g.kind === 'floor' ? {kind: 'room', id: g.id} : ['box', 'glow'].includes(g.kind) ? {kind: 'box', id: g.id} : null)) }
catch { $('#view').innerHTML = '<p style="padding:70px 20px">This browser cannot show the 3D view. The plan still works.</p>' }
if (!START.model.results) $('#colours').querySelector('[value=summer]').remove()
if (innerWidth < 720) { $('#stage').dataset.show = LIVE ? 'plan' : 'three'; document.querySelectorAll('header [data-show]').forEach(b => b.setAttribute('aria-pressed', b.dataset.show === $('#stage').dataset.show)) }
render()
light()
// A sketch adds its own cameras while the view is built, so the buttons are made once more.
if (view) { view.set(now.model); places(); const p = $('#view').dataset.problem; if (p) say(p, true) }

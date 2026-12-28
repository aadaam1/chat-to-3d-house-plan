/* Tools for a hand-drawn layer on top of the measured model: "<house> sketch.js" next to the house file.
   Metres, in the axes of the house file: X east, Y north, Z up. The sketch adds things. It cannot change the house or any number. */
'use strict'
function drawSketch(T, group, model, material) {
  const bins = new Map, V = (...a) => new T.Vector3(...a), UP = V(0, 0, 1)
  let layer = 'Sketch', roof = false, seed = 7
  const random = (a = 0, b = 1) => { seed = (seed * 16807) % 2147483647; return a + (b - a) * (seed - 1) / 2147483646 }
  const pick = list => Array.isArray(list) ? list[Math.floor(random() * list.length)] : list
  const fine = (p, n, what) => { if (!Array.isArray(p) || p.length < n || !p.slice(0, n).every(Number.isFinite)) throw Error(`${what}: expected ${n} numbers, got ${JSON.stringify(p)}`); return p }
  const flat = (o, what) => { if (!Array.isArray(o) || o.length < 3) throw Error(`${what}: an outline needs three points or more`); o.forEach(p => fine(p, 2, what)); let a = 0; o.forEach((p, i) => { const q = o[(i + 1) % o.length]; a += p[0] * q[1] - q[0] * p[1] }); return a < 0 ? [...o].reverse() : o }

  function bin(colour, look, opt) {
    const key = [layer, roof, colour, look || '', opt.glass || 0, opt.round || 0, opt.glow || 0].join('|')
    if (!bins.has(key)) bins.set(key, {layer, roof, colour, look, opt, points: [], normals: []})
    return bins.get(key)
  }
  function tri(b, p, q, r, n) {
    n ||= q.clone().sub(p).cross(r.clone().sub(p)).normalize()
    const own = n.isVector3 ? [n, n, n] : n
    ;[p, q, r].forEach((v, i) => { b.points.push(v.x, v.z, -v.y); b.normals.push(own[i].x, own[i].z, -own[i].y) })
  }
  const quad = (b, p, q, r, s) => { tri(b, p, q, r); tri(b, p, r, s) }
  /* A block with its middle at c and half sizes along three square axes. */
  function brick(b, c, x, y, z) {
    const at = (i, j, k) => c.clone().addScaledVector(x, i).addScaledVector(y, j).addScaledVector(z, k)
    for (const [u, v, w] of [[1, 0, 0], [0, 1, 0], [0, 0, 1]]) for (const s of [-1, 1]) {
      const f = (a, d) => u ? at(s, a, d) : v ? at(d, s, a) : at(a, d, s)
      s > 0 ? quad(b, f(-1, -1), f(1, -1), f(1, 1), f(-1, 1)) : quad(b, f(-1, -1), f(-1, 1), f(1, 1), f(1, -1))
    }
  }
  /* Two square directions across a line from p to q. */
  function across(p, q) {
    const w = q.clone().sub(p), long = w.length()
    if (long < 1e-6) throw Error('beam or pipe: both ends are in the same place')
    w.divideScalar(long)
    const u = (Math.abs(w.z) > .99 ? V(1, 0, 0) : UP.clone()).cross(w).normalize()
    return {w, u, v: w.clone().cross(u), long, middle: p.clone().add(q).multiplyScalar(.5)}
  }
  function inside(o, x, y) { let hit = false; o.forEach((p, i) => { const q = o[(i + 1) % o.length]; if ((p[1] > y) !== (q[1] > y) && x < (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1]) + p[0]) hit = !hit }); return hit }
  function scatter(o, count, near = .15) {
    const xs = o.map(p => p[0]), ys = o.map(p => p[1]), out = []
    for (let i = 0; i < count * 20 && out.length < count; i++) {
      const x = random(Math.min(...xs), Math.max(...xs)), y = random(Math.min(...ys), Math.max(...ys))
      if (inside(o, x, y) && !model.rooms.some(r => inside(r.outline, x, y))) out.push([x, y])
    }
    return out
  }
  function blob(b, x, y, z, rx, ry, rz, rough = .16, detail = 2) {
    const g = new T.IcosahedronGeometry(1, detail).attributes.position, bend = {}
    const at = i => {
      const v = V(g.getX(i), g.getY(i), g.getZ(i)), key = [v.x, v.y, v.z].map(n => n.toFixed(3)).join()
      const k = bend[key] ??= 1 + random(-rough, rough)
      return [V(x + v.x * rx * k, y + v.y * ry * k, z + v.z * rz * k), V(v.x / rx, v.y / ry, v.z / rz).normalize()]
    }
    for (let i = 0; i < g.count; i += 3) { const t = [at(i), at(i + 1), at(i + 2)]; tri(b, t[0][0], t[1][0], t[2][0], [t[0][1], t[1][1], t[2][1]]) }
  }
  /* A clump of leaves: a soft core with many small leaves standing off it, lit as one round thing. */
  const tint = (c, by) => { const v = new T.Color(c); return '#' + v.offsetHSL(random(-.012, .012), 0, by).getHexString() }
  function leaves(tones, x, y, z, rx, ry, rz, count, size) {
    blob(bin(tones[0], '', {round: 1}), x, y, z, rx * .8, ry * .8, rz * .8, .18)
    for (let i = 0; i < count; i++) {
      const u = random(-1, 1), a = random(0, 6.2832), s = Math.sqrt(1 - u * u), n = V(s * Math.cos(a), s * Math.sin(a), u), r = random(.74, 1.1)
      const c = V(x + n.x * rx * r, y + n.y * ry * r, z + n.z * rz * r), p = V(random(-1, 1), random(-1, 1), random(-1, 1)).normalize(), q = p.clone().cross(n).normalize(), h = size * random(.6, 1.2)
      if (!Number.isFinite(q.x) || q.lengthSq() < .1) continue
      const out = n.clone().addScaledVector(p, .25).normalize(), b = bin(tones[1 + Math.floor(random() * (tones.length - 1))], '', {round: 1})
      const A = c.clone().addScaledVector(p, -h), B = c.clone().addScaledVector(q, h * .5), C = c.clone().addScaledVector(p, h), D = c.clone().addScaledVector(q, -h * .5)
      for (const w of [[A, B, C], [A, C, D], [C, B, A], [D, C, A]]) tri(b, ...w, out)
    }
  }
  function blade(b, x, y, z, h, w, lean) {
    const a = random(0, 6.28), c = Math.cos(a) * w, s = Math.sin(a) * w, dx = random(-lean, lean), dy = random(-lean, lean)
    const p = V(x - c, y - s, z), q = V(x + c, y + s, z), r = V(x + dx, y + dy, z + h)
    tri(b, p, q, r, UP); tri(b, q, p, r, UP)
  }

  const k = {
    /* What the measured model holds, to place things by. Read only. */
    house: {rooms: model.rooms.map(r => ({id: r.id, outline: r.outline.map(p => [...p]), floor: r.floor})), bounds: model.bounds.map(p => [...p]), ground: model.ground, top: model.top},
    random, pick, scatter,
    layer(name, opt = {}) { layer = String(name); roof = !!opt.roof },
    /* Leave out a piece of furniture, a roof or a window frame of the plain model by its id, or all 'trees', to draw a better one in the same place. */
    hide(id) { group.userData.hidden.add(id) },
    view(name, eye, target, angle = 40, opt = {}) { fine(eye, 3, 'view eye'); fine(target, 3, 'view target'); if (!model.views.some(v => v.name === name)) model.views.push({name, eye, target, angle, roof: opt.roof !== false, month: opt.month, hour: opt.hour}) },
    box(low, high, colour = '#cfae84', opt = {}) {
      fine(low, 3, 'box'); fine(high, 3, 'box')
      const c = low.map((v, i) => (v + high[i]) / 2), h = low.map((v, i) => Math.abs(high[i] - v) / 2), a = (opt.turn || 0) * Math.PI / 180
      brick(bin(colour, opt.look, opt), V(...c), V(Math.cos(a), Math.sin(a), 0).multiplyScalar(h[0]), V(-Math.sin(a), Math.cos(a), 0).multiplyScalar(h[1]), V(0, 0, h[2]))
    },
    beam(from, to, wide = .12, high = .12, colour = '#b28e68', opt = {}) {
      const {w, u, v, long, middle} = across(V(...fine(from, 3, 'beam')), V(...fine(to, 3, 'beam')))
      brick(bin(colour, opt.look, opt), middle, u.multiplyScalar(wide / 2), v.multiplyScalar(high / 2), w.multiplyScalar(long / 2))
    },
    pipe(from, to, radius = .03, colour = '#5d6a68', opt = {}) {
      const p = V(...fine(from, 3, 'pipe')), q = V(...fine(to, 3, 'pipe')), {u, v, w} = across(p, q), b = bin(colour, opt.look, {...opt, round: 1}), n = opt.sides || 14, end = opt.end ?? radius
      const way = i => u.clone().multiplyScalar(Math.cos(i / n * 6.28318)).addScaledVector(v, Math.sin(i / n * 6.28318))
      for (let i = 0; i < n; i++) {
        const a = way(i), c = way(i + 1), p1 = p.clone().addScaledVector(a, radius), p2 = p.clone().addScaledVector(c, radius), q1 = q.clone().addScaledVector(a, end), q2 = q.clone().addScaledVector(c, end)
        tri(b, p1, p2, q2, [a, c, c]); tri(b, p1, q2, q1, [a, c, a]); tri(b, q, q1, q2, w); tri(b, p, p2, p1, w.clone().negate())
      }
    },
    /* A flat piece of any outline: paving, a deck, a bed. Its top is at z. */
    slab(outline, z = 0, thick = .06, colour = '#d6cfbf', opt = {}) {
      const o = flat(outline, 'slab'), b = bin(colour, opt.look, opt), at = (p, h) => V(p[0], p[1], h)
      for (const [i, j, l] of T.ShapeUtils.triangulateShape(o.map(p => new T.Vector2(p[0], p[1])), [])) { tri(b, at(o[i], z), at(o[j], z), at(o[l], z), UP); tri(b, at(o[i], z - thick), at(o[l], z - thick), at(o[j], z - thick)) }
      o.forEach((p, i) => { const q = o[(i + 1) % o.length]; quad(b, at(p, z - thick), at(q, z - thick), at(q, z), at(p, z)) })
    },
    /* A flat sheet in space, such as a canopy or a sail. Points go around its edge. */
    sheet(points, thick = .05, colour = '#5b6764', opt = {}) {
      const p = points.map(a => V(...fine(a, 3, 'sheet'))), n = V(0, 0, 0)
      p.forEach((a, i) => n.add(a.clone().cross(p[(i + 1) % p.length])))
      n.normalize(); if (n.z < 0) { p.reverse(); n.negate() }
      const b = bin(colour, opt.look, opt), low = p.map(a => a.clone().addScaledVector(n, -thick))
      for (let i = 1; i < p.length - 1; i++) { tri(b, p[0], p[i], p[i + 1], n); tri(b, low[0], low[i + 1], low[i]) }
      p.forEach((a, i) => { const j = (i + 1) % p.length; quad(b, low[i], low[j], p[j], a) })
    },
    /* Boards side by side over a rectangle, with gaps. */
    planks(low, high, z = .1, colour = ['#d3b48d', '#cba980', '#dabd98'], opt = {}) {
      fine(low, 2, 'planks'); fine(high, 2, 'planks')
      const wide = opt.wide || .14, d = opt.across ? 1 : 0, n = Math.max(1, Math.round((high[1 - d] - low[1 - d]) / wide)), step = (high[1 - d] - low[1 - d]) / n
      for (let i = 0; i < n; i++) { const a = [...low, z - .03], c = [...high, z]; a[1 - d] = low[1 - d] + i * step + .004; c[1 - d] = low[1 - d] + (i + 1) * step - .004; k.box(a, c, pick(colour)) }
      k.box([low[0], low[1], z - .16], [high[0], high[1], z - .05], opt.under || '#8d755c')
    },
    /* A dry stone wall along a line. */
    stones(from, to, high = .6, thick = .4, colours = ['#c9bfae', '#bbb1a1', '#ada497', '#d4cbba', '#c2b7a5'], opt = {}) {
      fine(from, 2, 'stones'); fine(to, 2, 'stones')
      const z = opt.z || 0, long = Math.hypot(to[0] - from[0], to[1] - from[1]), dir = V((to[0] - from[0]) / long, (to[1] - from[1]) / long, 0), out = V(-dir.y, dir.x, 0), rows = Math.max(1, Math.round(high / .17)), h = high / rows
      brick(bin('#938b7f', '', {}), V((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, z + high / 2 - .01), dir.clone().multiplyScalar(long / 2 - .01), out.clone().multiplyScalar(thick / 2 - .04), V(0, 0, high / 2 - .01))
      for (let r = 0; r < rows; r++) for (const s of [-1, 1]) for (let at = 0; at < long - .02;) {
        const d = Math.min(long - at, random(.22, .62)), deep = random(.05, .09), c = V(from[0], from[1], z + (r + .5) * h).addScaledVector(dir, at + d / 2).addScaledVector(out, s * (thick / 2 - .03))
        brick(bin(pick(colours), '', {}), c, dir.clone().multiplyScalar(d / 2 - .007), out.clone().multiplyScalar(deep / 2 + .02), V(0, 0, h / 2 - .006)); at += d
      }
      if (opt.cap !== false) brick(bin(opt.cap || '#cbc1af', '', {}), V((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, z + high + .03), dir.multiplyScalar(long / 2 + .03), out.multiplyScalar(thick / 2 + .04), V(0, 0, .035))
    },
    fence(points, high = 1.1, colour = '#bfa98c', opt = {}) {
      const z = opt.z || 0
      points.forEach((p, i) => { fine(p, 2, 'fence'); if (!i) return; const q = points[i - 1], long = Math.hypot(p[0] - q[0], p[1] - q[1]), n = Math.max(1, Math.round(long / 2)), m = Math.round(long / (opt.gap || .12)), at = (t, h) => [q[0] + (p[0] - q[0]) * t, q[1] + (p[1] - q[1]) * t, z + h]
        for (let j = 0; j <= n; j++) k.beam(at(j / n, 0), at(j / n, high), .08, .08, colour)
        for (const h of [.25, high - .15]) k.beam(at(0, h), at(1, h), .035, .07, colour)
        if (opt.gap !== 0) for (let j = 0; j <= m; j++) k.beam(at(j / m, .06), at(j / m, high + .04), .02, .06, colour) })
    },
    water(outline, z = model.ground + .02, colour = '#a9c4c4') { k.slab(outline, z, .02, colour, {glass: .82}) },
    glass(points, colour = '#c9dcdc') { k.sheet(points, .015, colour, {glass: .3}) },
    /* Meadow or bed: tufts of grass, with flowers when colours are given. */
    grass(outline, count = 400, high = .4, colour = ['#b9c184', '#cccd93', '#a9b578'], opt = {}) {
      for (const [x, y] of scatter(flat(outline, 'grass'), Math.min(count, 4000))) {
        const h = high * random(.6, 1.2), b = bin(pick(colour), '', {}), z = opt.z ?? model.ground
        for (let i = 0; i < 7; i++) blade(b, x + random(-.08, .08), y + random(-.08, .08), z, h * random(.6, 1), .012, h * .45)
        if (opt.flowers && random() < (opt.share ?? .3)) blob(bin(pick(opt.flowers), '', {round: 1}), x, y, z + h, .035, .035, .03, .1, 0)
      }
    },
    shrub(x, y, radius = .5, colour = '#a9b78a', opt = {}) {
      const z = opt.z ?? model.ground, h = opt.high || radius * 1.5, tones = [tint(colour, -.07), colour, tint(colour, .05), tint(colour, -.03)], n = Math.min(170, 40 + 220 * radius)
      for (let i = 0; i < 5; i++) { const a = i * 2.4 + random(0, 1), d = i ? radius * .42 : 0, s = radius * random(.5, .68); leaves(tones, x + Math.cos(a) * d, y + Math.sin(a) * d, z + h * random(.42, .56), s, s, h * .46, n, Math.min(.075, radius * .22)) }
    },
    tree(x, y, high = 6, radius = 2, colour = '#b1bf95', opt = {}) {
      const z = opt.z ?? model.ground, stem = high * (opt.stem ?? .35), bark = opt.bark || '#a69680'
      k.pipe([x, y, z], [x + random(-.1, .1), y + random(-.1, .1), z + high * .7], high * .022, bark, {end: high * .01})
      for (let i = 0; i < 5; i++) { const a = i * 1.26 + random(0, .6); k.pipe([x, y, z + stem * random(.9, 1.4)], [x + Math.cos(a) * radius * .6, y + Math.sin(a) * radius * .6, z + stem + (high - stem) * random(.35, .6)], high * .009, bark, {end: .015, sides: 7}) }
      const tones = [tint(colour, -.08), colour, tint(colour, .05), tint(colour, -.035)]
      const n = Math.min(44, Math.round(12 + 5 * radius)), leaf = Math.max(.1, radius * .045)
      for (let i = 0; i < n; i++) { const a = i * 2.4 + random(0, .5), t = (i + random()) / n, d = radius * .72 * Math.sqrt(random()) * (1 - .45 * Math.abs(t - .4)), s = radius * random(.26, .4); leaves(tones, x + Math.cos(a) * d, y + Math.sin(a) * d, z + stem + (high - stem) * (.2 + .68 * t), s, s, s * .75, opt.leaves ?? 230, leaf) }
    }
  }
  group.userData.hidden = new Set
  sketch(k)
  for (const b of bins.values()) {
    if (!b.points.length) continue
    const g = new T.BufferGeometry()
    g.setAttribute('position', new T.Float32BufferAttribute(b.points, 3))
    g.setAttribute('normal', new T.Float32BufferAttribute(b.normals, 3))
    const m = material(b.colour, 'sketch', b.look || '')
    if (b.opt.glass) Object.assign(m, {transparent: true, opacity: b.opt.glass, roughness: .12, depthWrite: false})
    if (b.opt.glow) { m.emissive = new T.Color(b.colour); m.emissiveIntensity = b.opt.glow }
    const o = new T.Mesh(g, m)
    o.castShadow = !b.opt.glass && !b.opt.glow
    o.receiveShadow = true
    o.userData = {kind: 'sketch', id: b.layer, roof: b.roof}
    group.add(o)
  }
}

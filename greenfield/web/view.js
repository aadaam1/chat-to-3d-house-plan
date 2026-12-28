/* The 3D view. It takes the model made by model.py and draws it. No geometry is worked out here. */
'use strict'
function createView(box, onPick) {
  const T = THREE
  const renderer = new T.WebGLRenderer({antialias: true, preserveDrawingBuffer: true})
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = T.PCFSoftShadowMap
  renderer.toneMapping = T.NeutralToneMapping
  renderer.toneMappingExposure = .92
  renderer.localClippingEnabled = true
  box.append(renderer.domElement)
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(34, 1, .05, 900)
  const controls = new T.OrbitControls(camera, renderer.domElement)
  controls.maxPolarAngle = Math.PI * .53
  // Keep the eye above the lawn, since there is nothing to see below it.
  const keepUp = () => { if (model && camera.position.y < model.ground + .25) { camera.position.y = model.ground + .25; camera.lookAt(controls.target) } }
  controls.zoomToCursor = true
  const sun = new T.DirectionalLight(0xfff1da, 3), sky = new T.HemisphereLight(0xf7fbff, 0xe2cfb2, 2)
  sun.castShadow = true
  sun.shadow.mapSize.set(4096, 4096)
  sun.shadow.normalBias = .03
  sun.shadow.bias = -.0002
  scene.add(sun, sun.target, sky)
  // One piece of sky at a time. Many of them, gathered over many passes, give the soft light a real sky gives.
  const dome = new T.DirectionalLight(0xeaf3ff, 0)
  dome.castShadow = true
  dome.shadow.mapSize.set(2048, 2048)
  dome.shadow.normalBias = .04
  dome.shadow.bias = -.0003
  dome.visible = false
  scene.add(dome, dome.target)
  // Indoors one dot of a window at a time gives light too. Summed up, every pane becomes a broad soft light, and the room falls darker away from it.
  const pane = new T.PointLight(0xf6fbff, 0, 0, 1.35)
  pane.castShadow = true
  pane.shadow.mapSize.set(512, 512)
  pane.shadow.camera.near = .04
  pane.shadow.camera.far = 30
  pane.shadow.normalBias = .03
  pane.shadow.bias = -.002
  pane.visible = false
  scene.add(pane)
  let glazing = []
  const cut = new T.Plane(new T.Vector3(0, -1, 0), 1000)
  let composer = null, ao = null, out = null, sum = null
  let model = null, house = new T.Group(), surroundings = new T.Group(), drawn = new T.Group(), parts = [], size = 20, queued = false
  const state = {roof: true, cut: null, month: 5, half: 30, colours: 'materials', picked: null}
  scene.add(house, surroundings, drawn)
  // House axes are X east, Y north, Z up. The screen's are X right, Y up, Z towards the viewer.
  const at = p => new T.Vector3(p[0], p[2], -p[1])

  function mesh(polygons) {
    const points = []
    for (const face of polygons) {
      const p = face.map(at), n = new T.Vector3()
      p.forEach((a, i) => { const b = p[(i + 1) % p.length]; n.x += (a.y - b.y) * (a.z + b.z); n.y += (a.z - b.z) * (a.x + b.x); n.z += (a.x - b.x) * (a.y + b.y) })
      n.normalize()
      const u = (Math.abs(n.y) > .9 ? new T.Vector3(1, 0, 0) : new T.Vector3(0, 1, 0)).cross(n).normalize(), v = n.clone().cross(u)
      const flat = p.map(q => new T.Vector2(q.dot(u), q.dot(v)))
      for (const t of T.ShapeUtils.triangulateShape(flat, [])) for (const i of t) points.push(p[i].x, p[i].y, p[i].z)
    }
    const g = new T.BufferGeometry()
    g.setAttribute('position', new T.Float32BufferAttribute(points, 3))
    g.computeVertexNormals()
    return g
  }

  /* Shades furniture smoothly over its cut edges, with large faces counting most, so that cushions look round and boards stay flat. */
  function smooth(g) {
    const p = g.attributes.position, n = g.attributes.normal, near = new Map(), a = new T.Vector3(), b = new T.Vector3(), c = new T.Vector3(), out = new Float32Array(p.count * 3)
    for (let i = 0; i < p.count; i += 3) {
      a.fromBufferAttribute(p, i); b.fromBufferAttribute(p, i + 1).sub(a); c.fromBufferAttribute(p, i + 2).sub(a)
      const size = b.cross(c).length()
      for (let j = i; j < i + 3; j++) {
        const key = [p.getX(j), p.getY(j), p.getZ(j)].map(v => Math.round(v * 1000)).join()
        if (!near.has(key)) near.set(key, [])
        near.get(key).push([n.getX(i), n.getY(i), n.getZ(i), size, j])
      }
    }
    for (const all of near.values()) for (const [x, y, z, , j] of all) {
      c.set(0, 0, 0)
      for (const [u, v, w, size] of all) if (x * u + y * v + z * w > .69) c.addScaledVector(b.set(u, v, w), size)
      c.normalize().toArray(out, j * 3)
    }
    g.setAttribute('normal', new T.Float32BufferAttribute(out, 3))
    return g
  }
  /* The sky as a colour for each direction: paler towards the horizon, a glow around the sun, thin high cloud.
     The background and the reflections in the glass share it. */
  const air = {uSun: {value: new T.Vector3(0, 1, 0)}, uHigh: {value: new T.Color()}, uLow: {value: new T.Color()}, uGlow: {value: new T.Color()}, uLand: {value: new T.Color()}, uIn: {value: 0}}
  const SKY = `uniform vec3 uSun,uHigh,uLow,uGlow,uLand;uniform float uIn;
float gfHash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float gfNoise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(gfHash(i),gfHash(i+vec2(1,0)),f.x),mix(gfHash(i+vec2(0,1)),gfHash(i+vec2(1,1)),f.x),f.y);}
vec3 gfSky(vec3 d){float h=max(d.y,0.);vec3 c=mix(uLow,uHigh,1.-exp(-3.4*h));
vec2 q=d.xz/(h+.22)*1.3;float n=0.,a=.5;for(int i=0;i<5;i++){n+=a*gfNoise(q);q=mat2(1.6,1.2,-1.2,1.6)*q+7.3;a*=.5;}
c=mix(c,mix(uLow,vec3(1.),.55),.55*smoothstep(.48,.86,n)*smoothstep(.02,.22,h));
float s=max(dot(d,uSun),0.);c+=uGlow*(.22*pow(s,6.)+.5*pow(s,90.));return c;}
vec3 gfAround(vec3 d){float edge=.05+.05*gfNoise(vec2(atan(d.z,d.x)*9.,1.));vec3 land=mix(uLand*.55,uLand,smoothstep(0.,-.35,d.y));return mix(land,gfSky(d),smoothstep(edge-.03,edge+.03,d.y));}`
  const ball = new T.MeshBasicMaterial({side: T.BackSide, depthWrite: false, fog: false})
  ball.onBeforeCompile = s => {
    Object.assign(s.uniforms, air)
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vDir;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvDir=position;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>\nvarying vec3 vDir;\n${SKY}`).replace('#include <opaque_fragment>', 'outgoingLight=gfSky(normalize(vDir));\n#include <opaque_fragment>')
  }
  const heaven = new T.Mesh(new T.SphereGeometry(1, 48, 24), ball)
  heaven.renderOrder = -10
  heaven.frustumCulled = false
  scene.add(heaven)
  /* Glass gives back the sky, more so at a slant, and lets the room show through otherwise. */
  function glazed(m) {
    m.onBeforeCompile = s => {
      Object.assign(s.uniforms, air)
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>\n${SKY}`).replace('#include <opaque_fragment>', `
vec3 gfV=normalize(vViewPosition),gfN=normalize(normal);if(dot(gfN,gfV)<0.)gfN=-gfN;
float gfF=(.13+.87*pow(1.-clamp(dot(gfN,gfV),0.,1.),5.))*mix(1.,.12,uIn);
vec3 gfR=inverseTransformDirection(reflect(-gfV,gfN),viewMatrix);
float gfA=mix(mix(opacity*.62,.05,uIn),1.,gfF);
outgoingLight=(gfAround(gfR)*gfF+(diffuseColor.rgb*.10+totalEmissiveRadiance*(1.-uIn))*(1.-gfF)*opacity)/max(gfA,.001);
diffuseColor.a=gfA;
#include <opaque_fragment>`)
    }
    m.customProgramCacheKey = () => 'glass'
    return m
  }
  // Lamps light the rooms after dark. The number stays fixed, since a change makes every surface compile again.
  const lamps = Array.from({length: 6}, () => new T.PointLight(0xffc98a, 0, 6, 1.6))
  scene.add(...lamps)

  // Quiet grain for boards, planks and paving, laid on by position so that it runs true across every face.
  const grain = {
    wood: 'float w=(abs(n.x)>.5?p.z:p.x)/.14; float b=abs(fract(w)-.5); k+=.07*(fract(sin(floor(w)*91.7)*437.5)-.5)*step(abs(n.y),.5); k-=.10*smoothstep(.46,.5,b)*step(abs(n.y),.5);',
    floor: 'float r=floor(p.z/.17); float b=abs(fract(p.z/.17)-.5), e=abs(fract((p.x+r*.77)/2.1)-.5); k+=.035*(fract(sin(r*12.9+floor((p.x+r*.77)/2.1)*78.2)*437.5)-.5)*2.; k-=.10*max(smoothstep(.47,.5,b),smoothstep(.497,.5,e));',
    tiles: 'float b=max(abs(fract(p.x/.3)-.5),abs(fract(p.z/.3)-.5)); k+=.03*(fract(sin(floor(p.x/.3)*12.9+floor(p.z/.3)*78.2)*437.5)-.5); k-=.12*smoothstep(.485,.497,b);',
    paving: 'float b=abs(fract(p.z/.6)-.5), e=abs(fract((p.x+floor(p.z/.6)*.3)/.9)-.5); k-=.09*max(smoothstep(.485,.5,b),smoothstep(.49,.5,e));',
    roof: 'float b=abs(fract((abs(n.x)>.25?p.z:p.x)/.5)-.5); k+=.16*smoothstep(.47,.5,b)*step(.2,n.y);',
    ground: 'vec2 q=vec2(p.x,p.y); float g=0.,a=.5; for(int i=0;i<4;i++){vec2 c=floor(q),f=fract(q);f=f*f*(3.-2.*f);\n#define H(v) fract(sin(dot(v,vec2(127.1,311.7)))*43758.5)\ng+=a*mix(mix(H(c),H(c+vec2(1,0)),f.x),mix(H(c+vec2(0,1)),H(c+vec2(1,1)),f.x),f.y);q=q*2.7+3.1;a*=.55;} k+=.30*(g-.5);'
  }
  function material(colour, kind, look) {
    const m = new T.MeshStandardMaterial({color: colour, roughness: kind === 'roof' ? .62 : .9, metalness: 0, side: ['floor', 'ceiling', 'glass', 'tube'].includes(kind) ? T.DoubleSide : T.FrontSide})
    m.clippingPlanes = [cut]
    m.shadowSide = T.DoubleSide
    const body = grain[look]
    if (body) {
      m.onBeforeCompile = s => {
        s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vP;varying vec3 vN;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvP=position;vN=normal;')
        s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vP;varying vec3 vN;')
          .replace('#include <color_fragment>', `#include <color_fragment>\n{vec3 p=vP;vec3 n=normalize(vN);float k=1.;${body}diffuseColor.rgb*=k;}`)
      }
      m.customProgramCacheKey = () => look
    }
    return m
  }
  const inkFace = new T.MeshBasicMaterial({color: 0x203c37, side: T.BackSide, clippingPlanes: [cut], toneMapped: false})

  function look(g) {
    if (g.kind === 'floor') return {tiles: 'tiles', stone: 'paving'}[(model.rooms.find(r => r.id === g.id) || {}).finish] || 'floor'
    if (g.kind === 'surface') return 'paving'
    if (g.kind === 'roof') return 'roof'
    if (g.kind === 'wall' && g.colour === model.wood) return 'wood'
    return ''
  }
  const step = (list, share) => list[Math.max(0, Math.min(list.length - 1, Math.floor(share * list.length)))]
  const HEAT = ['#f3e3cf', '#edc9a4', '#e4a878', '#d58352', '#bd5f35', '#93401f']
  function colourOf(g) {
    if (state.colours === 'heat') {
      const u = g.kind === 'wall' ? model.walls.find(w => w.id === g.id)?.U : g.kind === 'glass' || g.kind === 'frame' ? model.glassU : g.kind === 'roof' ? model.roofU : g.kind === 'door' ? model.doorU : null
      if (u == null || g.kind === 'wall' && !model.walls.find(w => w.id === g.id)?.outside) return '#f1efe8'
      return step(HEAT, Math.log(u / .08) / Math.log(1.6 / .08))
    }
    if (state.colours === 'summer' && model.results) {
      if (g.kind !== 'floor') return ['wall', 'box', 'frame', 'door'].includes(g.kind) ? '#f1efe8' : g.colour
      return step(HEAT, Math.sqrt((model.results.hours[g.id] || 0) / 500))
    }
    return g.colour
  }

  function build() {
    for (const c of [...house.children]) { house.remove(c); c.geometry.dispose() }
    parts = []
    const blocks = {}
    // A hand-drawn layer from the file next to the house, when there is one.
    for (const c of [...drawn.children]) { drawn.remove(c); c.geometry.dispose() }
    drawn.userData.hidden = new Set
    if (typeof sketch === 'function' && typeof drawSketch === 'function') {
      try { drawSketch(T, drawn, model, material); delete box.dataset.problem } catch (err) { box.dataset.problem = 'The sketch stopped: ' + err.message; drawn.clear() }
    }
    for (const g of model.groups) {
      const own = ['box', 'glow'].includes(g.kind), geometry = own ? smooth(mesh(g.faces)) : mesh(g.faces), m = material(colourOf(g), g.kind, state.colours === 'materials' ? look(g) : '')
      if (g.kind === 'glass') glazed(Object.assign(m, {transparent: true, opacity: .3, roughness: .08, depthWrite: false}))
      if (g.kind === 'tube') { m.emissive = new T.Color(g.colour); m.emissiveIntensity = .9 }
      if (g.kind === 'glow') { m.emissive = new T.Color('#ffd08a'); m.emissiveIntensity = .25 }
      const o = new T.Mesh(geometry, m)
      o.castShadow = !['glow', 'glass', 'floor', 'ceiling', 'tube', 'base'].includes(g.kind)
      o.receiveShadow = g.kind !== 'glass'
      o.userData = g
      house.add(o)
      parts.push(o)
      if (g.kind === 'trim') o.castShadow = false
      if (g.kind === 'neighbour') {
        // A building right beside the camera would fill the picture, so it is left out there. Its shadow stays.
        const whole = blocks[g.id] = (blocks[g.id] || new T.Box3()).expandByObject(o)
        o.onBeforeRender = (_, __, cam) => { m.colorWrite = m.depthWrite = whole.distanceToPoint(cam.position) > .4 * cam.position.distanceTo(sun.target.position) }
      }
      if (['wall', 'roof', 'box'].includes(g.kind)) {
        // Seen through a cut, the far sides of a solid stand in for its cut face.
        const cap = new T.Mesh(geometry, inkFace)
        cap.userData = {kind: 'cap', of: g.kind, id: g.id}
        house.add(cap)
      }
    }
    for (const o of house.children) if (['box', 'roof', 'frame'].some(v => v === o.userData.kind || v === o.userData.of)) if (drawn.userData.hidden.has(o.userData.id)) o.userData.gone = true
    glazing = []
    for (const g of model.groups.filter(g => g.kind === 'glass')) for (const f of g.faces) for (let i = 1; i + 1 < f.length; i++) {
      const [a, b, c] = [f[0], f[i], f[i + 1]].map(at), area = b.clone().sub(a).cross(c.clone().sub(a)).length() / 2
      if (area > .02) glazing.push({a, b: b.sub(a), c: c.sub(a), area, rooms: model.openings.find(o => o.id === g.id)?.rooms || []})
    }
    const lit = model.groups.filter(g => g.kind === 'glow').sort((a, b) => a.id < b.id ? -1 : 1)
    lamps.forEach((l, i) => { l.userData.on = i < lit.length; if (i < lit.length) { const all = lit[i].faces.flat(); l.position.copy(at([0, 1, 2].map(k => all.reduce((s, p) => s + p[k], 0) / all.length))); l.position.y += .15 } })
    // The roof must keep the sun out even when it is switched off for a look inside.
    for (const c of [...surroundings.children]) { surroundings.remove(c); c.geometry.dispose() }
    const [low, high] = model.bounds, cx = (low[0] + high[0]) / 2, cy = (low[1] + high[1]) / 2
    size = Math.hypot(high[0] - low[0], high[1] - low[1])
    const lawn = new T.Mesh(new T.CircleGeometry(size * 9, 72), material(model.ground_colour, 'ground', 'ground'))
    lawn.material.side = T.DoubleSide
    lawn.rotation.x = -Math.PI / 2
    lawn.position.set(cx, model.ground - .005, -cy)
    lawn.receiveShadow = true
    surroundings.add(lawn)
    for (const t of drawn.userData.hidden.has('trees') ? [] : model.trees) {
      const [x, y, z] = t.centre, bare = t.months.length && !t.months.includes(state.month + 1), r = t.radius
      const leaf = new T.MeshLambertMaterial({color: bare ? '#a99b84' : model.leaf_colour, transparent: bare, opacity: bare ? .28 : 1})
      const seed = Math.abs(Math.sin(x * 12.9 + y * 78.2)) * 100
      for (let i = 0; i < 7; i++) {
        const a = i * 2.4 + seed, d = i ? r * .48 : 0, ball = new T.Mesh(new T.IcosahedronGeometry(r * (i ? .58 : .74), 3), leaf)
        ball.position.set(x + Math.cos(a) * d, z + (i ? (i % 3 - 1) * r * .32 : 0), -y + Math.sin(a) * d)
        ball.castShadow = ball.receiveShadow = !bare
        surroundings.add(ball)
      }
      const tall = z - model.ground, trunk = new T.Mesh(new T.CylinderGeometry(r * .05, r * .08, tall, 8), new T.MeshLambertMaterial({color: '#8d7a62'}))
      trunk.position.set(x, model.ground + tall / 2, -y)
      trunk.castShadow = true
      surroundings.add(trunk)
    }
    apply()
  }

  function apply() {
    if (!model) return
    const p = model.sun[state.month][state.half], up = p[2]
    const [low, high] = model.bounds, middle = at([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, model.top / 3])
    const day = Math.max(0, Math.min(1, (up + .06) / .3))
    sun.position.copy(middle).addScaledVector(at(p), size * 3)
    sun.target.position.copy(middle)
    sun.intensity = up > 0 ? 3.1 * Math.min(1, .25 + up * 2.6) : 0
    sun.color.set(up < .3 ? '#ffd9a8' : '#fff3df').lerp(new T.Color('#fff3df'), Math.min(1, up / .5))
    const reach = size * .85 + 4, c = sun.shadow.camera
    Object.assign(c, {left: -reach, right: reach, top: reach, bottom: -reach, near: .5, far: size * 7})
    c.updateProjectionMatrix()
    base = .5 + 1.6 * day
    const tone = (night, dusk, noon) => day < .5 ? new T.Color(night).lerp(new T.Color(dusk), day * 2) : new T.Color(dusk).lerp(new T.Color(noon), day * 2 - 1)
    const low_ = tone('#3d5058', '#f3dcc0', '#e6eff2')
    air.uLow.value.copy(low_)
    air.uHigh.value.copy(tone('#22323d', '#a9bfcb', '#9fc0d6'))
    air.uGlow.value.copy(tone('#000000', '#e8a868', '#fff2d8'))
    air.uLand.value.set(model.ground_colour).multiplyScalar(.12 + .5 * day)
    air.uSun.value.copy(at(p)).normalize()
    heaven.scale.setScalar(size * 20)
    scene.background = low_
    scene.fog = new T.Fog(low_, size * 4, size * 9)
    const open = !state.roof || state.cut != null
    cut.constant = state.cut == null ? 1000 : state.cut
    for (const o of house.children) {
      const {kind, of} = o.userData
      if (kind === 'roof') { o.material.colorWrite = o.material.depthWrite = !open }
      if (kind === 'cap') o.visible = state.cut != null && of !== 'roof'
      if (kind === 'ceiling') o.visible = !open
      if (kind === 'glass') { o.material.emissive.set(day < .35 ? '#ffd68a' : '#000000'); o.material.emissiveIntensity = (.35 - day) * 2; o.material.opacity = day < .35 ? .75 : .3 }
      if (kind !== 'cap' && o.material.emissive && kind !== 'glass' && kind !== 'tube') { const on = state.picked && o.userData.id === state.picked, far = kind === 'neighbour'; o.material.emissive.set(on ? '#a04426' : far ? o.userData.colour : '#000000'); o.material.emissiveIntensity = on ? .45 : far ? .3 * day : 0 }
    }
    for (const o of house.children) if (o.userData.gone) o.visible = false
    for (const o of drawn.children) o.visible = !(o.userData.roof && open)
    const dark = Math.max(0, .5 - day) * 2
    for (const l of lamps) l.intensity = l.userData.on ? 7 * dark : 0
    for (const o of house.children) if (o.userData.kind === 'glow' && o.userData.id !== state.picked) { o.material.emissive.set('#ffcf8a'); o.material.emissiveIntensity = .22 + 1.3 * dark }
    renderer.shadowMap.needsUpdate = true
    draw()
  }

  function passes(w, h) {
    composer?.dispose(); ao?.dispose(); out?.dispose(); sum?.dispose()
    // Soft shade in corners, which a sky light alone does not give.
    composer = new T.EffectComposer(renderer, new T.WebGLRenderTarget(w, h, {type: T.HalfFloatType, samples: 4}))
    composer.renderToScreen = false
    composer.addPass(new T.RenderPass(scene, camera))
    ao = new T.GTAOPass(scene, camera, w, h)
    ao.updateGtaoMaterial({radius: .9, distanceExponent: 1.4, thickness: 1.2, scale: 1.15, samples: 16})
    // The shade must not see what has been cut away or switched off.
    if (ao.normalMaterial) ao.normalMaterial.clippingPlanes = [cut]
    const hide = ao._overrideVisibility?.bind(ao), back = ao._restoreVisibility?.bind(ao)
    if (hide && back) {
      let gone = []
      ao._overrideVisibility = () => { hide(); gone = house.children.filter(o => o.visible && (o.material.colorWrite === false || o.userData.kind === 'glass')); for (const o of gone) o.visible = false }
      ao._restoreVisibility = () => { back(); for (const o of gone) o.visible = true }
    }
    composer.addPass(ao)
    out = new T.OutputPass()
    out.renderToScreen = true
    out.setSize(w, h)
    sum = new T.WebGLRenderTarget(w, h, {type: T.HalfFloatType, depthBuffer: false})
  }
  /* Puts light on the screen, whether from one pass or the sum of many. */
  function develop(from, count = 1) {
    // Like a photographer, set the exposure for the room when standing in it.
    renderer.toneMappingExposure = (count > 1 && where().inside ? 1.12 : .92) / count
    out.render(renderer, null, from)
  }
  function where() {
    const p = camera.position, x = p.x, y = -p.z
    const within = r => { let odd = false; r.outline.forEach(([u, v], i) => { const [s, t] = r.outline.at(i - 1); if (v > y !== t > y && x < (s - u) * (y - v) / (t - v) + u) odd = !odd }); return odd }
    return {inside: p.y < model.top && model.rooms.some(within), room: model.rooms.find(within)?.id, open: !state.roof || state.cut != null}
  }
  /* Indoors the light has bounced off pale walls, so the shade is lighter and warmer than outside. */
  function mood(gathered) {
    const {inside, open} = where()
    air.uIn.value = inside ? 1 : 0
    sky.color.set('#f7fbff')
    sky.groundColor.set(inside || open ? '#f4ebdc' : '#d3d0be')
    sky.intensity = base * (inside ? 1.55 : open ? 1.4 : 1)
    if (ao) ao.blendIntensity = inside ? .55 : .9
    if (!gathered) return
    // The gathered sky takes over most of the even light. What stays is light thrown back by the ground and by walls.
    if (inside) { sky.color.set('#fdfaf4'); sky.groundColor.set('#f1e8d9'); sky.intensity *= .66 } else if (open) sky.intensity *= .78
    else { sky.color.set('#a3a6a4'); sky.groundColor.set('#cdbf9f'); sky.intensity *= .72 }
    dome.intensity = base * (inside ? 3.4 : open ? 1.2 : 1.9)
    if (ao) ao.blendIntensity = inside ? .6 : .4
  }
  let base = 2
  /* One pass of many, with the sun moved within a small disc, the sky lit from one more direction and the picture shifted by part of a dot. */
  const quad = new T.Mesh(new T.CircleGeometry(4, 3), new T.MeshBasicMaterial({blending: 5, blendEquation: 100, blendSrc: 201, blendDst: 201, depthTest: false, depthWrite: false, transparent: true, toneMapped: false, fog: false}))
  const flat = new T.Scene(), lens = new T.OrthographicCamera(-1, 1, 1, -1, -1, 1), one = new Uint16Array(4)
  quad.frustumCulled = false
  // One large triangle covers the screen, and its picture has to match the screen corner to corner.
  { const p = quad.geometry.attributes.position; quad.geometry.setAttribute('uv', new T.Float32BufferAttribute([...Array(p.count).keys()].flatMap(i => [p.getX(i) / 2 + .5, p.getY(i) / 2 + .5]), 2)) }
  flat.add(quad)
  const part = (i, k) => (.5 + (i + 1) * k) % 1
  function gather(i) {
    const w = sum.width, h = sum.height, [low, high] = model.bounds, middle = sun.target.position, home = sun.position.clone()
    mood(true)
    const far = size * 3, a = part(i, .7548776662) * 2 * Math.PI, r = Math.sqrt(part(i, .5698402909)) * far * .011, along = home.clone().sub(middle).normalize()
    const side = new T.Vector3(0, 1, 0).cross(along).normalize(), up = along.clone().cross(side)
    sun.position.addScaledVector(side, Math.cos(a) * r).addScaledVector(up, Math.sin(a) * r)
    const y = .07 + .93 * part(i, .6180339887), turn = part(i, .7548776662 * .5698402909 * 2.3) * 2 * Math.PI, flatly = Math.sqrt(1 - y * y)
    dome.visible = true
    dome.target.position.copy(middle)
    dome.position.copy(middle).add(new T.Vector3(Math.cos(turn) * flatly, y, Math.sin(turn) * flatly).multiplyScalar(far))
    Object.assign(dome.shadow.camera, {left: sun.shadow.camera.left, right: sun.shadow.camera.right, top: sun.shadow.camera.top, bottom: sun.shadow.camera.bottom, near: .5, far: size * 7})
    dome.shadow.camera.updateProjectionMatrix()
    // One small light a pass, with a shadow: a dot of a window by day, a lamp after dark, or each in turn.
    const {inside, room} = where(), on = lamps.filter(l => l.intensity > 0), turns = [...(on.length ? ['lamp'] : []), ...(inside && glazing.length && base > .7 ? ['window'] : [])], own = turns[i % turns.length], count = Math.floor(i / turns.length)
    for (const l of lamps) l.visible = !on.length
    if (own === 'window') {
      // Windows count by their size and by how near they are to what is being looked at.
      const near = controls.target.clone().lerp(camera.position, .5), share = glazing.map(g => (g.rooms.includes(room) ? 5 : 1) * g.area / (3 + g.a.clone().addScaledVector(g.b, .4).addScaledVector(g.c, .4).distanceToSquared(near)))
      let pick = part(count, .6180339887) * share.reduce((x, y) => x + y, 0), g = 0
      while (g < share.length - 1 && (pick -= share[g]) > 0) g++
      let u = part(count, .7548776662), v = part(count, .5698402909)
      if (u + v > 1) { u = 1 - u; v = 1 - v }
      pane.position.copy(glazing[g].a).addScaledVector(glazing[g].b, u).addScaledVector(glazing[g].c, v)
      pane.color.set('#f6fbff')
      Object.assign(pane, {intensity: 4.6 * base * turns.length, distance: 0, decay: 1.35})
    }
    if (own === 'lamp') {
      const l = on[count % on.length]
      pane.position.copy(l.position)
      // A lampshade is a hand wide, so its shadow is soft too.
      pane.position.x += .12 * (part(count, .7548776662) - .5); pane.position.z += .12 * (part(count, .5698402909) - .5)
      pane.color.copy(l.color)
      Object.assign(pane, {intensity: l.intensity * on.length * turns.length, distance: 9, decay: l.decay})
    }
    pane.visible = !!own
    camera.setViewOffset(w, h, part(i, .7548776662) - .5, part(i, .5698402909) - .5, w, h)
    renderer.shadowMap.needsUpdate = true
    composer.render()
    camera.clearViewOffset()
    dome.visible = pane.visible = false
    for (const l of lamps) l.visible = true
    sun.position.copy(home)
    quad.material.map = composer.readBuffer.texture
    const kept = renderer.autoClear
    renderer.autoClear = !i
    renderer.setRenderTarget(sum)
    if (!i) { renderer.setClearColor(0, 0); renderer.clear() }
    renderer.autoClear = false
    renderer.render(flat, lens)
    renderer.setRenderTarget(null)
    renderer.autoClear = kept
    // Reading one dot back makes the wait real, so that the time a pass takes can be measured.
    renderer.readRenderTargetPixels(sum, 0, 0, 1, 1, one)
  }
  const GATHER = 64
  let resting = 0, slow = false
  function paint() { if (!model || !composer) return; mood(); composer.render(); develop(composer.readBuffer) }
  /* Once nothing moves, the view goes on to gather light. A computer that needs long for one pass keeps the quick picture. */
  function rest(i = 0) {
    cancelAnimationFrame(resting)
    if (slow || !model || !composer) return
    resting = requestAnimationFrame(() => {
      const began = performance.now()
      gather(i)
      if (i > 1 && performance.now() - began > 90) { slow = true; return draw() }
      if (i > 22 && (i % 4 === 3 || i === GATHER - 1)) develop(sum, i + 1)
      if (i < GATHER - 1) rest(i + 1)
    })
  }
  let still_ = 0
  function draw() {
    clearTimeout(still_)
    cancelAnimationFrame(resting)
    still_ = setTimeout(rest, 280)
    if (queued) return
    queued = true
    requestAnimationFrame(() => { queued = false; if (box.clientWidth) paint() })
  }
  function fit() {
    const w = box.clientWidth, h = box.clientHeight
    if (!w || !h) return
    cancelAnimationFrame(resting)
    renderer.setPixelRatio(Math.min(2, devicePixelRatio))
    renderer.setSize(w, h)
    camera.aspect = w / h
    camera.updateProjectionMatrix()
    const k = renderer.getPixelRatio()
    passes(w * k, h * k)
    composer.setPixelRatio(1)
    composer.setSize(w * k, h * k)
    draw()
  }
  function place(v, aspect) {
    camera.position.copy(at(v.eye))
    controls.target.copy(at(v.target))
    // Views are composed for a wide frame. A narrow one steps back, or opens the lens indoors.
    const tall = Math.max(1, 1.45 / aspect)
    if (v.angle < 50) camera.position.sub(controls.target).multiplyScalar(tall).add(controls.target)
    camera.fov = v.angle < 50 ? v.angle : Math.min(88, v.angle * Math.sqrt(tall))
    camera.updateProjectionMatrix()
    controls.update()
  }
  let run = 0
  function show(v, still) {
    state.roof = v.roof !== false
    state.cut = null
    const from = [camera.position.clone(), controls.target.clone(), camera.fov], own = ++run
    place(v, camera.aspect)
    const to = [camera.position.clone(), controls.target.clone(), camera.fov]
    if (still || matchMedia('(prefers-reduced-motion: reduce)').matches || document.hidden) return apply()
    const began = performance.now()
    const move = now => {
      if (own !== run) return
      clearTimeout(still_)
      cancelAnimationFrame(resting)
      const t = Math.min(1, (now - began) / 700), e = 1 - Math.pow(1 - t, 3)
      camera.position.lerpVectors(from[0], to[0], e)
      controls.target.lerpVectors(from[1], to[1], e)
      camera.fov = from[2] + (to[2] - from[2]) * e
      camera.updateProjectionMatrix()
      camera.lookAt(controls.target)
      paint()
      if (t < 1) requestAnimationFrame(move); else { controls.update(); draw() }
    }
    apply()
    requestAnimationFrame(move)
  }
  controls.addEventListener('change', () => { keepUp(); draw() })
  controls.addEventListener('start', () => run++)
  let down = null
  const ray = new T.Raycaster()
  renderer.domElement.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY] })
  renderer.domElement.addEventListener('pointerup', e => {
    if (!onPick || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return
    const r = renderer.domElement.getBoundingClientRect()
    ray.setFromCamera(new T.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), camera)
    const hit = ray.intersectObjects(parts, false).find(h => (state.cut == null || h.point.y < state.cut) && h.object.userData.kind !== 'trim' && (state.roof && state.cut == null || !['roof', 'ceiling'].includes(h.object.userData.kind)))
    onPick(hit ? hit.object.userData : null)
  })
  new ResizeObserver(fit).observe(box)
  return {
    state, apply, show, fit, element: renderer.domElement,
    set(m) { const first = !model; model = m; build(); if (first) { fit(); show(m.views[0], true) } },
    colours(c) { state.colours = c; build() },
    /* A still at any size, for saving and for the printed study. */
    still(v, w, h, changes = {}, patience = 5000) {
      clearTimeout(still_)
      cancelAnimationFrame(resting)
      const kept = {...state}, ratio = renderer.getPixelRatio(), seen = [camera.position.clone(), controls.target.clone(), camera.fov, camera.aspect]
      Object.assign(state, changes)
      renderer.setPixelRatio(1)
      renderer.setSize(w, h, false)
      camera.aspect = w / h
      if (v) { state.roof = v.roof !== false; place(v, camera.aspect) }
      camera.updateProjectionMatrix()
      passes(w, h)
      apply()
      // Compile and time a pass first. Where only a few would fit in the time, one plain picture looks better than a rough sum.
      gather(0)
      let began = performance.now()
      gather(0)
      const each = Math.max(1, performance.now() - began), many = Math.min(GATHER + 32, Math.floor(patience / each))
      if (many >= 24) { for (let i = 1; i < many; i++) gather(i); develop(sum, many) } else paint()
      box.dataset.passes = many
      const url = renderer.domElement.toDataURL('image/jpeg', .9)
      Object.assign(state, kept)
      ;[camera.position, controls.target].forEach((p, i) => p.copy(seen[i]))
      camera.fov = seen[2]; camera.aspect = seen[3]
      renderer.setPixelRatio(ratio)
      fit()
      apply()
      return url
    }
  }
}

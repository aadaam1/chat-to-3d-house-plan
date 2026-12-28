// The garden of the invented Corner House: a terrace to eat on, a path to the door, a quiet court behind.
function sketch(k) {
  const g = k.house.ground, timber = ['#d3b48d', '#cba980', '#dabd98'], dark = '#33504a'

  function chair(x, y, turn) {
    const a = turn * Math.PI / 180, at = (u, v) => [x + u * Math.cos(a) - v * Math.sin(a), y + u * Math.sin(a) + v * Math.cos(a)]
    for (const [u, v] of [[-.19, -.19], [.19, -.19], [-.19, .19], [.19, .19]]) k.beam([...at(u, v), top], [...at(u, v), top + (v > 0 ? .84 : .43)], .035, .035, dark)
    k.box([x - .22, y - .22, top + .43], [x + .22, y + .22, top + .46], k.pick(timber), {turn})
    for (const h of [.6, .74]) k.beam([...at(-.2, .19), top + h], [...at(.2, .19), top + h], .03, .08, k.pick(timber))
  }
  const top = -.05

  k.layer('Terrace')
  k.stones([-.4, -3.65], [4.9, -3.65], .52, .38, undefined, {z: g})
  k.slab([[5.2, -4.3], [7.4, -4.3], [7.4, -3.4], [5.2, -3.4]], -.12, .1, '#d9d2c3', {look: 'paving'})
  // Table and chairs
  k.box([2.1, -2.75, top + .7], [4.3, -1.9, top + .74], '#cfae84', {look: 'wood'})
  for (const x of [2.25, 4.15]) for (const y of [-2.62, -2.03]) k.beam([x, y, top], [x, y, top + .7], .06, .06, dark)
  for (const x of [2.6, 3.2, 3.8]) { chair(x, -1.6, 0); chair(x, -3.02, 180) }
  k.pipe([3.1, -2.3, top + .74], [3.1, -2.3, top + .96], .045, '#a9c4c4', {end: .06})
  k.shrub(3.1, -2.3, .13, '#b9c184', {z: top + .92, high: .22})
  // Pots by the doors
  for (const [x, s] of [[6.5, .24], [7.0, .17]]) { k.pipe([x, -.75, top], [x, -.75, top + s * 1.7], s * .75, '#b9674a', {end: s}); k.shrub(x, -.75, s * 1.25, '#a3b184', {z: top + s * 1.5, high: s * 3.4}) }

  k.layer('Firewood')
  for (let row = 0; row < 8; row++) for (let i = 0; i < 13; i++) k.pipe([-.75, .1 + i * .15 + row % 2 * .07, g + .2 + row * .13], [-.36, .1 + i * .15 + row % 2 * .07, g + .2 + row * .13], k.random(.052, .07), k.pick(['#d8bd97', '#c8a57c', '#bb9a75']), {sides: 9})
  k.box([-.85, 0, g], [-.32, 2.15, g + .1], '#8d755c')
  k.sheet([[-.95, -.1, g + 1.35], [-.3, -.1, g + 1.5], [-.3, 2.25, g + 1.5], [-.95, 2.25, g + 1.35]], .04, dark)
  for (const y of [.02, 2.13]) k.beam([-.82, y, g], [-.82, y, g + 1.33], .06, .06, '#8d755c')

  k.layer('Way in')
  for (let i = 0; i < 7; i++) k.box([12.55 + i * .72, 5.3, g], [13.15 + i * .72, 6.2, g + .05], k.pick(['#d9d2c3', '#cfc7b7', '#e0dacd']), {turn: k.random(-2, 2)})
  k.slab([[12.3, 4.7], [13.3, 4.7], [13.3, 6.8], [12.3, 6.8]], -.06, .14, '#d9d2c3', {look: 'paving'})
  k.box([12.42, 6.95, g + .4], [12.82, 8.35, g + .46], '#cfae84', {look: 'wood'})
  for (const y of [7.1, 8.2]) k.box([12.46, y - .04, g], [12.78, y + .04, g + .4], dark)

  k.layer('Vegetable beds')
  for (const y of [1.2, 3.4, 5.6]) {
    k.box([-7.2, y, g], [-3.6, y + 1.2, g + .38], '#bfa079', {look: 'wood'})
    k.box([-7.13, y + .07, g + .3], [-3.67, y + 1.13, g + .4], '#8b7663')
    for (let i = 0; i < 9; i++) for (const d of [.32, .85]) k.shrub(-6.9 + i * .38, y + d, k.random(.1, .17), k.pick(['#a9bd84', '#8fa873', '#c3c98d', '#b7899a']), {z: g + .38, high: k.random(.2, .5)})
  }

  k.layer('Court')
  k.slab([[3.4, 6.7], [6.9, 6.7], [6.9, 11.4], [3.4, 11.4]], g + .03, .1, '#ded7c8', {look: 'paving'})
  k.box([4, 10.6, g + .4], [6.3, 11.0, g + .46], '#cfae84', {look: 'wood'})
  for (const x of [4.3, 6]) k.box([x - .05, 10.65, g], [x + .05, 10.95, g + .4], '#b8ae9d')

  k.layer('Planting')
  k.hide('trees')
  k.tree(-6, -4, 6.8, 2.4, '#b3c194')
  // The three on the neighbours' ground
  for (const [x, y, high, r] of [[-12.6, -6.9, 6, 2.4], [-11.7, 22.5, 5.4, 2.2], [24.7, -9.6, 7.2, 2.8]]) k.tree(x, y, high, r, k.pick(['#b3c194', '#a9b78a']))
  k.tree(2.6, 8.2, 6.2, 1.5, '#c1cc9f', {bark: '#d9d4c8', stem: .4})
  k.tree(1.3, 9.9, 5.4, 1.3, '#c1cc9f', {bark: '#d9d4c8', stem: .42})
  k.grass([[-12, -13], [13, -13], [13, -8.2], [6, -6.4], [-3, -6.2], [-12, -7]], 1700, .55, undefined, {flowers: ['#efe3b4', '#d99a6c', '#c6cfe0', '#f3efe4'], share: .35})
  k.grass([[-.3, -4.6], [4.9, -4.6], [4.9, -3.95], [-.3, -3.95]], 160, .42, ['#b9c184', '#a5ae97'], {flowers: ['#a99bc6', '#c0b2d8'], share: .8})
  k.grass([[12.4, 9], [13.1, 9], [13.1, 14.6], [12.4, 14.6]], 130, .5, ['#b9c184', '#cccd93'], {flowers: ['#efe3b4'], share: .4})
  for (let y = -5; y < 13; y += 1.05) k.shrub(16.6 + k.random(-.2, .2), y, k.random(.65, .85), k.pick(['#a3b184', '#9aab7c', '#afbb8b']), {high: k.random(1.5, 2)})
  for (const [x, y, r] of [[8.4, -1.6, .45], [9.3, -1.9, .6], [10.4, -1.3, .4], [-1.6, 6.9, .5], [-2.4, 7.6, .7]]) k.shrub(x, y, r, k.pick(['#a9b78a', '#b9c184']))

  k.view('The corner', [15.2, -10.8, g + 1.6], [7.6, .6, 1.75], 44, {hour: 10.5})
  k.view('Supper on the terrace', [-1.9, -4.9, g + 1.6], [5.2, -1.3, .9], 56, {hour: 16})
  k.view('Coming home', [15.6, 1.4, g + 1.6], [11.6, 7.2, 1.1], 58, {hour: 9})
  k.view('The quiet court', [1.0, 14.6, g + 1.6], [5.8, 7.6, 1.15], 58, {hour: 17})
}

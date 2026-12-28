# The sketch kit

A sketch is one function in `cottage sketch.js`, next to `cottage.json`. It is plain JavaScript and runs in the browser that shows the house. Only use sketch files you wrote or trust.

```js
function sketch(k) {
  const g = k.house.ground

  k.layer('Terrace')
  k.planks([0, -4], [5, -0.3], g + .16)
  k.stones([-1, -4.6], [6, -4.6], .45, .35, undefined, {z: g})

  k.layer('Pergola', {roof: true})            // hidden when the roof is off
  for (const x of [0, 2.5, 5]) k.beam([x, -4, g], [x, -4, g + 2.5], .12, .12)
  k.beam([-.2, -4, g + 2.5], [5.2, -4, g + 2.5], .1, .18)

  k.layer('Garden')
  k.grass([[-8, -12], [9, -12], [9, -6], [-8, -6]], 900, .5, undefined, {flowers: ['#c9825b', '#efe3b4']})
  k.tree(-6, -5, 6.5, 2.1)

  k.view('Evening on the terrace', [9, -9, g + 1.6], [2, -1, g + 1.4], 42)
}
```

All sizes are in metres. Points are `[x, y, z]`, or `[x, y]` where the height is given apart. A colour is `'#cfae84'`. Where a list of colours is taken, each piece picks one.

| Tool | Draws |
|---|---|
| `k.box(low, high, colour, {turn, look})` | A block between two opposite corners, turned by degrees around its middle |
| `k.beam(from, to, wide, high, colour)` | Squared timber or steel between two points |
| `k.pipe(from, to, radius, colour, {end})` | A round post, pipe or trunk. `end` makes it taper |
| `k.slab(outline, top, thick, colour, {look})` | Paving, a bed, a tabletop, of any outline |
| `k.sheet(points, thick, colour)` | A flat roof plane, sail or panel anywhere in space |
| `k.planks(low, high, top, colours, {across, wide})` | A deck of boards, along X or across it |
| `k.stones(from, to, high, thick, colours, {z, cap})` | A dry stone wall |
| `k.fence(points, high, colour, {gap, z})` | Posts, rails and slats along a line. `gap: 0` leaves the slats out |
| `k.water(outline, top)` | A pond or pool. Put an edge of `slab` or `stones` around it |
| `k.glass(points)` | A pane, for a glasshouse or a rail |
| `k.grass(outline, count, high, colours, {flowers, share, z})` | Tufts inside an outline, never inside the house |
| `k.shrub(x, y, radius, colour, {high, z})` | A bush |
| `k.tree(x, y, high, radius, colour, {stem, bark, z})` | A tree with a trunk and branches |
| `k.view(name, eye, target, angle, {hour, month, roof})` | A camera with its own time of day, and a button for it on the 3D page. `roof: false` looks in from above |
| `k.layer(name, {roof})` | Starts a group. With `roof: true` it disappears together with the roof |
| `k.hide(id)` | Leaves out a piece of furniture, a roof or a window frame of the plain model, or all `'trees'`, so you can draw a better one in the same place |
| `k.random(a, b)`, `k.pick(list)` | Chance that comes out the same each time |
| `k.scatter(outline, count)` | Points inside an outline and outside the house |

`look` lays a quiet grain on a surface: `'wood'`, `'paving'`, `'tiles'`, `'roof'` or `'floor'`.

`k.house` tells you where you are: `rooms` with their outlines, `bounds` (the two corners of all walls), `ground` and `top`.

Repeat things with ordinary loops, and write your own small functions for a chair or a raised bed. If the file has a mistake, `pictures` says what it was, and the 3D page shows the house without the sketch.

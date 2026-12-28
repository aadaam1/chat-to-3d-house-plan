---
name: house-3d
description: Hand draw the garden, terrace, carport, planting, stone, timber and details around a house made with Chat to 3D House Plan, and take good pictures of it. Use when the plain model looks bare, when someone wants a scene, a view or a rendering, or before making a book about the house.
---

# House in 3D

The library builds the house exactly as measured. What makes a picture feel like a place is drawn by you: the terrace someone sits on, grass that moves, the wall that holds the slope, the shed at the end of the path.

You write that layer as a small file next to the house, `cottage sketch.js`. It shows up in `view`, `book` and `pictures`. It can add, and it can hide a piece of furniture, a roof or a window frame to draw a finer one in the same place, but it cannot move a wall or change a number.

`references/kit.md` lists every tool with an example. Read it before you write.

## 1. Find out where things are

Read the house file for walls, doors, terraces and the ground height. Axes are X east, Y north, Z up, in metres, the same as in the house file. Open `… pictures cottage.json` once and look, so that you know which corner you are drawing at.

Decide what belongs there with the person: how they arrive, where they sit, what they grow, what the edge of the plot is made of. Suggest what fits the climate and the place. If the thing affects the study (a carport by the boundary, a tree that shades a window), it belongs in the house file as well, so that light and distances count it.

**When a design already exists**, with drawings or a model of its own, the sketch follows it. Do not invent a garden beside a real one.

- List every thing outside with its position and size before you draw, and say in a comment where the figures come from. Mind the axes: many 3D programs have Y up and Z south.
- Compare the plain model with the design's own heights: ridge, eaves, wall tops. The house file gives the underside of a roof and the library puts the thickness on top. If the design hangs its insulation below, the drawn roof is too high and its edge too thick. Hide it and draw the roof where the design has it.
- Leave out what the design keeps as an option, and say so next to the picture. A pond without its fence needs a word.

## 2. Compose before you decorate

Work in this order, and take a picture after each step:

1. **Ground**: paths, paving, decks, beds. Edges that line up with walls, doors and window edges.
2. **Structure**: posts, beams, a pergola, a carport, low walls, a bench. Real sizes: posts 10 to 16 cm, boards 14 cm, a seat 45 cm high, a rail 1 m.
3. **Planting**: one or two trees that frame the house, shrubs in uneven groups, tall grass where nobody walks.
4. **Life**: a table laid outside, firewood, a bicycle, a watering can. Two or three things. Stop there.

## 3. Rules of a good scene

- Everything touches the ground or something that does. Look from low down for things that float.
- Things have thickness. Use `box`, `beam` and `slab`, never a bare plane for something solid.
- Use the colours the house already has, a little paler or darker. Two or three materials outside are enough.
- Nature is uneven. Vary sizes, spacing and turn with `k.random` and `k.pick`. People build straight, plants do not grow straight.
- Do not hide the house. Keep trees out of the line between the camera and the door, and do not stand the camera inside a tree or behind a post.
- Keep it light: up to about 4,000 tufts of grass and 20 trees in all.
- Do not draw what is not decided as if it were. A pond nobody asked for becomes a promise.

## 4. Take the pictures

```sh
python3 -m houseplan pictures cottage.json --hour 17 --month 9
python3 -m houseplan view cottage.json
```

Good default light is a low sun from the side: 9:00 or 17:00 in June, 11:00 or 14:00 in winter. Noon looks flat.

Add your own cameras with `k.view`. For outside, stand at eye height, 1.6 m, about one and a half house lengths away, at a corner, and aim at 1.5 m. Indoors stand in a corner at 1.4 m with an angle of 60 to 70. Leave a third of the picture for sky or floor. Take one wide view, one of the way in, one from the best seat and one at dusk.

Then look at each picture and ask: what do I see first, is anything floating or cut through, would I want to be there? Change one thing and take it again. Three rounds is normal.

## 5. Going further

For films, photo-like renders or another program, `… draw` writes `house.obj` with its materials. Import it into Blender or similar at a scale of 1 metre. The measured walls stay the truth, so correct the house file and export again if something there is wrong.

Tell the person which parts are measured and which are your sketch. A picture is an idea of a mood, and the house file is what the numbers come from.

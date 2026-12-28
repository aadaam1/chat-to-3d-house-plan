---
name: house-surroundings
description: Read satellite pictures, map screenshots and photos of the neighbourhood, and put the surrounding buildings and trees around a house made with Chat to 3D House Plan, with estimated heights, so that shade, light, views and 3D are closer to the truth. Use when someone gives a picture from above or photos of the plot, or mentions a tall neighbour, shade or a view to protect.
---

# House surroundings

A neighbour can take more winter sun than any window can give back. Most people have no survey, but they do have a phone and a map. That is enough for a fair estimate, as long as it is called one.

You look at the pictures and write down where things are, in pixels. The library does the rest: metres, compass, heights from shadows, ranges, and hours of sun lost.

## 1. Ask for pictures

All of it is optional. One picture from above is worth the most.

- **From above:** a screenshot of any satellite map with the scale bar in it, north up if possible, straight down and not tilted. Crisp shadows help. The date of the picture helps even more, and many maps show it.
- **From the ground:** a photo of each neighbouring building, taken straight on, with something of known size beside it: a door, a person, a car.
- **In words:** "two storeys with a steep roof to the east, about ten metres away" also works.

The person takes the pictures. Never look a plot up yourself, and never put an address, coordinates or a picture of the plot into a search or an online service. Keep the pictures beside the house file. They show the exact place, so do not pass them on or put them in a study. Check that the person may use the map picture for their own planning.

If the plot has no buildings within about three times their height, say that it hardly matters and move on.

## 2. Start the file

```sh
python3 -m houseplan around cottage.json --template
```

This starts `cottage around.json`. `HOUSE-FILE.md` lists every field. All points in the picture are `[x, y]` in pixels from its top left corner.

1. `picture`: the file name.
2. `scale`: both ends of the scale bar and what it says in metres. No bar? Use something of known length, such as the plot's own side or a parked car (about 4.5 m, rough).
3. `north`: degrees clockwise from the top of the picture to north. Usually 0.
4. `house`: one point in the picture and where the same point is in the house file. This ties the two together.
5. `date`: the day the picture was taken, if known. Without it, shadows still work beside one thing of known height, in `known`.

## 3. Trace

Open the picture large, in parts if you can. For each building that could shade or be seen:

- `corners`: where the walls meet the **ground**, going round. In most pictures tall buildings lean, so the roof sits off its base. Trace the base, or trace the roof and move it back.
- `roof`: `gable` if you see a ridge, else `flat`.
- One or more clues for the height. Give all you have, and the library uses the firmest:

| Clue | How | How firm |
|---|---|---|
| `shadow` | From the top of something to the tip of **its own** shadow. For a gable, from the end of the ridge to the point it throws. On level ground | Good, with a date or a known height |
| `photo` | From a photo taken straight on: pixels from ground to top, and pixels of a thing beside it with its size in metres (a door is about 2.1) | Good |
| `height` | The person measured it or has it from papers | Best |
| `storeys` | Counted | Rough |

Trees: `at` is the middle of the crown and `across` its width in pixels. Give `height` if a photo shows it, and `evergreen` for conifers.

**Contours.** If the map shows them, put a few into `heights`: `{"m": 312, "line": [[x, y], …]}` for a contour and `{"m": 313.5, "at": [x, y]}` for a spot height. Choose points on every side of the house. `place` then says how the ground falls.

Do not trace what you cannot see. Write down what is unclear and ask.

## 4. Check it by eye

```sh
python3 -m houseplan around cottage.json --check
```

This changes nothing. It prints each height with its range, says when two clues disagree, and saves `cottage around.png`, your outlines drawn back over the picture. **Open it.** Outlines that sit beside the walls mean the scale, the north or the house point is off. Correct and repeat.

When it fits, run the same command without `--check`. It writes the neighbours and trees into the house file and keeps a copy of the file as it was. You can run it again after a correction.

## 5. Say what it means

The command also says how many hours of sun the neighbours take from each room and the terrace, with the lowest and the highest likely height, and which one building is worth measuring. Pass it on like this:

> The barn is about 6.8 m, somewhere between 6 and 8. It takes about an hour of March sun from the terrace. If it is really 8, it takes two. It is the only one worth measuring.

Then use it: move the terrace, turn the big window, or raise a sill where a neighbour looks in. Results of a simulated year are out of date now, so run it again before quoting any.

Everything here is an estimate from pictures. A surveyor measures heights and boundaries, and a planning office says what may be built next door later.

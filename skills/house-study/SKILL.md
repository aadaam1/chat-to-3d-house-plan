---
name: house-study
description: Turn an idea for a house into a concept study with a floor plan, furniture, 3D, room checks, daylight, heat and a PDF, using the Chat to 3D House Plan library. Use when someone wants to sketch, compare or check a house layout before talking to an architect.
---

# House study

Work from one house file (JSON). Everything else is made from it: plans, elevations, sections, 3D, room checks, light, heat, cost and the PDF. `HOUSE-FILE.md` at the root of this library describes every field.

## 1. Talk first

Start with the people, then the plot. Ask only what changes the first sketch, a few questions at a time:

- Who will live there, and does anyone need step-free rooms?
- How many bedrooms and bathrooms? Does anyone work from home?
- About what size, and one storey or two?
- How would they like to heat? A stove, a boiler or a heat pump each need their own place.
- Roughly how warm or cold is the climate? A latitude rounded to a whole degree is enough.
- Budget range, if they want costs.
- Do they have pictures? A satellite screenshot with its scale bar, photos of the neighbours, a sketch on paper, rooms they like.

Write the answers back as a brief of five to ten lines: must have, would like, can do without, and what you assumed because nobody said. Ask if it is right. A good brief saves more rounds than anything else. If they would rather see something first, assume, say what you assumed, and draw.

Say early that a house takes several rounds. The first version is there to disagree with.

Then the plot, **before the first sketch**. Use the `plot-checklist` skill. It covers what may be built, how houses look in that place, slope and contours, limits, neighbours, the way in, energy rules, heating, connections, soil and builders nearby. Most of it you look up yourself, and a few points only the municipality can answer.

```sh
python3 -m houseplan checklist cottage.json
```

Every answer is optional. What helps most at the start is the country and region, the size or corners of the plot, a point in decimal degrees for sun and weather, and any document or link they already have.

Say that they can skip all of this. "Skip everything and just design" is a good answer: run `python3 -m houseplan place cottage.json --skip` and do not bring it up again.

Coordinates stay on the person's computer. `place` keeps a point to a tenth of a degree and only the shape of the plot. Never put coordinates, an address or a plot number into a web search, a message or any other file. Search with the name of the country, region or town only.

## 2. Make a first version

Use the `house-layout` skill for the design itself. This page is about the steps.

```sh
python3 -m houseplan new cottage.json --shape bar --storeys 1 --length 14 --depth 8 --latitude 50 --climate temperate
python3 -m houseplan check cottage.json
python3 -m houseplan rooms cottage.json
```

`new` gives a furnished house to change from. Open it for the person with `python3 -m houseplan edit cottage.json`, or change the file yourself and check it again.

If a place was given, add it with `python3 -m houseplan place cottage.json --country … --plot 30x45` and use the `local-rules` skill before the layout settles. Ceiling heights, stairs and distances to the boundary are cheap to change now.

If they gave pictures of the neighbourhood, or mention a tall neighbour, use the `house-surroundings` skill now. Shade decides where the terrace and the big windows go.

**Before you show it**, use the `house-review` skill on your own draft and put right what is clearly strange. Nobody should be the first to notice that the fridge opens the wrong way.

## 3. Go round this loop

1. Change one thing in the file.
2. Run `check` and `rooms`. Fix every line marked `FIX`. Talk over lines marked `tight`.
3. Run `review` and look at the plan and rooms as pictures, as `house-review` describes. A house can pass every check and still be strange.
4. Tell the person what changed, what it improved and what it cost elsewhere. Ask what looks strange to them.

Offer two or three different ideas early. Keep each as its own file, and compare results folders with `houseplan compare`.

Never change a layout only to turn a check green. The checks are rules of thumb, and the person decides.

## 4. Add a year of weather

`run` needs Radiance and a weather file (`.epw`). Ask before downloading either. `place --get-weather` fetches a typical year from the European Commission's PVGIS service. It sends the position, rounded to a tenth of a degree, so ask first. Otherwise a file for the nearest airport is usually close enough. Read `index.html` in the results folder and explain it in plain words: where daylight is enough, which rooms get too warm, and which single change helps most.

## 5. Add costs, if wanted

Use the `local-prices` skill to fill in the price file. Give ranges and name what is missing. Never fill a gap from memory.

## 6. Say how it will run

`python3 -m houseplan systems cottage.json --template` starts a small file about the people, the heating, solar panels, rain and energy prices, and lists what is still worth asking. Everything left open is a rule of thumb and is marked as assumed. This gives heat for the coldest day, fresh air for each room, power from the roof, a rain tank and sun in the garden.

## 7. Make the study

```sh
python3 -m houseplan book cottage.json
```

Open the PDF and look at every page before handing it over. Say what the study is: a way to compare ideas and brief an architect. It does not cover structure, fire, moisture, planning rules or soil.

## 8. Go further, if they like it

- `house-layout` for better plans and an honest opinion on this one
- `draw` for the files an architect or engineer asks for: IFC, DXF and lists of windows, rooms and areas
- `house-3d` to draw the terrace, garden and details around the house
- `pictures` for the 3D views, with a prompt beside them for an image generator. If you can make images yourself, give it the picture and the prompt, compare the result with the original window by window, and call it an artist's impression
- `house-book` for a PDF designed for this house, with numbers taken from `houseplan facts`

---
name: house-layout
description: Design or improve the floor plan of a small house, from the brief to two or three different ideas and a careful look at the best one. Use when someone wants a layout, asks why a plan feels wrong, or wants windows, rooms, roof or outdoor spaces to fit together better.
---

# House layout

Commands can say that a door hits a wardrobe. They cannot say that a house is good to live in. That part is yours, and this page is how to do it well.

## Start with a day, then a list

Ask how a normal day goes, before asking for rooms: who gets up first, where wet shoes come in, who cooks and who keeps them company, where someone can be alone, what happens when guests stay. Two or three questions at a time. Then write the brief back in a few lines: must have, would like, can do without. Agree on it.

## Let the plot place the house

Draw nothing before you know where the sun, the view, the road, the slope and the neighbours are. `houseplan checklist cottage.json` shows what is known about the plot and what each answer means for the house. If the person does not know, pick likely answers and say so.

- In the northern half of the world, living rooms face south, with bedrooms and work to the east or north. Turn this round in the south.
- Put the terrace where the sun is when people sit outside. Often that is evening, so look west too.
- Fit in on purpose. Where houses stand alone, sit around a yard or line the street, start from that shape and roof, and leave it only for a reason you can name.
- On a slope, lay the long side along the contours, and settle early which door and which terrace meet the ground.
- Arrive on the road side. Keep the private side out of sight from the gate.
- Bathrooms, storage, stairs and the plant room go on the cold or noisy side.

## Make two or three ideas that really differ

Change the idea, not the size: a long house along the sun, an L that shelters a court, a compact two-storey one. Give each its own file and one sentence on what it is good at and what it gives up. Draw all of them, look at them side by side, and recommend one.

## What makes a plan good

**Ways through.** From the door you can reach every room without crossing a seat or a cooking place. A hall earns its size by holding coats, light or a view. If more than about a tenth of the floor is only for walking, look again.

**What you see.** Stand at the front door, the hob, the sofa and the pillow in turn. Each should look at something worth seeing, and none should look at a toilet.

**Wet rooms together.** Kitchen, bathroom, toilet and washing share walls or lie above each other. Short pipes are cheap and quiet.

**Quiet beside quiet.** A bathroom or a television wall does not back onto a pillow. Put wardrobes between.

**Furniture first.** Every room has one long wall without doors or low windows for its largest piece. Draw the furniture at true size before believing a room.

**Room to change.** One room near a bathroom can be an office, a child's room or a bedroom for old age.

## Windows

People notice these at once, and random ones make a good plan look careless.

- Line up the tops of all windows and doors on a wall at one height, usually 2.10 to 2.30 m. Line up sills where you can.
- Use few sizes, repeated. Put windows on the same centre line when they sit above each other.
- Light from two sides makes a room feel larger than more glass on one side.
- Large glass faces the winter sun and has an overhang or awning for summer. East and west glass is the hardest to shade.
- A window above a worktop starts at 1.10 m or higher. A window beside a seat may go almost to the floor.

`check` names windows on one wall whose tops differ. Leave a difference only when it has a reason, and say the reason.

## Roof and shape

One simple roof beats three clever ones. Each corner and valley costs money and leaks heat. Check that the ridge, the eaves and the top of the windows leave room for each other. If rooms open to the roof, choose which ones, and draw a section.

## Outside belongs to the plan

Place the terrace, the path from the car, bins, the shed, washing lines and the wet-shoe door as part of the plan. Give outbuildings a clear distance and a clear relation to the house: a shared line, a court, or a covered way.

## Check, then look, then talk

Look at it with the `house-review` skill first. It is about what strikes a stranger as odd, and that comes before any rule.

```sh
python3 -m houseplan check cottage.json
python3 -m houseplan rooms cottage.json --all
python3 -m houseplan draw cottage.json
```

Fix every `FIX`. Talk over `tight`. Then look at the plan and answer in words, for yourself:

1. What is the best place in this house, and at what hour?
2. What will annoy them in the first winter?
3. Which line on the plan could go without anyone missing it?

Tell the person the best thing, the worst thing and the one change you suggest next.

If they have a plan they love, keep it as it is. Say what you noticed, and change only what they ask for.

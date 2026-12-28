---
name: house-review
description: Look with fresh eyes at a floor plan made with Chat to 3D House Plan and say what is strange about it, such as a fridge that opens into your way, a stove under a window, a blocked view or a cupboard nobody can reach. Use when someone asks whether a layout makes sense, and always before showing a first version or a changed plan.
---

# House review

A plan can pass every check and still be odd. The checks measure what they were told to measure. This page is about noticing the rest.

There is no list of mistakes here on purpose. A list finds the last house's mistakes. What works is to live in the plan for ten minutes and say what bothers you.

## 1. Get the pictures

```sh
python3 -m houseplan review cottage.json
```

This writes a folder `cottage review` with a large plan of each storey, pictures of every room, and `what stands where.md`, which says for each piece what is beside it, which way it opens, how much floor is in front of it, and what each window looks at.

If the person can spare the wait and your tool has helpers, give the folder to one that has not seen the design (`agents/plan-reviewer.md`). Whoever drew the plan sees what they meant to draw.

## 2. Look before you read

Open the plan. Do not run `rooms` yet, because green lines make you stop looking. Cover the names and ask what each room seems to be for.

## 3. Live in it

Walk through these in order, with the plan and the pictures open. Say what your hands and feet do.

1. **Come home** with wet shoes and two bags of shopping. Where do the bags go? Where do you turn? What do you see first?
2. **Cook** for everyone. Open the fridge, with a person standing at the worktop. Take something out and put it down. Drain a hot pan. Open the oven. Who gets past?
3. **Sit** in the best seat. What do you look at? What is behind you? Is the warm place where people sit, or somewhere on the edge?
4. **Go to bed**, two people, one of them later. Which side does each get out of? Where does the light switch hand go? How far to the toilet in the dark?
5. **Clean and repair.** Reach every window you want to open and every cupboard. Get the washing machine out.
6. **Have guests**, then a sick day, then a hot day.

## 4. Ask of each thing why it is there

Take the pieces one at a time and finish the sentence "It stands here because…". A thing that is only there because there was room is worth moving. Look hardest at:

- things that open, and what stands on the side they open to
- things that give heat, water, noise or smell, and what they touch
- anything in front of glass, low or tall, pipes included
- things on the outer edge of a room that people gather around, and things in the middle that nobody uses

`what stands where.md` has the distances. Use them. Do not guess from the picture.

## 5. Say what you found

Now run `python3 -m houseplan rooms cottage.json --all` and add what it finds that you missed.

For each finding, write four short things:

- **What is strange**, with the name of the piece and the room
- **How it bothers someone** on a normal day
- **One or two ways to put it right**
- **What that costs elsewhere**

Put the worst first. Keep it to what matters, usually three to seven. If nothing is strange, say what you tried, so that the person knows it was looked at.

If this is your own first draft, put the clear ones right and look again, before you show it. In a plan the person drew or approved, change nothing. Tell them, and let them choose. They may have a reason.

## 6. Go round again

One pass is not enough. Each change moves something else, so review again after every change that moves a wall, a door or a large piece. Ask the person to look as well, with one open question: "Is anything here strange to you?" They know how they live. You do not.

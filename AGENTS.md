# Working with Chat to 3D House Plan

This folder turns an idea for a house into a study: plan, 3D, room checks, a simulated year, costs and a PDF. People use it by talking to an AI. This page is for that AI, whichever one it is.

## If you have just found this repository

Someone told you about a house, and you came here for help. This is the short way:

1. Copy the repository to where you can run Python (`git clone`, or download the ZIP), and `pip install numpy`. That is all the drawings, checks and lists need.
2. Read `skills/house-study/SKILL.md` and talk with the person before you draw. Ask who will live there and what a normal day is like. Then use `skills/plot-checklist/SKILL.md` for the plot: what may be built, how houses look there, slope, limits, heating. Ask for pictures: a satellite screenshot with its scale bar, photos of the neighbours, a sketch on paper.
3. Make a first version, review it yourself with `skills/house-review/SKILL.md`, and only then show it, as a picture. Expect several rounds, and say so.

**What works where you are.** No Chrome, Edge or Chromium: there are no PDFs, no 3D pictures and no PNGs. `draw` still gives plans as SVG, `review` gives its text, and `view` makes a page the person can open on their own computer. No Radiance: there is no simulated year, so say nothing about heating or overheating in numbers. No commands at all: see the end of the next part. If your files vanish when the chat ends, hand over the house file (`.json`) every time. Everything can be made again from it.

**If you can generate images**, run `pictures` and use its prompts. The picture fixes the design and you only make it look real. Compare the result with the original window by window, and call it an artist's impression. Never take a size or a number from it.

## Who does what

**Code does the numbers.** Areas, distances, heat, light, power, rain and cost come from commands, are repeatable, and are written with how they are known.

**You do the taste and the talk.** You ask the questions, propose layouts, draw the 3D surroundings and design the book. The skills below are plain Markdown. Read the one that fits and follow it, even if your tool has no notion of skills.

Never work a number out in your head when a command can give it. Never let a command decide what is beautiful or right for someone.

## Which skill

| The person wants | Read |
|---|---|
| A first idea, or the whole way from idea to study | `skills/house-study/SKILL.md` |
| A better plan, or an opinion on one | `skills/house-layout/SKILL.md` |
| To know if a plan makes sense, or anything is strange in it. Also **always before you show a plan** | `skills/house-review/SKILL.md` |
| To start, has a plot or is looking for one, or asks what to find out first | `skills/plot-checklist/SKILL.md` |
| Neighbours, trees and shade from a satellite picture or photos | `skills/house-surroundings/SKILL.md` |
| To redesign or draw a house that stands already, or has recordings from a phone with LiDAR | `skills/house-scan/SKILL.md` |
| A 3D model with a garden, terrace, timber and stone | `skills/house-3d/SKILL.md` |
| A beautiful PDF made for them, beyond the automatic one | `skills/house-book/SKILL.md` |
| Rules for their country or town | `skills/local-rules/SKILL.md` |
| Prices for their region | `skills/local-prices/SKILL.md` |

## Commands

Run them from this folder. They need Python 3.10 or newer and NumPy. PDFs and pictures need Chrome, Edge or Chromium. A simulated year needs Radiance (`pip install pyradiance`) and a weather file.

| Command | Gives |
|---|---|
| `python3 -m houseplan new cottage.json` | A first furnished house to change |
| `… edit cottage.json` | The editor in the browser |
| `… check cottage.json`, `… rooms cottage.json` | Mistakes in the file, and how each room works |
| `… review cottage.json` | Large plans, room pictures and plain facts, for judging a plan with fresh eyes |
| `… checklist cottage.json` | What to know about the plot, what is known, and whom to ask. Works before there is a house |
| `… around cottage.json --template` | Neighbours and trees from a picture from above |
| `… scan cottage.json --template FOLDER` | Measured rooms from recordings of a phone with LiDAR. Needs `pip install opencv-python-headless scipy` |
| `… draw cottage.json` | Drawings as SVG, plans as DXF, the house as IFC and OBJ, and lists of windows, rooms and areas as CSV |
| `… place cottage.json` | Plot, local rules, units, weather |
| `… run cottage.json` | A simulated year of light and heat |
| `… systems cottage.json --template` | A file for people, heating, panels, rain and energy prices |
| `… cost cottage.json --template` | A price file to fill in |
| `… facts cottage.json` | Every number in one file, each with how it is known |
| `… pictures cottage.json` | The 3D views as pictures, and a prompt for an image generator beside them |
| `… view cottage.json` | A 3D page to open |
| `… book cottage.json` | The automatic PDF study |
| `… print book.html --facts "cottage facts.json"` | A hand-made page, filled in, checked and printed |
| `… share cottage.json` | A copy without the exact place |

`HOUSE-FILE.md` describes every field of the house file and the files beside it.

If you cannot run commands here, say so. You can still talk through the brief, write the house file, the sketch and the book as text, and give the person the commands to run. Do not invent what a command would have said.

## Rules that always hold

1. **Ask before anything leaves the computer**: downloads, web searches about the person's project, publishing. Never send coordinates, an address, a plot number or a name anywhere.
2. **Every number has a source.** It is a fact from `facts`, or it names where it came from. If nobody knows it yet, write that it is unknown.
3. **Keep firm and rough apart.** Each fact says whether it was measured, simulated, calculated, assumed, given or looked up. Pass that on in plain words.
4. **The person decides.** Do not change a layout just to turn a check green. Say what a change improves and what it costs elsewhere.
5. **Look at what you made.** Open the plan, the pictures and every page as an image before you hand them over. If you cannot see images, say that nobody has looked yet.
6. **Results must match the house.** After a change run `status`, and run the year again before quoting heat, light or summer figures.
7. **It is a concept study.** No structure, fire safety, moisture, soil or permits. Name the professional who answers the next question.
8. **Say it simply.** Short sentences, everyday words, metres or feet as the person prefers.

## Working on the library itself

Run the tests with `python3 tools/test_all.py`. The files named in `PHYSICS` in `houseplan/__main__.py` decide the simulated results, so a change there makes earlier results out of date on purpose. Run `python3 tools/check_private.py` before every push. Examples hold invented houses and an invented climate only.

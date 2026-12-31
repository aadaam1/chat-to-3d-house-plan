# Chat to 3D House Plan

**Talk to an AI about the house you want. Get floor plans, a 3D model, a year of sun and heat, and a study you can take to an architect.**

![The demo house turns while its roof lifts off and the walls are cut down to the window sills](docs/cut-away.gif)

Chat to 3D House Plan is a free library that an AI assistant such as Claude or ChatGPT can use to design a house with you. You can also use it by hand, in your browser. One file describes the house, and everything else is made from it, so the plan, the 3D model and the numbers always show the same house. The house can be a new idea, or [one that stands already, scanned with your phone](#scan-a-house-that-stands-already).

It is for ideas and comparison, before you pay anyone. It does not replace an architect, an engineer or an energy assessor.

## Start in a chat

Paste this into an assistant that can read files and run Python, and change the last lines:

```text
Help me design a house with https://github.com/aadaam1/chat-to-3d-house-plan
Get the repository, read AGENTS.md first, and follow it.

We are two adults and two children. One of us works from home.
The plot is flat, about 30 by 45 m, with the street to the north.
We want about 120 m², one storey, a big kitchen table and a wood stove.
```

If your assistant cannot fetch the repository, [download it as a ZIP](https://github.com/aadaam1/chat-to-3d-house-plan/archive/refs/heads/main.zip) and attach it. In Claude Code, Codex, Gemini or Copilot, open the folder and just say what you want.

**A good brief is worth more than anything else you do.** Say who lives there, how a normal day goes, what you love and what you cannot stand. If you have them, add a satellite picture of the plot with its scale bar, photos of the neighbours' houses and a sketch on paper. Then expect a few rounds. The first version is there to disagree with.

## What you get

- **Plans that show how you would live there**, with furniture, doors that swing, and the ways people walk
- **A second look for anything strange**: how the fridge opens, what stands in front of a window, whether you can reach everything
- **A 3D model** you can turn, cut open and stand inside, with the sun of any month and hour
- **A checklist for the plot**, before anything is drawn: what may be built, how houses look there, slope, limits, energy rules, heating, connections and builders nearby
- **Your surroundings**, traced from a satellite picture, with the sun your neighbours take
- **[A plan of a house that stands already](#scan-a-house-that-stands-already)**, with its stairs, measured from a walk through it with an iPhone or iPad that has LiDAR
- **A check of every room**: space to cook, to pull out a chair, to get out of the bath, to walk past the bed
- **A simulated year**: which rooms are dark, how each fares by the European daylight standard, which get too hot, what insulation or brick would change
- **Local rules beside your sizes**, if you say where the plot is
- **A cost range**, from prices you look up for your own region
- **First sums for running it**: heat on the coldest day, fresh air for each room, power from the roof, a rain tank and sun in the garden
- **A drawing set an architect can read**, and files for their programs: IFC for BIM, DXF for CAD, OBJ for 3D, CSV for spreadsheets
- **A PDF study** on A3, and pictures with prompts for an image generator

![Six views of the demo house: outside, living room, kitchen, bedroom, from above without the roof, and the living room in the evening](docs/inside.jpg)

## Start by hand

You need Python 3.10 or newer. Download this folder, open a terminal in it, and run:

```sh
pip install numpy
python3 -m houseplan new cottage.json
python3 -m houseplan edit cottage.json
```

`new` gives you a furnished house to change. Add `--storeys 2`, `--shape L`, `--length 12`, `--climate cold` or `--latitude 60` to begin closer to your idea. `edit` opens it in your browser. Everything stays on your computer.

![The stove is dragged in front of a window, and the room check says at once that it blocks light and leaves no room to load it](docs/editor.gif)

Drag walls, windows and furniture on the plan. The 3D view follows, and each room says what works and what does not. **Furnish it** fills an empty room, and **Make the PDF** prints the study with Chrome, Edge or Chromium.

## Before the first sketch

What you know about the plot on the first day shapes the house. What turns up in the fifth round means drawing it again. So there is a list, and it works before there is any house:

```sh
python3 -m houseplan checklist cottage.json
python3 -m houseplan checklist cottage.json --print
```

![The printed checklist of the demo plot, with answers, what they mean for the house, and lines to write on](docs/checklist.jpg)

Your assistant asks you only what you alone can know. It looks up the rest: what may be built, whether there is a design guide, how the older houses nearby stand and which roofs they have, limits on the land, energy rules, builders. A few points only the municipality can answer, and the printed page is for that visit. Each answer is kept with its source and with **what it means for the house**.

Building offices use words an English search will not find, so [one page](skills/plot-checklist/references/where-to-look.md) lists the right ones for Austria, Czechia, England, France, Germany, Hungary, Poland and Slovakia. More countries are welcome.

If the ground slopes, say so in a sentence (`place cottage.json --falls "2 over 30 towards south-west"`) or let your assistant read the contours off a map. You learn how much falls away under the house and what that usually asks for. The drawings still show level ground.

## Does the layout work?

Two different questions, and both matter.

**Is there room?** That is measured. The kitchen needs standing room, worktop and a short round between fridge, sink and hob. A bed needs a side to get out of, a wardrobe and a reasonable way to the toilet at night. Things that are tight or do not work say by how much.

![The editor with the walking paths on the plan, the living room in 3D and its checks](docs/editor.jpg)

![A page of the study with the walking paths drawn on the plan](docs/walking.jpg)

The walking paths start at the front door and go round the furniture. A gap under 0.80 m is marked in red with its width. These are rules of thumb, not building regulations. A good house can break some of them on purpose.

**Does it make sense?** No rule can say that. A plan can pass every check and still have the stove in the one place where nobody sits. So the library makes the material for a fresh look, and a skill tells the assistant how to live in the plan for ten minutes before it shows you anything:

```sh
python3 -m houseplan review cottage.json
```

You get a large plan, a picture of every room, and a plain list of what stands beside what, which way each thing opens and what every window looks at. Read it yourself as well. You know how you live.

![A page of the study about the living room, with two pictures, the room cut out of the plan and what works in it](docs/rooms.jpg)

## Scan a house that stands already

![An invented house appears as points while a phone walks through it. The path is put right, the two floors slide into one house, walls and stairs are measured, and the 3D model takes their place](docs/scan.gif)

You want to change a house, and nobody has a plan of it. **Walk through it with your phone, and you get one**: rooms, heights, windows, doors and stairs, in the same house file as everything else here. Move a wall in the editor, look at it in 3D, simulate its year.

You need an iPhone Pro or iPad Pro with LiDAR and the free app [Stray Scanner](https://apps.apple.com/us/app/stray-scanner/id1557051662). [How to record](skills/house-scan/references/recording.md) takes two minutes to read and decides how good the plan gets. Then ask your assistant to measure the recordings, or start by hand:

```sh
pip install opencv-python-headless scipy
python3 -m houseplan scan cottage.json --template "folder with the recordings"
python3 -m houseplan scan cottage.json
```

1. **The path is put right.** A phone loses its way a little with every step, so a wall that is seen twice lands in two places. The library finds the places you passed more than once and bends the path until they agree. In the invented house above they lay 17 cm apart, and 0.7 cm afterwards.
2. **Floors and recordings become one house.** Pictures of the same place join them. If there are none, the shape of the walls and floors decides. When that is not sure, it stops and says so.
3. **Stairs are found and their steps counted**, where you walked from one floor to the next.
4. **Your assistant draws the rooms roughly, and the code measures them.** It looks at the pictures and tells a wall from a cupboard. `--measure` puts the rooms on what was seen, and `--house` writes the house file. Every size says how it is known, and sides that nobody saw are named.

It is good enough to plan a redesign. Check a few sizes with a laser, and never order a kitchen from it. The library keeps the recordings on your computer. They show the inside of your home, and an online assistant receives the pictures it looks at.

## What stands around it

![A satellite picture, the same picture with traced outlines and heights, and the buildings in 3D around the new house](docs/surroundings.gif)

A tall neighbour can decide where the terrace goes. Give your assistant a satellite picture with its scale bar, and photos of the buildings nearby. It marks the corners, and the library works out the rest: sizes from the scale, heights from the length of a shadow and the date, from something of known size in a photo, or from the number of storeys.

```sh
python3 -m houseplan around cottage.json --template
python3 -m houseplan around cottage.json --check
```

Every height comes with a range. You see how many hours of sun each neighbour takes from each room, and which one building is worth measuring properly. The outlines are drawn back over your picture, so that you can see whether they fit. The pictures stay on your computer.

![A page of the study with the house on its plot, the neighbours with their heights, and the sun they take](docs/site.jpg)

On the invented picture above, the four estimates came within 0.2 m of the true heights. A real picture, taken at an angle and on uneven ground, will do worse.

## How the work is split

**Code does the numbers**, the same way every time, and says how each one is known. **Skills guide the assistant** through what needs taste. They are plain Markdown, so any model can follow them. [AGENTS.md](AGENTS.md) is where it starts.

| Skill | What it does with you |
|---|---|
| `house-study` | Goes from the first idea to a finished study |
| `plot-checklist` | Finds out what matters about the plot before anything is drawn, and whom to ask |
| `house-layout` | Designs and improves floor plans |
| `house-review` | Lives in the plan for ten minutes and says what is strange |
| `house-scan` | Turns phone recordings of a house that stands already into a measured plan |
| `house-surroundings` | Reads satellite pictures and photos of the neighbourhood |
| `house-3d` | Draws the terrace, garden and details by hand, and takes the pictures |
| `house-book` | Designs a printed book for your house, with every number checked |
| `local-rules` | Finds the building rules for your place, with sources |
| `local-prices` | Finds prices for your region, with sources and dates |

![Pages of the example book: cover, study, plan, kitchen, terrace and a chart of power from the roof](docs/book.jpg)

This [example book](examples/corner-house%20book.pdf) about an invented house was made by an assistant with `house-3d` and `house-book`. Its garden is [a small script](examples/corner-house%20sketch.js), its pages are [one HTML file](examples/corner-house%20book.html), and its numbers come from the library. The [automatic study](examples/corner-house%20study.pdf) of the same house takes one command.

In Claude Code you can load the skills for any project with `claude --plugin-dir path/to/this/folder`.

## Your plot and your rules

Homes are built for a place, so a study can know about it. All of this is optional.

```sh
python3 -m houseplan place cottage.json --country Austria --plot 30x45
python3 -m houseplan place cottage.json --at "47.1, 14.2" --corners "47.1001, 14.2001; 47.1001, 14.2005; 47.0997, 14.2005; 47.0997, 14.2001"
python3 -m houseplan place cottage.json --skip
```

The country chooses a starting set of rules, the currency and the units. Sizes in the plan are then compared with those rules: ceiling heights, room areas, windows, doors, stairs, bedroom escape windows, distances to the boundary and, once you add them, the U-values of your energy rules. Each rule names its source and section, and has a comfortable size beside it. `--skip` leaves all of it out and stops the questions.

Included are Czechia, Austria, Bavaria, Saxony, Poland, England, France, common European starting values and the model code most of the United States builds on. Rules differ by town and change often, so treat these as a start. For anywhere else, the `local-rules` skill looks for the official text with you, or takes the document you give it.

This compares sizes. It does not say whether a plan is allowed. Your building office does.

## A year of weather

![A March day around the demo house, from sunrise to dusk](docs/sun.gif)

This part traces light with [Radiance](https://www.radiance-online.org).

```sh
pip install pyradiance
python3 -m houseplan run examples/corner-house.json
```

Then open `examples/corner-house results/index.html`. The demo uses an invented climate. For your own house, `place cottage.json --get-weather` fetches a typical year from [PVGIS](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en), a service of the European Commission. It sends your position rounded to a tenth of a degree and nothing else. You can also set `weather` in the house file to an EPW file of your own. [Climate.OneBuilding](https://climate.onebuilding.org) has free ones for most of the world. If Radiance is already installed, put it on `PATH` or set `RADIANCE` to the folder that holds its `bin` and `lib`.

## What might it cost?

```sh
python3 -m houseplan cost cottage.json --template
```

This writes a price file with every item the house needs and no prices. Fill in a low and a high value with a source and a date, and run `cost cottage.json`. One published price per m² for a whole house is enough for a first range. The region and currency come from the place, or from `--region` and `--currency`. No prices ship with this library, because they differ by place and go out of date. The prices of the demo house are invented.

The `local-prices` skill has your assistant look prices up and write down where each one came from.

## What does it take to run?

```sh
python3 -m houseplan systems cottage.json --template
```

This starts a small file for the people, the heating, solar panels, rain and energy prices. Leave open what you do not know. The study then shows heat for each room on the coldest day, fresh air in and out, power made and bought month by month, the size of a rain tank, and hours of sun on the terrace. What the library had to assume is marked as assumed. An installer or engineer sizes the real thing.

## Pictures that look real

```sh
python3 -m houseplan pictures cottage.json
```

This saves the 3D views, and beside them a prompt for each one, for ChatGPT or any other image generator that takes a picture as a start. The picture fixes the design, and the prompt says what must stay and what the room is made of. Compare the result with the original, because generators like to move windows. Call it an artist's impression, and never read a size from it. An online generator receives your picture, so decide first whether you want that.

## Pages of your own

```sh
python3 -m houseplan facts cottage.json
python3 -m houseplan pictures cottage.json
python3 -m houseplan print "cottage book.html" --facts "cottage facts.json"
```

`facts` writes every number to one file, each with how it is known. A page names a fact in place of typing it: `<b data-fact="heating.year"></b>`. `print` fills the numbers in, so they follow the house when it changes. It also points out numbers nobody can trace, missing pictures, and text that runs off the page, overlaps or is too small. The checks cannot tell whether the words are true or the page is good, so read it yourself.

## Handing it to a professional

![Four pages of the study: the numbered plan, the four sides with shadows, two sections and the list of windows and doors](docs/drawings.jpg)

```sh
python3 -m houseplan draw cottage.json
```

| File | For | Holds |
|---|---|---|
| `house.ifc` | Revit, ArchiCAD, BlenderBIM, FreeCAD and other BIM programs | IFC 4: walls with their layers, openings with numbered windows and doors, floors, roofs, rooms with areas, U-values, north |
| `plan.dxf` | CAD programs | One storey each: walls, layers, sizes, numbers, section lines and furniture, each on a layer of its own |
| `*.svg` | Print and page design | Plans, all sides and sections at true scale |
| `windows and doors.csv`, `rooms.csv`, `areas.csv` | Spreadsheets | The lists behind the study |
| `house.obj` | 3D programs | Surfaces and colours |

Windows and doors keep the same number, such as W3, in every drawing, list and file. Parts of the IFC keep their identity when you export again, so a program can show what changed. The IFC leaves out where the house stands, and says nothing about structure, because nobody has sized it.

## Commands

| Command | What it does |
|---|---|
| `new house.json` | Writes a first house to change from |
| `edit house.json` | Opens the editor in your browser |
| `checklist house.json` | Lists what to know about the plot, what is known and whom to ask. `--template` starts the file, `--print` makes a page to take along |
| `place house.json` | Sets the plot, local rules, units and weather, and compares the plan with the rules |
| `check house.json` | Checks the file, names the first mistake, and prints areas and U-values |
| `rooms house.json` | Checks every room and the ways through the house. `--all` also shows what works |
| `review house.json` | Large plans, room pictures and plain facts, for judging a plan with fresh eyes |
| `around house.json` | Puts neighbours and trees around the house from a traced picture. `--template` starts the file, `--check` changes nothing |
| `scan house.json` | Measures a house that stands already. `--template` starts the file, `--check` looks at the recordings, `--measure` puts the rooms on what was measured, `--house` writes the house file |
| `furnish house.json` | Fills empty rooms. `--fresh` starts over, `--room` does one |
| `cost house.json` | Estimates the cost from your price file |
| `run house.json` | Simulates a year. `--quick` is for drafts |
| `status house.json` | Says whether the results still match the house |
| `compare "old results" "new results"` | Shows what changed between two runs |
| `systems house.json` | Starts or checks the file for people, heating, panels, rain and energy prices |
| `facts house.json` | Writes every number to one file. `--find "word"` looks for one |
| `pictures house.json` | Saves the 3D views as pictures, at the month and hour you choose, with prompts for an image generator |
| `print page.html --facts facts.json` | Fills in, checks and prints a page made by hand |
| `draw house.json` | Saves the drawings as SVG, plans as DXF, the house as IFC and OBJ, and lists of windows and doors, rooms and areas as CSV |
| `view house.json` | Makes one web page with the plan and the 3D model |
| `book house.json` | Makes the PDF study |
| `share house.json` | Makes a copy to pass on, without the exact place, the notes and the weather file name |

[The house file](HOUSE-FILE.md) explains every field.

## Before you share your house

A house file holds the place it stands in. `share` rounds the position to a whole degree, turns the plan to the nearest 5 degrees, leaves out notes, renames the neighbours and lists every name a reader will see. The 3D page and the PDF never hold coordinates. If you gave a plot, the PDF shows its shape, and the region is named beside prices and rules. The place is kept in its own file, `cottage local.json`, which `share` leaves out together with the systems file, the sketch and the pictures of the surroundings. For a study without it, make the PDF from the shared copy.

If you work on this library itself, run `python3 tools/check_private.py` before you push. It looks for addresses, keys, exact positions and your own list of private words.

## How it works

**Geometry.** Rooms, walls, openings and roofs come from the house file. The library works out which rooms each wall and window touches, which way it faces, and the areas and volume that lose heat. Before tracing, it covers every window and checks that no light gets in.

**Daylight.** [Radiance](https://www.radiance-online.org) traces how each measuring point responds to 145 patches of sky, with five bounces. It does so twice, and the gap between the two shows how firm each result is. Each hour of the weather file then gives a Perez sky. Direct sun is traced separately for every hour, past frames, overhangs, neighbours and trees.

**Sun through glass.** Each pane is sampled at 20 points for direct sun, sky and light reflected from the ground. Fresnel's equations set how much passes at each angle.

**Materials.** Walls, roofs, floors and doors are lists of layers. Heat loss and stored heat both follow from them, so a brick wall and a timber wall with the same U-value behave differently. Ready-made constructions fit their insulation to the U-value you ask for.

**Daylight standard.** Living rooms, kitchens, bedrooms and studies also get a level after EN 17037: at least 300 lx over half of the room and 100 lx over nearly all of it, through half of the 4,380 hours with the brightest sky. It is a guide. A certificate needs the exact grid and margins of the standard.

**Pictures.** The 3D view adds up many passes, each with the sun, the sky and the windows lit from a slightly different place. That gives soft shadows and rooms that grow darker away from the window. It is made to look right, and it is not the daylight result. Slow computers show a single pass.

**Heat.** Every room has its own air and surface temperatures. Heat moves through each layer, between rooms through walls and open doors, and into the ground. It is solved every 15 minutes and checked for energy in against energy out.

**Air.** Windows open when a room gets warm and it is cooler outside. Their size, height and direction set how much air passes, from wind across the room, warm air rising, and gusts at a single window. The report also shows the year with every window shut.

**Coldest day, power and rain.** These are first sums, not simulations. Heat for the coldest day uses the losses of each room at the outdoor temperature that only 35 hours of the year fall below. Power from the roof follows sun and sky for each hour, less what the house, its outbuildings and its trees shade, and is matched with the use of the same hour. The one figure compared so far with PVGIS, the European Commission's solar tool, came within 2% for the same sunshine. The rain tank is followed day by day with uneven showers and dry spells.

**Hot summers.** The year is run again 3°C warmer from June to August, or December to February in the south.

**Rooms and paths.** The floor is a grid of 5 cm squares. Furniture, walls and stairs block it, and the distance to the nearest obstacle shows how wide each way is. Paths prefer open floor to squeezing past corners.

One geometry feeds the drawings, the 3D model and the simulation, so they always show the same house.

## How far to trust it

The heat model was put through 15 cases of BESTEST, the test in ANSI/ASHRAE Standard 140 that energy programs are compared on. **54 of 59 results fall inside the range of the reference programs.** The other five are peak cooling loads less than 1% below the range. The ranges are those tabulated by Lawrence Berkeley National Laboratory for the 2001 edition. This is a comparison, not a certification, and it does not test daylight, ground, doors or windows that open.

```sh
python3 benchmarks/bestest.py path/to/drycold.epw
```

The weather file comes with [EnergyPlus](https://github.com/NREL/EnergyPlus/tree/develop/weather).

The built-in materials and ready-made walls are typical values, not a maker's. Room checks come from common design practice and were not tested against any standard. Costs are as good as the prices you put in.

Scans were tested on an invented house, where every size is known: walls came out within 1 cm, doors and windows within 3 cm and stairs within 5 cm. On one real house, floors joined by their shape lay up to 8 cm from a version joined by hand. A real phone adds errors that this does not show, so only a laser tells you how true your own plan is.

## Known limits

- The editor moves walls that run straight along the plan. Angled ones can be written in the file.
- Local rules cover sizes only. Fire safety, energy rules and most zoning are not compared.
- Scans give rooms, heights, doors, windows and straight stairs with landings. Steps that turn become plain boards. Roofs, sloping ceilings and outside wall thickness are still drawn by hand.
- Basements are refused with a message. A scan writes a cellar, with its stairs, to a file of its own on the same axes. Floors up to 1 m below the ground work.
- The editor takes measurements in metres, even when it shows feet.
- The PDF is A3, with metric scales.
- The IFC draws each floor inside its walls and furniture as plain boxes. Which side a window or door is hinged on is not in the house file, so it is not in the IFC either.
- Starters are bars and L-shapes. Two storeys only as a bar.
- The estimate does not know the ground, access to the site or how much you build yourself.
- Air in a room is evenly mixed. Under a high ceiling it is warmer at the top than the result says.
- People open windows less neatly than the model. Read the rows with windows open and shut as two ends of a range.
- Wind across a room is counted, but not from one room to the next through open doors.
- Junctions are a flat allowance per m². In a well insulated house that can decide a quarter of the heating.
- Outside walls are treated as unshaded. Window sun does allow for shade.
- Skylights are not covered, only openings in walls and light tubes.
- The hot summer is a shifted year, not a recorded heatwave.
- Humidity, moisture in walls and glare are not covered.
- Trees are spheres that block only direct sun.
- Neighbours traced from a picture are estimates on flat ground. Hills are not covered.

[What comes next](ROADMAP.md) lists the gaps that are planned.

## Tests

```sh
python3 tools/test_all.py
```

The tests cover areas and heat flow against hand calculation, the IFC and DXF files, the sun against almanac times, random edits, furniture that never overlaps, paths that never cross it, neighbours traced from a picture whose true heights are known, the editor's protection against other web pages, local rules, and that shared copies hold no coordinates. They run several at a time and take about two minutes.

## Take part

You do not have to write code. The most useful things are houses that went wrong: a layout that passed every check and was still strange, a rule that is out of date in your country, a drawing your architect could not read. [CONTRIBUTING.md](CONTRIBUTING.md) says how, and [ROADMAP.md](ROADMAP.md) lists what is missing.

## Licence

[MIT](LICENSE). The page includes [three.js](https://threejs.org), also MIT. Radiance has its own licence and is installed separately. Weather files belong to whoever publishes them, so check before you pass one on.

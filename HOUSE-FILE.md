# The house file

One JSON file describes the house. Metres, degrees Celsius and watts throughout. **X runs east and Y runs north on the plan, Z is up.** Turn the whole house with `site.bearing`, never by redrawing it.

A key that is not listed here is an error, so typing mistakes show up. [corner-house.json](examples/corner-house.json) uses most of what follows.

## Top level

| Key | Meaning |
|---|---|
| `format` | Always `2` |
| `name`, `notes` | Title of the report, free text |
| `site` | Place, weather and direction |
| `day` | Hours when daylight counts, `[8, 18]` unless given. Standard time, no summer time |
| `rooms`, `walls`, `surfaces`, `boxes` | The building |
| `trees`, `light_tubes`, `work_areas` | Shade, tubular rooflights, extra places to measure light |
| `insulation`, `constructions`, `materials` | What walls, roof, floor and doors are made of |
| `glazing`, `reflectance` | Glass, and how light the surfaces are |
| `heat`, `screens`, `trials` | Heating and air, shading trials, material trials |
| `views`, `sections`, `colours` | Your own camera positions, cuts and colours |

Only `rooms`, `walls`, a roof and `site` are needed for a first run. Everything about materials and heating has a default.

## site

`latitude` and `longitude` in degrees, south and west negative. `weather` is an EPW file, or a zip holding one, relative to the house file. The time zone comes from it. `bearing` is the compass direction the plan's Y axis points to: `0` for north, `90` for east. Optional: `elevation`, `ground_level` (0), `ground_reflectance` (0.2), and `wind` (0.6), the share of the weather station's wind that reaches the house.

## rooms

| Key | Default | Meaning |
|---|---|---|
| `id`, `outline` | | Name, and inside corners as `[[x, y], …]` |
| `height` or `open_to_roof` | | A flat ceiling height, or `true` when the room runs up to the roof |
| `floor` | 0 | Floor level. Stack rooms for upper floors |
| `heated`, `cooled` | true | Set `heated` to false for a garage, workshop or sun room. It still gets its own temperature |
| `heat_to` | | A temperature for this room in place of the one for the house |
| `zone` | | Rooms with the same name share one volume of air. Rooms that meet along 2 m or more with no wall between do so by themselves |
| `floor_construction`, `roof_construction` | | Names of constructions for this room only |
| `finish` | from the use | `wood`, `tiles` or `stone` on the floor. Bathrooms get tiles by themselves |
| `goal_lx` | 300 | Light level wanted |
| `grid` | true | Measure light here. `grid_height` 0.85, `margin` 0.32, `spacing` 0.4 |

## walls

A wall runs along its **centreline** from `from` to `to`. `top` is a height, a list of `[along, height]`, or `"roof"` to follow the roof above. Optional: `base` (0), `material` for its colour (plaster), `construction` for its layers, and `party`, true for a wall shared with a heated neighbour.

**openings** sit in the wall that holds them. Distances are measured along the wall from `from`.

| Key | Default | Meaning |
|---|---|---|
| `kind` | window | `window`, `door` (solid, treated as closed) or `open` |
| `at`, `width`, `sill`, `head` | | Centre along the wall, then size |
| `outline` | | Instead of those four, any convex shape as `[[along, height], …]` |
| `glazing` | clear | Name of a glazing |
| `panes` or `mullions` | 1 | Equal panes, or bar positions from the left of the opening |
| `opens` | see below | Share of the opening that air can pass, from 0 to 1 |
| `frame`, `mullion`, `frame_depth` | 0.09, 0.132, 0.078 | Frame edge, bar width, frame depth |

Unless `opens` says otherwise, an outside window counts as tilted (0.1), an outside door as shut, a door between rooms as open half the time (0.5), and a door to an unheated room as shut. Use `0` for fixed glass, about `0.45` for a sliding door and `0.9` for a side-hung window.

## surfaces, boxes, trees, light_tubes, work_areas

- **surfaces**: flat shapes with three or more `points` `[x, y, z]`. Mark roofs with `"roof": true`. Give the underside.
- **boxes**: `min` and `max` corners. Furniture, posts, outbuildings. See below for furniture. A plain block of material `building` is read as a neighbour.
- **trees**: `centre`, `radius`, `leaf_months`, and the share of sun that passes `in_leaf` (0.15) and `bare` (0.75).
- **neighbours**: buildings around the plot. `outline` as `[x, y]` corners and `height` above their ground. Optional: `eaves` for a gable roof along the longer side (four corners), `base` (the ground level), `low` and `high` for how sure the height is, and `how` it is known. They throw shade in every calculation and stand in the 3D model. One right beside the camera is left out of that picture, and its shadow stays. `around` can write them from a picture, see below.
- **light_tubes**: `centre` just below the ceiling, `diameter`, `efficiency`.
- **work_areas**: `rect` as `[west, south, east, north]` with `height` and `goal_lx`. `skip` leaves out rectangles.

## Furniture

A box with a `kind` is drawn as that piece in the plan and in 3D, and the room checks know what it is for. `faces` is the side its front is on: `north`, `east`, `south` or `west`. Without it, the back goes to the nearest wall. A box without a kind stays a plain block and only counts as an obstacle.

```json
{"id": "Sofa", "kind": "sofa", "min": [0, 1, 0], "max": [0.9, 3.1, 0.8], "faces": "east"}
```

| For | Kinds |
|---|---|
| Cooking and eating | `kitchen` (worktop with sink and hob), `wall units`, `island`, `fridge`, `table`, `round table` |
| Living | `sofa`, `armchair`, `coffee table`, `tv`, `shelves`, `stove`, `rug`, `lamp`, `plant` |
| Sleeping and working | `bed`, `bedside table`, `cupboard`, `desk` |
| Washing | `bath`, `shower`, `toilet`, `basin`, `washer`, `tank` |
| Halls | `coats`, `bench`, `stairs` |

A bed 1.3 m wide or more sleeps two. Stairs begin at the side they face, rise away from it and open the floor above. `steps` says how many times they go up, when it was counted: the last one is the floor or landing they reach. For a stair that turns, give each flight its own box, and the landing a plain box no thicker than 0.3 m that touches both. The floor above then stays open over all of them.

A `fridge` can have `hinge`, `left` or `right`, and a `kitchen` can have `sink`, `left` or `right`, both as seen by someone standing in front. Without them the fridge opens away from the worktop, and the sink takes the end by a window, so that the hob has a wall behind it.

A room is checked for what stands in it and for its name, so call a bathroom a bathroom.

## Views, sections and colours

- **views**: `name`, `eye` and `target` as `[x, y, z]`, `angle` (60), and `roof`, false to look in from above. Without any, the library picks its own.
- **sections**: `across` as `x` or `y`, `at` as the position on that axis, and `look`, 1 or -1, for the direction.
- **colours**: a colour such as `"#8a5a3c"` for any material.

## What it is made of

The quick way is one word. `"insulation"` is `"basic"`, `"good"` (the default) or `"passive"`, or your own U-values such as `{"wall": 0.2, "roof": 0.12, "floor": 0.2}`.

**constructions** say what each part is built from: `wall`, `roof`, `floor`, `door`, `inner wall` and `inner floor`. Each takes one of these forms:

```json
"constructions": {
  "wall": "straw bale",
  "roof": {"type": "timber roof", "u": 0.10},
  "inner wall": "brick wall",
  "door": {"u": 0.9},
  "gable": {"layers": [["clay_plaster", 0.02], ["brick", 0.3], ["wood_fibre", 0.16], ["lime_render", 0.02]]}
}
```

- A **ready-made** name. Its insulation is made as thick as the U-value needs.
- The same with its own `u`.
- Your own `layers`, from the inside out, as `[material, metres]`. In place of a thickness, `"fit"` reaches the U-value and `"fill"` takes the rest of the drawn wall.
- Only a `u`, for something light.

Add names of your own, like `gable` above, and use them in a wall's `construction` or a room's `floor_construction` or `roof_construction`. `absorptance` (0.6) sets how much sun an outside face takes up. Light render is about 0.3, a dark roof 0.9.

| For | Ready-made |
|---|---|
| Outside walls | `timber frame`, `timber frame, natural`, `solid timber`, `log wall, insulated`, `log wall`, `insulated hollow brick`, `aerated concrete`, `hollow brick and insulation`, `clay block and insulation`, `cavity wall`, `brick and insulation`, `concrete and insulation`, `insulated concrete forms`, `straw bale`, `hempcrete`, `rammed earth and insulation`, `adobe and insulation`, `old brick, insulated outside`, `old brick, insulated inside`, `old stone, insulated inside`, `old brick`, `old stone` |
| Roofs | `timber roof`, `boarded roof`, `solid timber roof`, `roof insulated above rafters`, `green roof`, `loft insulation`, `concrete ceiling` |
| Ground floors | `concrete slab`, `screed on insulation`, `slab on glass gravel`, `earth floor`, `timber floor` |
| Inner walls | `stud wall`, `stud wall, clay boards`, `clay block wall`, `brick wall`, `sand-lime wall`, `solid timber wall`, `adobe wall`, `concrete wall`, `earth wall` |
| Floors between storeys | `timber joists`, `concrete floor` |

**materials** adds or replaces materials as `[conductivity W/mK, density kg/m³, specific heat J/kgK]`. Built in: `adobe`, `aerated_concrete`, `brick`, `cellulose`, `cement_render`, `clay_block`, `clay_board`, `clay_plaster`, `clt`, `cob`, `compressed_earth`, `concrete`, `cork`, `eps`, `fibre_cement`, `foam_glass`, `foam_glass_gravel`, `framed_insulation`, `gravel`, `gypsum_fibre`, `gypsum_plaster`, `hardwood`, `hemp`, `hempcrete`, `hollow_brick`, `insulated_brick`, `lime_render`, `linoleum`, `mineral_wool`, `osb`, `phenolic`, `pir`, `plasterboard`, `plywood`, `rammed_earth`, `sand_lime`, `screed`, `sheep_wool`, `slate`, `soil`, `stone`, `straw`, `tiles`, `wood`, `wood_fibre`, `xps`. `framed_insulation` is insulation with studs through it.

**glazing**: `vt` visible light, `g` sun heat, `u` heat loss, `layers` of glass (from the U-value unless given), `obscured` for frosted glass. Built in: `clear` and `obscured`, both triple glazed, and `double`, `sun control`, `old double` and `single`.

**reflectance**: `plaster`, `ceiling`, `floor`, `wood`, `paving`, `building`.

The built-in values are typical, not a maker's. Replace them once you know your own.

## heat

| Key | Default | Meaning |
|---|---|---|
| `heat_to`, `heat_to_night` | 20, none | Temperature kept, and a lower one for `night` |
| `cool_to`, `cooling_kW` | 25, 0 | Cooling, shared over cooled rooms by floor area |
| `air_changes`, `heat_recovery` | 0.4, 0 | Fresh air per hour, and the share of heat kept |
| `leakage` | 0.05 | Air changes per hour through gaps |
| `open_above` | 24 | Windows open when a room passes this and it is cooler outside |
| `night_air_changes`, `night` | 0, `[22, 7]` | Extra fan air on warm nights |
| `day_W_m2`, `night_W_m2`, `radiant_share` | 3, 1.5, 0.5 | Heat from people and equipment |
| `furniture_Wh_m2K`, `sun_on_furniture` | 20, 0.1 | What furniture stores, and the share of sun it catches |
| `thermal_bridges` | 0.05 | Loss at junctions per m² of envelope. About 0.02 when every junction is designed for it |
| `ground_C` | from the weather | A fixed ground temperature |
| `hot_summer` | 3 | Degrees added in the hot summer case |

**screens** are shading trials reported beside the design. `openings`, `months`, `from_hour`, `to_hour`, and `cut` as the share of sun removed.

**trials** try another build or another setting on the same plan. Each has a `name` and any of `constructions`, `insulation` and `heat`:

```json
"trials": [{"name": "straw walls", "constructions": {"wall": "straw bale"}}]
```

## The price file

`cost --template` writes it. It is found when it is named after the house file, as in `cottage prices.json`, or `prices.json` in the same folder.

| Key | Meaning |
|---|---|
| `region`, `currency`, `tax`, `notes` | What the prices are for |
| `whole_house` | A published price per m² for a finished house |
| `items` | One entry for each part, with `unit`, `covers`, `low`, `high`, `sources` and `notes` |
| `shares` | `site setup`, `design and permits` and `contingency` as `[low, high]` in percent |

`sources` is a list of `{"name": …, "url": …, "date": "2026-05-31"}`. Prices without a source or a date, or older than a year, are pointed out. An entry named `wall` serves every outside wall that has none of its own.

## The systems file

`cottage systems.json`, beside `cottage.json`. Start it with `houseplan systems cottage.json --template`. Leave out or set to `null` what you do not know, and the study uses a rule of thumb and says so.

| Field | Meaning |
|---|---|
| `people` | How many live there. Otherwise counted from the beds |
| `household_kWh` | Power for lights, cooking and appliances in a year, from a bill |
| `hot_water_l` | Hot water for each person and day, in litres |
| `coldest_C` | Outdoor temperature for the coldest day. Otherwise from the weather file |
| `heating` | `kind`: `heat pump`, `electric`, `gas`, `pellets`, `wood`, `oil` or `district`. `efficiency`: heat for each kWh bought. `flow_C`: temperature of the water that heats the rooms |
| `solar` | `kW` of panels, `roofs` they lie on (names from the house file), `losses` in %, `battery_kWh` |
| `rain` | `year_mm`, or twelve `months_mm`. `tank_m3`, `garden_m2` to water, and `person_l`, the water a person uses each day that rain could replace |
| `energy_prices` | For `electricity`, `electricity sold`, `gas`, `pellets`, `wood`, `oil` or `district`: `low` and `high` for one kWh, `source` and `date` |
| `currency` | Three letters for those prices |
| `spots` | Places to count sun hours, such as `{"bench": [4, -3]}`. Terraces are counted already |

## The file about the surroundings

`cottage around.json`, started with `around --template`. It says where things are in a picture from above, in pixels from its top left corner. `around` turns this into `neighbours` and `trees` of the house file. The `house-surroundings` skill says how to read a picture.

| Field | Meaning |
|---|---|
| `picture` | File name of the picture, beside this file. Leave it out to give everything in metres |
| `north` | Degrees clockwise from the top of the picture to north |
| `date` | Day the picture was taken, `YYYY-MM-DD`. Shadows then give heights |
| `scale` | `from` and `to` in pixels, and the `metres` between them |
| `known` | A shadow of something of known height: `from` its top, `to` the tip, and `height` |
| `house` | `at` in the picture is `point` in the house file |
| `plot` | Corners of the plot, if they show |
| `heights` | Heights of the ground read off the map, each with `m` and either `at` for a point or `line` for the points along a contour. They end up as `terrain` in the local file |
| `buildings` | `id`, `corners` in pixels (or `outline` in metres), `roof` as `flat` or `gable`, and clues for the height: `height`, `shadow` as `[[top], [tip]]`, `photo` as `{"top", "px", "metres", "what"}`, `storeys` |
| `trees` | `id`, `at` and `across` in pixels (or `point` and metres), `height`, `evergreen` |
| `written` | What the last run wrote, so that the next one can replace it. Leave it alone |

## The scan file

`cottage scan.json`, started with `scan --template FOLDER`. It says which recordings belong to the house and where its rooms are, roughly. The `house-scan` skill says how to use it. Positions are in metres on the axes of the pictures in `cottage scan`, and sides count from 1, from the first corner to the second.

| Field | Meaning |
|---|---|
| `recordings` | `id` and `folder` of each recording of the Stray Scanner app |
| `meet` | Only when recordings share no picture and do not join by themselves: pairs of pictures from the folder `pictures` that were taken at about the same place, such as `["stairs/000120.jpg", "ground/004500.jpg"]` |
| `levels` | Written by the first run: `id`, `floor`, `ceiling`. Set `cellar` to true for a cellar. `band` as `[from, to]` in height changes what the plan shows dark |
| `rooms` of a level | `id` and rough `corners` in order around the room. `open`: sides without a wall. `near`: sides to look for only within 8 cm. `given`: sides to leave as drawn |
| `openings` of a room | `id`, `side`, `from` and `to` along it, `kind` as `window`, `door` or `open`, `sill` and `head` above the floor of the level |
| `tape` | Sizes taken by hand to compare with: `room`, `m`, and either `from` and `to` as two opposite sides or `what` as `height`. They change nothing |
| `outside_wall` | Thickness of the outside walls. Otherwise 0.4 is drawn and called a guess |
| `site` | `latitude`, `longitude` and `bearing` for the house file |

## The checklist of the plot

`cottage checklist.json`, started with `checklist --template`. It can be there before the house file. `answers` holds one entry for each point. What the other files already say, such as the size of the plot or a price file, counts as known and need not be repeated.

| Field | Meaning |
|---|---|
| `answer` | What is known, in a sentence. Empty while it is open |
| `means` | What it means for the house |
| `kind` | `told`, `law`, `guidance`, `seen` on a map or photo, or `assumed` |
| `source` | `name`, `url` and `date`. A `law` or `guidance` needs one |
| `checked` | The day it was looked up, `YYYY-MM-DD` |
| `who` | Who can answer it: `you` for the person building, `look` to look it up, `office` for the municipality, or `expert`. Without it a point of your own goes to `you`, and the others to whom the list says |
| `title`, `ask`, `when` | Only for a point of your own. `when` is `first`, `layout` or `permit` |

The points are `place`, `size`, `allowed`, `character`, `protected`, `ground`, `around`, `keep`, `arrive`, `feel`, `heating`, `rules`, `energy`, `services`, `rain`, `soil`, `weather`, `builders`, `prices`, `support`, `permit` and `survey`.

## The sketch

`cottage sketch.js` draws a garden and details around the house in the 3D views. It cannot change the house or any number. `skills/house-3d/references/kit.md` describes it. It is a script that runs in your browser, so only use one you wrote or trust. The editor leaves it out of its own window.

## The local file

`cottage local.json` stands beside `cottage.json` and holds what belongs to the place. `place` and the editor write it, and you can edit it by hand. It is optional.

| Field | Meaning |
|---|---|
| `format` | 1 |
| `country`, `region` | Names, in English |
| `units` | `metric` or `us` |
| `based_on` | The starting set of rules, or empty |
| `skipped` | `true` stops the questions about the place |
| `plot` | `{"outline": [[x, y], …]}` in metres, on the same axes as the house |
| `terrain` | Heights of the ground: `{"points": [[x, y, height], …], "how": "from the survey"}`, three or more, in metres on the same axes. The height may count from the sea or from any fixed point |
| `rules` | Rules by name, as below |

```json
"ceiling_living": {
  "value": 2.5,
  "kind": "law",
  "section": "§ 38",
  "notes": "May drop to 2.2 m over half the floor.",
  "source": {"name": "Decree on construction requirements", "url": "https://example.org/decree", "date": "2026-07-01"},
  "checked": "2026-12-25"
}
```

`kind` is `law`, `guidance` or `rule of thumb`. `value` is in metres, square metres, percent or degrees, or `null` when it is not known. A rule written by hand stays when you change the starting set.

| Name | Compares |
|---|---|
| `ceiling_living` | Ceiling height in living rooms and bedrooms, at least, in m |
| `ceiling_attic` | Ceiling height in rooms under a sloping roof, at least, in m |
| `ceiling_other` | Ceiling height in halls and bathrooms, at least, in m |
| `slope_share` | Share of the floor that needs this height under a slope, at least, in % |
| `slope_ignore` | Floor lower than this does not count, at least, in m |
| `room_area` | Floor area of a living room or bedroom, at least, in m² |
| `room_width` | Width of a living room or bedroom, at least, in m |
| `single_bedroom` | Floor area of a bedroom for one, at least, in m² |
| `double_bedroom` | Floor area of a bedroom for two, at least, in m² |
| `window_share` | Window area as a share of the floor, at least, in % |
| `escape_area` | Clear opening of a bedroom escape window, at least, in m² |
| `escape_width` | Clear width of that window, at least, in m |
| `escape_height` | Clear height of that window, at least, in m |
| `escape_sill` | Height of its sill above the floor, at most, in m |
| `entrance_door` | Clear width of the front door, at least, in m |
| `hall_width` | Width of halls, at least, in m |
| `stair_width` | Width of stairs, at least, in m |
| `stair_rise` | Height of one step, at most, in m |
| `stair_going` | Depth of one step, at least, in m |
| `stair_pitch` | Slope of stairs, at most, in ° |
| `boundary` | Distance from walls to the plot boundary, at least, in m |
| `boundary_windows` | Distance from walls with windows or doors to the boundary, at least, in m |
| `boundary_blank` | Distance from walls without openings to the boundary, at least, in m |
| `built_share` | Share of the plot that is built on, at most, in % |
| `top` | Height of the roof above the ground, at most, in m |
| `u_wall`, `u_roof`, `u_floor`, `u_window`, `u_door` | Heat lost through each part of the outside, at most, in W/m²K |

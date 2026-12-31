---
name: house-scan
description: Turn recordings of a house that stands already, made by walking through it with an iPhone or iPad that has LiDAR and the free Stray Scanner app, into measured floor plans and a house file for Chat to 3D House Plan. Use when someone wants to redesign, extend or draw an existing house, asks how to measure one with a phone, or has a folder with rgb.mp4, depth and odometry.csv.
---

# House scan

Someone walks through their house with a phone. You turn that into plans they can change. The code finds the path of the phone, corrects its drift, joins the floors and measures. **You look at the pictures and say what is a wall, what is a cupboard and where a room ends.** Never give a size yourself. You draw roughly, and the code puts each side on the surface it measured.

This is good for a redesign study. It is not a survey. Nothing that is made to size, such as a kitchen or a window, may be ordered from it.

## 1. Before anything

- **These recordings show the inside of a home**: people, papers, photos on the wall. Keep them and everything made from them on this computer. Never upload them, and never put one into an example, a test or an issue.
- It needs two more packages: `pip install opencv-python-headless scipy`. Ask before you install them.
- No recordings yet? Go through [recording.md](references/recording.md) with the person first. It decides how good the plan gets. Ask for **one room and the next one as a test** before they do the whole house.

## 2. Look at the recordings

```sh
python3 -m houseplan scan cottage.json --template "folder with the recordings"
python3 -m houseplan scan cottage.json --check
```

The first writes `cottage scan.json`. Give each recording a name such as `ground`, `stairs`, `attic`. The second says what is wrong with them. Tell the person at once if something should be recorded again, while they are still there.

## 3. Let it work

```sh
python3 -m houseplan scan cottage.json
```

This takes from one minute to a quarter of an hour. Read what it prints and pass it on in plain words:

- **Places seen twice** lay so far apart before, and so far apart after. The second number is counted on places that were kept out of the correction, so it is an honest one. Up to about 3 cm is good. Above 6 cm, say so, and ask for another recording of the worst part.
- **Joined by shape** means that no picture showed the same place in two recordings, so walls and floors were laid over each other instead. Check it: on the plans of two floors, outside walls and the walls of the stairwell should lie at the same x and y. If they do not, do not use it. How far the place moves without a quarter of the surfaces shows whether they are enough. It does not show drift. The walls of both parts are laid parallel, since a small shared view leaves the turn open. The far end of a floor joined this way can still be off by 10 cm against the other floor. Sizes within one floor are not touched by that.
- If some recordings cannot be joined, it stops and says which ones belong together, such as `ground + attic | stairs + cellar`, and why. Then **you can help**: look through `cottage scan/pictures` for a picture from each group taken at about the same place, within two metres, also from the two sides of one door. Write them down and run it again:

```json
"meet": [["stairs/000120.jpg", "ground/004500.jpg"]]
```

- If there is no such place, record the way between the groups again. If that is not possible, make a scan file for each group: each still gives true plans, but nothing says how one floor lies over the other. Do not line them up by eye and call it measured.
- **The phone slid** for some seconds and was put right, or a part was **left out** because nothing ties it to the rest. Look at that place on the plan. If a wall is missing there, ask for another recording of that room.
- The floors and ceilings it found. Compare them with the number of floors the person told you.

## 4. Draw the rooms, roughly

Open the plan of each level in `cottage scan`, **as an image, large, in parts if you can**. Dark lines are at wall height. Light blue is lower: furniture, boxes, people. The green line is the way the phone went. The red grid is in metres.

Write the rooms into `levels` of `cottage scan.json`. Corners within about 15 cm are enough.

```json
{"id": "Kitchen", "corners": [[2.5, 0], [6.5, 0], [6.5, 5], [2.5, 5]]}
```

- Go round each room in order. Side 1 runs from the first corner to the second.
- Follow the **inside faces** of the walls. A wall has two dark lines, one for each room.
- A dark line inside a room that stops in the middle may be a tall cupboard, a door leaf or a pipe. A fan of thin lines is a door that moved.
- `open` lists sides with no wall, such as between a hall and a passage. Give the same line in both rooms.
- `cellar: true` on a level puts it into a house file of its own. The library cannot hold a cellar and a house in one file yet.
- Leave out what you cannot see, and tell the person which rooms are missing.

## 5. Measure, look, correct

```sh
python3 -m houseplan scan cottage.json --measure
```

Open the plan whose name ends in `measured.png` and **every** picture whose name begins with `room`. A room sheet shows each side as seen from inside, with a photo beside it. Grey is wall that was seen. Dark blue is where one looks through: a door, a window. Light blue is where nothing was measured, as with glass. Red is hidden behind something.

Put right what is wrong and run it again:

| You see | Do |
|---|---|
| "Only 11% of it was seen", or a side on the front of shelves | Read the wall behind it off the plan, correct the corners, and name the side in `near`. The code then looks only within 8 cm of your line |
| No trace of the wall at all | Name the side in `given`. It stays where you put it and is shown as not measured. Ask the person to measure it |
| "It came out 2.4° askew" | Look at the plan. If a curtain or a shelf turned it, name the side in `near`. Old walls do slant, so ask when you cannot tell |
| An opening in the picture | Add it to `openings`, with `from` and `to` read from the numbers under that side |
| A closed door, flat with the wall | It does not show as a hole. Take it from the photo, and say it was not measured |

```json
"openings": [{"id": "Kitchen window", "side": 1, "from": 1.4, "to": 2.8, "kind": "window", "sill": 0.9, "head": 2.1}]
```

`kind` is `window`, `door` or `open`. Heights count from the floor of the level. The code moves each edge to where the wall ends. An edge it could not see stays as you gave it, and it says so. What it measures is **the hole in the face of the wall, with the frame in it**. The clear way through a door is some 8 to 10 cm less.

A door between two rooms may be given in both. Then it is measured twice, and the difference tells you something.

**Stairs are found by themselves**, where someone walked from one floor to the next. The measured plan shows them in green, with their steps. Count the steps in the photos or ask the person, because a wrong count means that something went wrong. Steps nobody looked at are filled in from the others, and it says so. Steps that turn become plain boards. If no steps were seen, ask for a recording of the stair with the phone pointed at the steps.

## 6. Ask for a few sizes by laser or tape

This is the only thing that shows how true the plan is. **The ± beside each side only says how well the looks at a wall agree with each other.** A phone can agree with itself and still be off by one or two percent.

Ask for five or six: two long ones on each floor, one room height, and any side the code was unsure about. Write them down as they are and never adjust one to fit:

```json
"tape": [{"room": "Kitchen", "from": 2, "to": 4, "m": 4.02}, {"room": "Kitchen", "what": "height", "m": 2.51}]
```

`--measure` then shows both numbers side by side. If they differ the same way everywhere, tell the person the scan is that much too large or small. Without these sizes, write "measured with a phone, not checked" on everything.

Ask for the thickness of an outside wall too, at a window or door, and put it in `outside_wall`.

## 7. Write the house file

```sh
python3 -m houseplan scan cottage.json --house
```

It writes `cottage.json`, and `cottage cellar.json` for cellars. It never replaces a file that is there unless you add `--fresh`, and then keeps a copy. From here everything else works: `check`, `draw`, `view`, `review`, and the other skills for the redesign.

Tell the person what it does **not** hold, because the file itself looks complete:

- The roof is a flat lid. Sloping ceilings are named, and the roof has to be drawn by hand.
- Beams, chimneys, rails and furniture are not in it. Add a chimney as a box where the plan shows it.
- A cellar and its stairs are in the cellar file. Both files use the same axes, so one lies under the other. The ground floor has no opening for the cellar stairs yet.
- Outside walls have a guessed thickness until someone measures one.
- What walls are made of is unknown. Ask, and never assume that a wall can come out. That is a question for a structural engineer.
- `site` still needs the place and the compass direction before light or heat mean anything.

## For other programs

The folder also holds an `odometry.csv` for each recording with the corrected path. Put it in place of the app's own file, **in a copy** of the recording, and any program that reads such recordings makes a sharper model from it. [stray-scan-to-mesh](https://github.com/KTGSHU/stray-scan-to-mesh) makes a coloured 3D surface that way.

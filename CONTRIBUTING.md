# Taking part

Thank you for looking in here. This project gets better mostly by meeting real houses and real people, so there is a lot to do without writing code.

## Without code

**Show a strange layout.** The most useful report of all. Something passed every check and is still odd, or a check complains about something that is fine. Make a safe copy with `python3 -m houseplan share house.json`, look through the names it lists, and attach that copy to an [issue](../../issues/new/choose) with one sentence on what bothers you.

**Fix a rule for your country.** The sets in `houseplan/standards.py` name their source and section. If one is wrong or old, send the official text. New countries are welcome with the same care.

**Tell us where to look in your country.** What is the plan called that says what may be built? Who answers questions before you apply? Is there a guide to how houses should look? Add a line to `skills/plot-checklist/references/where-to-look.md`, with links to official pages.

**Try it with your assistant.** Say which one, what you asked, and where it got lost. Paste the part of the chat that went wrong, without private details.

**Show a drawing to a professional.** If an architect, engineer or builder could not read or open something, say what they expected. Nobody has tried the IFC in Revit or ArchiCAD yet.

**Improve a skill.** The files in `skills/` are plain Markdown. If better words made your assistant do better work, send them, with the request you tried before and after.

## With code

```sh
git clone https://github.com/aadaam1/chat-to-3d-house-plan
cd chat-to-3d-house-plan
pip install numpy            # pyradiance as well, for the simulated year, and opencv-python-headless scipy for scans
python3 tools/test_all.py
```

Tests that need Radiance, OpenCV or a browser are skipped when it is missing. One part at a time is quicker: `python3 tools/test_all.py around`.

| Where | What |
|---|---|
| `houseplan/house.py` | Reads the house file and works out the geometry |
| `houseplan/rooms.py`, `walk.py` | Room checks and walking paths |
| `houseplan/review.py`, `around.py` | Facts for a fresh look, and neighbours from a picture |
| `houseplan/recording.py`, `path.py`, `shape.py`, `scan*.py` | From recordings of a phone to measured rooms |
| `houseplan/drawing.py`, `book.py` | Plans, sides, sections and the PDF study |
| `houseplan/model.py`, `web/` | The 3D model, the viewer and the editor |
| `houseplan/light.py`, `heat.py`, `fabric.py` | The simulated year |
| `houseplan/export.py`, `bim.py` | DXF, OBJ and IFC |
| `skills/`, `agents/` | What the assistant reads |

### What we care about

- **One house, one truth.** Drawings, 3D and simulation read the same geometry. Do not draw something the numbers do not know about, unless it is marked as a sketch.
- **Every number says how it is known**: measured, simulated, calculated, assumed, given or looked up.
- **A check says what is wrong, by how much, and why it bothers someone.** Prefer one check that catches a whole kind of mistake over a special rule for one piece of furniture.
- **Taste belongs in a skill, not in code.**
- **Test against something you worked out another way**: a hand calculation, an almanac, a known truth. A test that repeats the code proves nothing.
- **Look at it.** For anything that is seen, put a picture from before and after in the pull request.
- **No new dependencies** without talking about it first. NumPy is enough so far.
- **Plain words**, in the interface, the docs and the comments.

If you change a file named in `PHYSICS` in `houseplan/__main__.py`, earlier results count as out of date. Run the example year again: `python3 -m houseplan run examples/corner-house.json`.

### Before you send it

1. The tests pass.
2. `python3 tools/check_private.py` finds nothing. Examples hold invented houses, places and climates only. Never put a real address, position, plot, satellite picture or scan of a home into an issue, a test or an example.
3. The pull request says what changes for the person using it.

Small is good. For something large, open an issue first, so that nobody works for nothing.

## Being here

Be kind, and assume the other person means well. People bring the house they dream of, so be honest about the plan and gentle with its owner.

By sending something you agree that it is published under the [MIT licence](LICENSE).

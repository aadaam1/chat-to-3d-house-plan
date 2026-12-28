# Pages to choose from

Each line is a page: what it says, what carries it, and which facts it uses. Names in `code` are the start of fact names. Find more with `greenfield facts cottage.json --find "word"`.

## Always

| Page | Carries it | Facts |
|---|---|---|
| Cover | The best outside picture, full height | `house.name` |
| The idea | One large picture, the one-sentence story, five or six figures | `house.floor`, `house.rooms`, `heating.year`, `cost.all` |
| Furnished plan | The plan at true scale, as large as fits | `rooms.` |
| Walking through it | A row of pictures in the order you would see them | `walk.` |
| What is still open | A short table: question, why it matters, who can answer | gaps listed in the facts file |
| Where the numbers come from | How they were made, what was assumed, what is left out | facts marked `assumed` |

## Living there

- **Arriving**: from the gate to the coat hook. The way in, wet shoes, what you see first.
- **Cooking and eating**: kitchen picture and its plan cut-out. Working space, distance to the table.
- **The best seat**: one picture, very large, few words.
- **Sleeping**: morning light, the way to the bathroom at night. `walk.bed-to-the-toilet`
- **Washing**: bathroom and laundry together.
- **Working, guests, children**: the room that changes use over the years.
- **A day in the house**: four small pictures at 8, 12, 17 and 21 o'clock.

## Outside

- **On the plot**: site plan, distances, the path of the sun, how you arrive.
- **Four sides**: elevations at one scale, in pairs.
- **The section**: heights and how light falls in.
- **Sun in the garden**: where to sit and what to grow. `sun.`
- **The garden through the year**: planting, harvest, what is done when.
- **Outbuildings**: workshop, carport, glasshouse, sauna, one page each only if they are real plans.

## How it works

- **Light**: which rooms need a lamp by day. `rooms.….daylight`
- **Warm days**: hours above 26°C, and which one change helps most. `summer.`
- **Heat**: where it goes and what a year needs. `loss.`, `heating.`
- **The coldest day**: heat for each room and the size of the heating. `peak.`
- **Fresh air**: a plan with air in and air out. `air.`
- **Power from the roof**: months of plenty and months of want. `solar.`, `energy.`
- **Water**: rain caught, tank, what it replaces. `rain.`
- **What it is made of**: wall, roof and floor cut open at 1:10, with why each was chosen.

## Building it

- **Amounts**: for a first talk with a builder. The table `book` prints is a good start.
- **What it might cost**: ranges with their year and region, what is missing. `cost.`
- **In stages**: what must be built now, what can wait, what to prepare for later.
- **Choices compared**: two or three real options in a table, with a recommendation and what would change it.

Sizes of pipes, beams, foundations, drains and cables belong to the people who answer for them. A page may show where things run and ask the question. It must not answer it.

## How a page is built

A useful default is one large picture or drawing over two thirds of the page, and beside or under it two or three short notes: what it is like, what it gives up, what to check. Break this pattern on purpose for the pages that matter most.

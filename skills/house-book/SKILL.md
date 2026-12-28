---
name: house-book
description: Design a printed book about a house made with Chat to 3D House Plan, as HTML that prints to PDF, with checked numbers, the 3D pictures and the drawings. Use when someone wants a beautiful PDF, a brochure or a design book, more than the automatic study.
---

# House book

`houseplan book` prints a sound study that looks the same for every house. This skill makes the other kind: a book designed for this house and these people. You write the pages. The library supplies the drawings, the pictures and every number, and checks your pages before they are printed.

## 1. Collect

```sh
python3 -m houseplan status cottage.json      # simulated results still match the house
python3 -m houseplan systems cottage.json     # what is still worth asking about running the house
python3 -m houseplan facts cottage.json --all # every number, with how it is known
python3 -m houseplan draw cottage.json
python3 -m houseplan pictures cottage.json
```

If the pictures look bare, use the `house-3d` skill first. Pictures carry the book, and no layout saves a weak one.

Read the facts and find the story: what this house is for, what it does well, where it gives something up. Write it in one sentence. Every page serves it.

## 2. Plan the pages

Choose from `references/pages.md`. A short book has 8 to 12 pages, a full one 30 to 50. Write the list first, with one line for each page: its message, its main picture, its numbers. Show the person that list before you design.

- One message on each page, said in the title. "The kitchen looks at the garden" beats "Kitchen".
- Do not make a page for something nobody knows. List it under open questions.
- Give the book a thread if the house offers one: a walk, a day, a year, a long line. A small drawing that returns on each page and marks where you are keeps a reader oriented.
- Change the rhythm: a full picture, a drawing, a page of figures, then a picture again. Never four pages alike in a row.

## 3. Choose a look

If the `impeccable` skill (github.com/pbakaus/impeccable) is installed, use it for direction, type, colour and the final polish. Tell it this is print on A3 and that the numbers must keep their tags. If not, `references/look.md` is enough. Ask before installing anything.

Choose the look from the house itself: its materials, its light, its place. Decide four things and write them at the top of the file as a comment: two typefaces, three or four colours, one grid, and one thing people will remember. Design the cover and two different pages, print them and look, then do the rest.

## 4. Write the pages

Copy `starter.html` next to the house file and design from there. It holds the paper size and the parts the checker looks for, and no style to speak of.

- Each page is one element with `class="sheet"`, 420 by 297 mm.
- Use the files in `cottage pictures/` and `cottage drawings/`. Put drawings in at true scale: an SVG drawn at 1:100 keeps its own width in millimetres. If you shrink it, take the scale out of the caption. To show only part of a drawing, put it at full size in a smaller frame with `overflow: hidden`. `draw --scale 50` or `75` makes a larger one. Pick the largest that still leaves a margin.
- Nothing is loaded from the internet. Use fonts that are on the computer, or font files next to the page.

**Numbers are never typed.** Name the fact and leave the text to the library:

```html
<p>It needs <b data-fact="heating.year"></b> to stay warm for a year.</p>
<td data-fact="rooms.living.area"></td>
<span data-fact="peak.heat" data-as="number"></span>
```

A bar in a chart takes its height from a fact, so that it cannot lie either:

```html
<i data-bar="solar.months.jan"></i>   <!-- css: height: calc(var(--v) * .1mm) -->
```

A number from outside the facts names its source, and the reader should be able to see it too:

```html
<span data-source="Maker's data sheet, March 2026">6 kW</span>
```

Say in words how firm a number is. Measured and simulated figures may stand alone. An assumed one says "about", "assuming three people" or "not confirmed yet". Prices are always a range with a year.

## 5. Words

Write as if you were showing a friend round. Say what it is like to be there, then the fact that proves it, then what still has to be checked. 80 to 250 words on a page. No sales talk, no invented quotes, no repeating the title in the first line.

If another report about the same house gives different figures, do not hide it. Name both, say why they differ, and use one set throughout.

The checker reads numbers, not claims. "Gets the first sun", "costs little", "sheltered from the wind" are claims too. For each one, find the fact, the drawing or the answer from the person that supports it. If there is none, soften it or cut it. Say which things in the pictures are only a sketch.

Keep the person's name, address, plot number and coordinates out unless they ask for them.

## 6. Check, look, repeat

```sh
python3 -m houseplan print "cottage book.html" --facts "cottage facts.json" --check
python3 -m houseplan print "cottage book.html" --facts "cottage facts.json"
```

The check finds numbers that are out of date or cannot be traced, pictures that are missing or too small, text that runs off a page, overlaps or is too small to read. Put every one right.

It cannot see whether a page is good. Turn the PDF into pictures and look at each page on its own, then all of them together:

1. What do I see first, and is it the right thing?
2. Do edges line up with each other?
3. Are drawings and pictures as large as they could be? Are labels readable at arm's length, and no larger than they need to be?
4. Is there an empty third that looks forgotten? Enlarge the picture or join two pages.
5. Does it look like this house, or like any house?

Fix the three worst pages first. Hand it over when you would be glad to have it on your own table, and say what is still open.

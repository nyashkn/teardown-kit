# Site design: the design language, distilled

From the four finished subject sites (SchoolAI's long-scroll original, then the compact ExamAI, Graide and Smart Paper
ports) and their `DESIGN.md` files. The kit keeps what all four converged on; a subject changes words, colours and data,
not the structure.

## One idea

A teardown site is **a tool you work in, not a report you scroll**. The reader scans, opens one thing, and leaves. The
look is a desk with a pen: warm paper and ink, one brand colour, a red pen used only for "look here" and "missing", and a
highlighter amber used only for third-party evidence. No hero, no gradient, no shadow except the side panel. Nothing in
the page is decoration: the ruling, the numbers and the colours are data.

## Layout

- One sticky top bar, full width, 13 px body, 11.5 px meta, 12.5–13.5 px tables. The current tab has `aria-current` and
  the brand colour; on a phone the tabs scroll sideways and the current one is scrolled into view.
- Two or three columns: index (main + 320–380 px rail), map (SVG + a sticky panel), decisions (list + sticky detail),
  journeys (two columns of step cards), patterns and collisions (master + detail), method (three columns).
- **Density target:** a page's main content fits about 1.5 viewports at 1440 × 900. Lists that are long by nature
  (decisions, patterns, evidence, gallery) live in a pane that scrolls inside the page; one-at-a-time content (a decision,
  a pattern, a collision card, a hand-off) is a master and detail: every item is in the DOM, the hash names the selection,
  filters hide rows and arrow keys move through them.
- Detail lives in folds (`details`) and side panels, never in hero copy. A fold is still in the page: nothing is deleted,
  and a folded block keeps its stamps on the summary.
- 420 px: columns stack, panels go below, tables scroll inside their own focusable region, the map keeps a 640–760 px
  minimum and scrolls sideways. Nothing overflows the page.

## Evidence first

Evidence kind is the main visual axis. **Four stamps, defined once** — STATED, MOCK-UP, THIRD-PARTY, OUR READ — each a
**shape + word + pattern with its own opaque fill**, so a stamp never relies on colour and reads on light and dark. The
kit defaults: solid square (STATED), dashed square with halftone (MOCK-UP), notched amber ticket (THIRD-PARTY), dotted
italic pill (OUR READ). A subject may rename the third-party label (`THIRD-PARTY LIVE` where a teacher's recording is the
third-party class), never the key.

Where a stamp goes: every figure; every chip group (grouped by the kind of its claims, third-party never merged into vendor
claims); every evidence row; every collision side, lever and quote; every map hand-off; every decision's reason. A block
of judgement that rests on no claim carries OUR READ and the reason, never a chip.

"The second screen is not visible" is a state, not a hole: dashed map edges, a "not visible" tag with OUR READ, a row on
the Gaps page, and nothing inferred to fill it. A third-party name is a place, not a promise of independence; the Method
page says which third-party documents have the vendor's staff as authors.

## Colour and type

Tokens are declared once per scheme (light and dark), each on `:root` and `:root[data-theme="dark"]`; the system setting
picks one, a saved toggle wins, `prefers-reduced-motion` turns the one slide-in off. The kit default is Graide's marker's
desk: paper `#f5f3ec`, card `#fffefa`, ink `#1b2430`, muted `#56606b`, brand `#1d5c4d`, red `#a52a22`, amber `#e5a900`; dark
`#11151b` / `#19202a` / `#e8ebf0` / `#a1abb7` / `#6cc7a5` / `#f0877d`. A subject overrides any variable under
`[palette.light]` / `[palette.dark]` in `site.toml`.

Type: a system sans for text (13–13.5 px, 1.45), a Charter-led serif for page titles and quotes, system mono for claim
ids. 14 px headings, 19 px h1, nothing under 11 px except the stamp word on a 128 px tile (8.5–11 px bold uppercase). Spacing
is 4, 6, 10 px; radius 6–8 px. Body text and its surface meet WCAG AA 4.5:1 in both schemes; the stamp fills are 8.6:1 or
better; every kind badge (P/M/I/T/X) passes white-on-colour and dark-on-colour.

## Components

- **Page head:** title, one deck, the four stamps with three words each, side by side. No eyebrow above the h1, no hero.
- **Card:** a bordered block whose header shows the stamps of what its body rests on, so an inline chip always sits under
  its stamp. A **fold** (`details`) shows the same stamps on its summary.
- **Pack table:** a row header that carries the row's stamps under its text; long cells show their first sentence with the
  rest folded; the screens a row cites are small numbered figures in the last column.
- **Figure:** a small tile (16:10 crop, 128 px in a grid, 250 px beside a step) with its stamp top left; click for the full
  image in a `<dialog>` with the stamp, previous/next, the provenance line and, for a decision, the red box.
- **Chip + side panel:** a claim chip is a link to `evidence.html#ev-<id>`; clicking opens its verbatim quote and source
  beside the page, Escape closes it, and the chip still works without JavaScript.
- **Interaction map:** people in columns grouped by who they are, systems (not people) in one column; one numbered circle
  per hand-off, its kind letter (P product, M money, I information, T trust/introduction, X competition/friction), solid
  for a screen, dashed for "no screen shows it", a dotted ring for a hand-off that is our reading, a dotted grey line for
  who uses a system. A number is a button (Tab, Enter, Space); the panel gives both parties, what passes, how, what
  hurts (a verbatim quote with its stamp), stage, steps, patterns, decisions and claims. Geometry is `map.toml`, our
  drawing, and the legend says so.
- **Design decisions:** a list (id, title, kind, a CSS crop of the marked region) with filters by lens, actor, kind and
  screen; the detail shows the screen with the element boxed in red, the region zoomed, what it communicates, why it
  likely works (OUR READ unless a claim states the reason), the lens term (id and definition; a dashed chip marks a new
  term), actor, stage, patterns, hand-offs and a version for the reader's product. A decision seen only in UI text says so
  and has no box.
- **Collision card:** title and OUR READ, the object where two stakeholders meet with its screens, two camps of wants
  (who, the want, stamped chips), then the lever and a verbatim quote side by side, and the source mix.
- **Best moments:** a picked video frame is a figure like any other (stamp by origin), with what the second pass says it
  shows, a "Watch at m:ss" deep link, both time claims in plain words, and a caveat when the passes disagree.

## Accessibility

Every interactive element is a real button or link; map badges and decision rows are keyboard reachable; Escape closes the
panel and the dialog; focus is a 2 px ring in both schemes; tabs follow the ARIA tab pattern; images carry alt text, real
width and height and `loading=lazy`; a figure has exactly one stamp; `prefers-reduced-motion` removes smooth scrolling and
transitions. Contrast is computed from the tokens, not eyeballed; a subject that changes a colour must re-check its pairs.

## Left out on purpose

Web fonts, icon fonts and JS libraries; charts as images (bars are CSS, the map is one inline SVG); a printed stylesheet;
a hero statistic; identical card grids for their own sake. The only script is `page.js` (tabs, theme, folds, zoom, side
panel, filters, master/detail, the map selection, the evidence and gallery filters).

## Tests of the design, not opinions

- `site check` reads the built pages back: a stamp missing or wrong, a third-party chip outside its group, a quote that is
  not verbatim, a map number without a panel entry, a decision region that differs, a link or anchor that does not resolve,
  a count that disagrees with the evidence.
- `site selftest` breaks a copy of the site one defect at a time and requires the check to fail each time; the defects are
  generated from the built HTML, so the same harness applies to every subject.
- `tests/site` builds a tiny complete subject and asserts the same failures in `just ci`, fast.

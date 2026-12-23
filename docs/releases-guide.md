# Releases over time

What a vendor shipped, from its own change log: one state per feature (retired, new, investing, maintaining, dormant),
a page per product and one page across products. A new product needs data files only.

## The Feature tree page (features and backlog together)

`releases cross` and `cross site` also write `tree.html`: branch > area > topic > single features and backlog items, a
column per product with an intensity curve per cell, persona filters. Topics and the persona aliases are in `src/teardown_kit/releases/topics.toml`; the
portfolio files every ref in `data/tree.toml` (`product:leaf` under its area's topic, backlog ids anywhere), each in one
place. After adding a product or a backlog item, run `releases cross`: it prints what is not filed or no longer exists.

## The shared tree

No published standard classifies edtech features as a whole (checked December 2026: HolonIQ's Global Learning Landscape
is a market taxonomy of companies; 1EdTech Caliper profiles are flat activity types; the Jisc assessment and feedback
lifecycle covers assessment only). The tree is ours, and `[standards]` in `topics.toml` records which parts of those
line up with each branch; the Feature tree page shows it.

`src/teardown_kit/releases/tree.toml` holds every product's capabilities as `branch.area` ids, MECE and in standard
words. Products add only leaves. A feature key is `branch.area.leaf`, or `branch.area` when the area is one feature
(never both in one area; depth 3 at most). The first-pass judges choose among the areas, the same for every product, and
use `quality.*` only for a line that names no capability. A node that is missing is added to `tree.toml` for everyone
(which re-asks every product's first pass), not worked around in one product.

All commands run from `product-teardowns/`. `SUBJECT` is a teardown folder such as `teardowns/seesaw`. The portfolio
(`teardowns/cross-product`, the folder beside the subject) supplies the jobs and backlog ids; `--portfolio` overrides it.
`kit` below is `uv run --project teardown-kit teardown-kit`.

## Run it for a new product

1. **Harvest** into `SUBJECT/releases/`: `raw/` (pages as fetched), `harvest.py` (rebuilds `log.jsonl` from `raw/`),
   `log.jsonl` and `source.md` (URLs, fetch date, filters, count, date range, known gaps). One line per change:

   ```json
   {"date": "2026-03-01", "precision": "month", "text": "...", "section": "...", "url": "https://...", "raw": "raw/x.txt"}
   ```

   `text` is the vendor's words. A month-only date is day 01 with precision `month`. Optional `commits.tsv`
   (`month`, `commits`) adds a commits row.
2. `kit releases init --subject SUBJECT` writes commented starters (existing files are kept).
3. Fill in `config.toml` (product, source, users), then `kit releases check --subject SUBJECT`. It fails on any line that is not verbatim in its
   raw file (JSON snapshots are read as their strings; `**` and whitespace are ignored; `title: description` passes when
   both parts are in the file), and later on unknown ids in the hand files.
4. `kit releases label --subject SUBJECT --dry`, then without `--dry` under the secrets wrapper
   (`~/.claude/bin/infisical-kn-personal-dev`, which sets `OPENROUTER_API_KEY`). Two decision models give every line a
   tree area, a user and a kind of change. Answers are cached in `judgments.jsonl.gz`; `--cap` (default 0.30 USD) is
   the most ever spent on this log. With `features.tsv` still empty it stops here. ExamAI's 930 lines cost about USD 0.06.
5. Read the lines of each area (`releases diff` lists the judges' disagreements), write `features.tsv`, run `label`
   again for the second pass (which feature, and whether a change widens reach). It names any area that has lines and
   no feature: add one, or move the lines with a `cap` override.
6. `kit releases graph --subject SUBJECT` prints the states. Run the false-"Dormant" check below.
7. `kit releases build --subject SUBJECT` writes `releases.html` and `graph.json`.
8. `kit releases cross --portfolio teardowns/cross-product --subjects-root teardowns` writes the portfolio's
   `releases.html` from every `graph.json`; `kit cross site --portfolio teardowns/cross-product` puts the tab on the other
   pages (and rebuilds the same releases page).

## Data files (all in `SUBJECT/releases/`; TSV lines starting with `#` are comments)

| file | what the author writes |
| --- | --- |
| `config.toml` | `[product]` `name`, `about`; `[source]` `short`, `about`, `caveats`; `[users]` key = [label, definition] |
| `features.tsv` | `key users jobs backlog name what`: `key` from the tree, `users` are config keys, `jobs`/`backlog` are portfolio ids, comma separated |
| `edges.tsv` | `from rel to` between feature keys (map tab; hidden while empty) |
| `overrides.tsv` | `id field value`; field is `cap` (a tree area), `persona`, `type`, `feature` or `move` (`added`, `extended`, `improved`, `fixed`, `removed`, `routine`; `removed` is only ever set here) |
| `also.tsv` | `id feature move`: the other features a line names beyond its main one (move as in overrides, not `routine`); read every non-routine line for them |
| `hand.tsv` | optional `id cap persona type`, labelled before reading the judges |
| `milestones.tsv` | optional `cap ids title`, `cap` a tree area |
| `eras.tsv` | optional `from to name about` (the story tab is hidden without eras and milestones) |

Bullet ids are a hash of date and text: a re-harvest keeps them, an edited line gets a new one and `check` names the
hand rows that pointed at the old one.

Where the two judges differ: a named capability beats `quality.*`, a named user beats "everyone", "routine" beats
"improved", then the first judge. `overrides.tsv` is final.

## What is hand judgement

Everything in the table. The models only label lines; states follow from dates. Say on the page what is ours.

- **Users:** who the product sells to or serves, as the vendor words them. Few enough to tell apart from one line of
  text. Do not add "everyone": the kit does.
- **Features:** the things a user would name, inside one tree area each. A feature with one line all told is usually
  part of a neighbour. Features no line lands in are reported and left off. A separate product in a suite-wide log goes
  under `other.adjacent`.
- **Edges:** only hand-offs the notes describe (feeds, supports, guards, extends).
- **Job matches:** match a feature to a job when it does that job for the job's actor, not because it is on the same
  topic. Leave it empty otherwise: an empty cell on the cross page is information.
- **Removed:** mark it only where the line takes the feature (or the part it describes) away, not where it restricts or
  tidies: a feature whose latest changes are all removals shows as Retired.
- **Findings:** `teardowns/cross-product/data/releases-findings.md` is written by hand and shown at the top of the cross
  page (headings, paragraphs, flat lists, pipe tables, bold, italic, code, links).

## Check the filing is stable

`kit releases audit --subject SUBJECT --round N` takes a seeded sample of 30 non-routine lines no earlier round took,
has `google/gemini-decision-1` (not one of the first judges) file each blind, and writes `releases/audit/roundN.jsonl`.
A reader judges every line that differs (show the two filings as A and B) and may add, merge, rename or redefine a
feature, topic or area. Apply each fix as a rule to all lines (`features.tsv`, `overrides.tsv`, `also.tsv`), rebuild, and
run the next round. Stable: two rounds in a row with no tree change and at most 5% of sampled lines judged wrong (wrong
main feature, or a named feature missed). Log every round.

## Check for a false "Dormant"

Dormant means no line in the last six months reached the feature. Before reporting it:

1. Is the recent harvest complete? A page that stopped being fetched looks like silence (`source.md` gaps).
2. Read the recent lines of the same area and of `quality.*` (the month-by-month tab, latest columns). Work filed under
   a neighbouring feature or a rename hides activity; fix it in `overrides.tsv`.
3. Check the features are not split too finely: two halves of one thing can each look dormant.
4. Dormant can mean finished. Release notes rarely announce removals.

## Rules the states follow

"The last six months" starts on the first day of the month six months before the last log date. Decided in this order,
the first that fits:

1. **Retired:** every change on the feature's latest change date is a removal.
2. **New:** first change in the last six months.
3. **Investing:** older, 4 or more changes in the last six months and a larger share of all non-routine changes than it
   had before (counted from its first change).
4. **Maintaining:** older, any change in the last six months.
5. **Dormant:** none.

Changes use the Keep a Changelog words: Added (a feature's first), Extended (both judges say it widens who or where can
use something), Improved, Fixed, Removed, Routine. Logs longer than 30 months are shown by quarter instead of month and
half-year.

On the cross page each cell (tree area or job, by product) is the most active state among the product's features there:
new, investing, maintaining, dormant, retired. Counts are not comparable across vendors; states within one vendor are.

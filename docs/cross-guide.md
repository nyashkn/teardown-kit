# The cross comparison: several teardowns, one backlog

When two or more teardowns are finished, `teardown-kit cross` reads them side by side and answers: which jobs do the products serve, how does each make the
same micro-decision, which rows are worth copying first, and what does nobody do. It writes a ranked backlog, a decision grid, a jobs list and a whitespace
list, and a seven-page site with a live Re-weight page. The subject folders are read, never changed. Everything it shows is **OUR READ** of their evidence.

```
teardown-kit cross init DEST --name "Title" [--product Acme] [--kit-path ../../teardown-kit]   # scaffold a portfolio folder (copier; template-cross/)
teardown-kit cross score    [--portfolio DIR] [--check]                                       # out/backlog.jsonl and the top rows
teardown-kit cross score    [--weights FILE | --preset ID] [--types] [--top N] (--print | --json)   # rank under other weights; writes nothing
teardown-kit cross pack     [--portfolio DIR]      # out/*.md, out/*.jsonl, docs/findings.md
teardown-kit cross site     [--portfolio DIR] [--out DIR]
teardown-kit cross check    [--portfolio DIR] [--site DIR] [--skip-parity]   # data, pack and pages; exit 1 on any problem
teardown-kit cross selftest [--portfolio DIR] [--site DIR] [--skip-parity]   # break copies of the pages; the check must notice each
```

`score`, `pack` and `site` write nothing while a judgement file has a problem: a number built on an unresolved reference is worse than none.
The scaffold's `justfile` wraps them (`just score|pack|site|check|selftest|rebuild`, `just rank-preset ID`, `just rank-weights FILE`).

## Who judges what

| Who | What |
|---|---|
| The kit | Loads every subject (claims, patterns, decisions, reviews, pictures); scores jobs, decision types and backlog rows from the rubric; ranks; writes the pack and the site; reads its own pages back against the evidence. Nothing is ranked by hand. |
| An agent, reviewed by a human | `jobs.toml` (the jobs, their f, p, r scores with reasons, their evidence rows), `grid.toml` (the named decision types and how each product makes them), `backlog.toml` (the patterns folded into rows, fit scores, risks), `whitespace.toml`, `presets.toml`, `findings.toml`. |
| A human | `portfolio.toml` (which teardowns, how to read each, what the reader's product is) and the rubric `weights.toml`: the thresholds are set after the distribution of values has been seen, and a weight changes only with a reason in `docs/friction-log.md`. |

The folder the scaffold creates has an `AGENTS.md` with the judgement steps in order (subjects, rubric, jobs, decision types, backlog, whitespace, presets) and the rules.
`docs/authoring.md` in that folder lists every key of every file.

## Run a comparison

1. `teardown-kit cross init ../cross-x --name "X vs Y" --product Acme`, then list the finished teardowns in `portfolio.toml` (see "Add a subject").
2. Write the judgement files, `just check` after each: it says what is missing (an unresolved id, a decision in no cell, a pattern in no row).
3. `just rebuild` (score, pack, site, check), `just selftest`, then open `out/site/index.html`. Review the rubric, the convergence labels and the first ten rows with a human before anyone else sees it.

## The rubric (`data/weights.toml`)

All of it is OUR READ; state in the file what evidence was and was not used (no external demand data is used unless you say so).

- **Job importance** `J = ((1 - pain_share) * f + pain_share * p) * r_weight[r]`: f frequency 1-5, p pain 1-5, r relevance 1-3, each with a written rubric and a reason per job.
  `[job_override]` replaces a job's J by hand (0 mutes the job: it adds nothing to a row, not even the breadth bonus); the Re-weight page shows it as its own control group.
- **Evidence strength E** (1-5, computed): for a job from its evidence rows (any row; 2+ products; 3+ products; a third-party row; a screen decision or pattern); for a backlog row from its source patterns (any source;
  3+ claims; a third-party claim, picture or frame; 2+ products; observed product UI); for a decision type from the decisions in its cells.
- **Agreement C** `= 1 + convergence_step * (k - 1)`, k the number of products that make the same choice (a row: that have a source pattern in it; a type: that make the modal choice). **A product counts once** however many of its patterns are in a row.
- **Value** `= J_item * E ** e_exponent * C`, where `J_item` is the largest J of the row's jobs plus `breadth_bonus` per further job (at most `breadth_cap`).
- **Effort** is the median of the sources' efforts, rounded up. `effort_mode`: `as-is` (an L row cannot be priority 1; ties go to the smaller effort), `divide` (value x M / effort; the L rule is off), `ignore`.
- **Priority** 1 / 2 / 3 from `p1_value`, `p2_value`, the fit minimums and (as-is) the effort rule, applied in the order printed in `weights.toml`.
- **Convergence label** of a decision type: `converged` (the modal option has `converged_k` products and `converged_share` of those that show the type), `split`, `mixed`, `single` or `none`.
- **Fit** is the reader's product's own measure: `[portfolio] fit_parts` in `portfolio.toml` names the parts (each scored 0 conflicts, 1 needs adaptation, 2 fits as is, per backlog row); empty means no fit is scored.
  The product's name is `product_name`; the field holding "what we would build" is `version_key`. Neither is in the kit.

Subject provenance is carried everywhere: a pattern **derived from the briefs** (a subject with no `patterns.jsonl`) is marked "derived from the briefs" in the pack and the pages and counts once like any product; a third-party
source is stamped THIRD-PARTY; a count that anyone can re-run is a `[[measure]]`, never a recollection.

## Add a subject

Add a `[[subject]]` to `portfolio.toml` with `key`, `name`, `short` (a two-letter code), `path`, and whatever differs from the kit's own layout:

- **claims**: `claims = "evidence/claims*"` finds every claims directory; a `claims` or `claims-offaxis` directory is the pre-dedup copy and is skipped; `third_party_marker` names the third-party sets; `claim_vendor_urls` decides a mixed set by url.
- **patterns**: `out/replicate/patterns.jsonl`, or `[subject.derive_patterns]` (the numbered UX-choice items of its briefs, marked "derived").
- **decisions**: any of the four legacy layouts the kit's `decisions.normalise` reads; **reviews** and **video sources** by path.
- **pictures**: one `[[subject.picture]]` rule per family (`prefix`, `contains`, `regex`, `listed`, `listed_origin`, `listed_kind`, `frame`) giving the origin `stated`, `mockup`, `tp` or `video`. The first match wins and a picture no rule covers is an error: nothing is guessed.

Then every decision of the new subject goes into exactly one grid cell and every pattern into exactly one backlog row (`just check` lists the ones that do not), and the jobs and whitespace evidence is extended if it has something to add.

## Re-weight and export

The Re-weight page ranks the same evidence under the reader's priorities, live and offline: sliders for every job, pain against frequency, role weights, breadth, the evidence exponent, agreement, effort handling, thresholds, fit minimums, order and filters (derived sources, third-party only, observed UI only, which products count);
the presets of `presets.toml` (each a sparse weight set, shown in full so it can be edited); a breakdown of any row (J, E, C, the effort factor, the priority rule, and what each group of controls moved); and the state in the URL hash, only where it differs from the default.

- `Download weights.toml` writes the schema of `weights.toml` plus `[job_override]`, `[view]` and `[filter]`. Read it back with `teardown-kit cross score --weights FILE --print` (or `--json`): the same ranking, from the Python scorer.
- `Download ranking.json` holds the ranking on screen (backlog rows and decision types) with the weights that produced it.
- A preset is ranked from the shell with `cross score --preset ID --print`; `--types` ranks decision types instead of rows. Neither writes `out/`.
- The formulas exist twice, in the Python scorer (`cross/analysis.py`) and in the page's JS engine (`site_assets/cross/engine.js`). The **parity gate** runs the engine as the page ships it under `node` or `bun` and requires it to give exactly `out/backlog.jsonl` and `out/decision-grid.jsonl` at the default and the scorer's ranking for fixed control sets, every preset and the exported file read back.
  `--skip-parity` leaves it out and says so; without node or bun a plain `check` fails rather than pass without it.

## The pages

Overview (reading, the highest-value rows, counts, converged choices), Jobs, Decision grid, Backlog, Re-weight, Whitespace, Method (rubric, labels, presets). One tab bar, light by default with a Dark button, about 1.5 screens a page at 1440 x 900 with long lists scrolling in a pane, rows opening in a side drawer
(`#det-ID` works with no script), tables becoming cards under 800 px, nothing loaded from outside. Every picture frame and every evidence row carries exactly one of the four stamps (STATED, MOCK-UP, THIRD-PARTY, OUR READ: shape, word and pattern, never colour alone); judgement sections carry OUR READ.
Pictures are shrunk with `sips` where there is one, else copied; the subjects' originals are never touched. A portfolio can rename a stamp word, the palette, the mark and a control's label in `portfolio.toml`.
`[[link]]` tables in `portfolio.toml` add overview cards to pages built by others (href relative to the site folder; the check fails when the file is missing). A `[[link]]` with a `tab` word is also a tab on every page.

## Money and playbooks

How each product makes money, and which of its moves are worth copying. Two judgement files, written by an agent and checked mechanically:
`<subject>/money/money.toml` (summary, `[[party]]`, `[[flow]]`, `[[fact]]`, `[[gap]]`, `[[lever]]`) and the portfolio's `data/playbooks.toml`
(`[[playbook]]`, `[[unused]]`). Unknown keys are refused; the keys are the models in `cross/money.py`.

```
teardown-kit money check --subject DIR       # one teardown's money.toml
teardown-kit money check --portfolio DIR     # every money.toml and data/playbooks.toml; exit 1 on any problem, a missing file included
teardown-kit money build --portfolio DIR     # money.html and playbooks.html into the site folder
```

The rules: every cited claim is in that subject's `evidence/claims*` (dropped sets excluded) and its quote is in its `source_file`; every party named by a flow is declared (`company` is implicit);
every number in a flow's `amount` or a fact's `value` is in a cited quote (separators ignored) unless `calc` says how we computed it; flows, facts and levers cite a claim; `outcome` and `outcome_claims` come together;
every lever of every subject is in exactly one playbook or in `[[unused]]`; a playbook names a lever `<subject folder>:<lever id>`.

Evidence strength is computed, never typed: **independent result** (an outcome claim from someone other than the company), **company says it worked**, **seen, no result shown**.
A claim is independent when its host is not one of `vendor_domains`; on a host anyone can publish on (video, app stores, social posts, press-release wires) the host says nothing about who speaks, so it counts only when the claim sits in a third-party set (`claims*3p*`).

Once any subject has a `money.toml`, the site gets a Money tab (and a Playbooks tab when `data/playbooks.toml` exists): `cross site` builds both pages, and `cross check` fails on a broken money rule or a page that is not what the files now produce. A rule failure builds nothing; a missing file is reported and the other pages still build.

## Comments and learning pages

Two pages a portfolio may add, each built from data in its own folder. The code is in the kit (`cross/comments/`,
`cross/learning.py`); link each with a `[[link]]` in `portfolio.toml`.

```
teardown-kit cross comments collect apps|search|pages|video [product ...]   # network; writes feedback/raw
teardown-kit cross comments judge run|kinds [--dry]                         # OpenRouter, costs money; cached, capped by CAP_USD
teardown-kit cross comments check [draw|judge]                              # score hand.tsv -> method.toml, agreement.json
teardown-kit cross comments build                                           # corpus, rows.jsonl, search_log.tsv, feedback.html
teardown-kit cross comments selftest
teardown-kit cross learning build [--relock] | check                        # learning.html and lock.json
```

Extra packages for the network steps come from `uv run --with`: `google-play-scraper` (collect apps), `yt-dlp[default]` and
`bgutil-ytdlp-pot-provider` (collect video, with node and the PO-token server), `httpx` (judge, `check judge`).
`collect search|pages` need the `parallel-cli` and `firecrawl` CLIs; quotes and page extraction use the `claude` CLI.

`comments judge place` (after `run` and `kinds`) puts each point of each comment on the shared feature tree: the area it
is about and, for a product with a release tree, the feature. The page then groups each speaker's quotes by branch and
adds an "On the feature tree" view beside what the vendors ship and the backlog; `rows.jsonl` carries `places`
(`[topic, kind, area, feature]`, primary point first). Without it those views are left off.

`feedback/` holds `sources.toml` (`storefronts`, `actions`, `hand_reader`, `[actor_by_app]`, `[actor_by_community]`,
`[vendor_forums]`, and `[[product]]`: `key`, `name`, `about`, `term`, `langs`, `match`, `search`, `youtube`, `trustpilot`, `vendor`,
`hn`, `play`, `ios`, `play_langs`, `stored`, `stored_youtube_thread`, `files`, `note`), `taxonomy.md`, `web_urls.tsv`, `hand.tsv`,
`hand_draw.jsonl`, `method.toml`, `raw/` and the actions file (`[[do]]`: `actor`, `title`, `detail`, `themes`).
`learning/` holds `moves.toml` (`[page]`, `[[topic]]`, `[[move]]`, `[[idea]]`) and `lock.json`. `learning check` builds in
memory and fails if the files on disk differ. Learning needs `cwebp` (brew install webp).

The speakers, search angles and tie-breaks are written for education products; change them in the kit for another field.

## The gates

`cross check` parses the built pages (not the model) and recomputes every score from the weights and what the pages show. It fails, one tagged line per problem, on: `[structure]`, `[anchor]`, `[a11y]`, `[stamp]`, `[evidence]` (a cited claim, review, decision, pattern or gap that is not in the subject's file or is quoted inexactly),
`[picture]`, `[score]`, `[grid]`, `[backlog]`, `[count]`, `[weights]` (the page's data, controls, presets or engine differ from the scorer), `[money]`, `[pack]` (an `out/` file is not what the pack writes now) and `[hygiene]` (a banned word, a placeholder or a printed `None`/`NaN`/`undefined` in our own prose).
`cross selftest` generates defects from the pages as they are (a stamp word changed, a score bumped, an evidence quote altered, a link broken, a control removed, the engine altered ...), applies them to copies one at a time and requires the check to report each; a defect whose target is gone from the pages fails the run (STALE), so the gate cannot shrink unnoticed.

## What stays per portfolio

`portfolio.toml`, `data/*.toml` (the rubric and the five judgement files), `docs/friction-log.md` and everything under `out/`. The kit has no subject, product, job, decision type, weight value or backlog row; `tests/cross/fixtures/example` is a two-subject worked example with numbers that can be worked out by hand.

## Limits

- The Re-weight engine and the Python scorer must change together; the parity gate says when they do not, only where node or bun can run.
- The kit judges nothing: a wrong job score, a mis-named decision type or a bad fold into a row is not caught by any gate, only by the human review of the rubric, the labels and the first rows.
- Subjects whose decisions or patterns use a layout the loaders do not know need a loader change in `teardown_kit.decisions` (the kit's own contract), not a copy of the subject's data.

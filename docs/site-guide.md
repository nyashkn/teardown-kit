# The site: add a subject, change a page

The kit renders one HTML teardown site from a subject folder. Nothing about a subject is written in the package: ids,
labels, colours, prose, journeys, the map and the decisions are data in the subject's `site/` folder. The four stamps
(STATED, MOCK-UP, THIRD-PARTY, OUR READ) are defined once in `teardown_kit/site/stamp.py`; a subject may rename a label,
never the keys.

```
teardown-kit site build    --subject DIR [--site-dir DIR] [--out DIR]
teardown-kit site check    --subject DIR [--site-dir DIR] [--out DIR]
teardown-kit site selftest --subject DIR [--site-dir DIR] [--out DIR]
teardown-kit site decisions --subject DIR [--site-dir DIR]   # writes out/replicate/decisions.{jsonl,md}
```

Defaults: `--site-dir` is `<subject>/site`, `--out` is `<subject>/out/site`; `build` also writes `out/data.json`. The
subject's own justfile (copied from `template/src/justfile.jinja`) has `site`, `check`, `selftest`, `site-decisions`.

## What the subject supplies

```
<subject>/
  evidence/            claims-*, assign-*, blocks/axis.json, gates.json, sources*, sources-video*,
                       screens/*.jsonl, moments.frames/, best*.jsonl, (storylane/, moments-web/ optionally)
  out/replicate/patterns.jsonl
  site/
    site.toml          where the inputs are and how they map onto the four stamps        (required)
    content.toml       page prose, journeys (flow/step), gaps, findings, loops, the map/decision/gallery/evidence copy
    map.toml           zones, nodes, numbered hand-offs with legs                          (optional: the "map" page)
    collisions.toml    collision cards                                                    (optional: the "collisions" page)
    decisions.toml     micro-level design decisions                                       (optional: the "decisions" page)
```

`site.toml` is the only required file besides `content.toml`; a page whose data file is absent must not be enabled in
`[pages].order` (or its build step raises a clear `SiteError`). Delete `collisions.toml` **and** the `"collisions"` page
together: a subject with no collision page is a text note on its Method page, not a dead link. Keep `index` and `evidence`
enabled whenever there are chips: `index` carries the counts and `evidence` is where every chip resolves.

The copier template renders `template/src/` (its `_subdirectory`), so these subject files live in
`teardown-kit/template/src/site/`, not `template/site/`.

## site.toml

| Table | What it declares |
|---|---|
| `[subject]` | `name`, `full`, `domain`, `as_of`, `title`, `sub`, `status`, `owner` (the "X version" label), `mark` (the tab-bar initial) |
| `[pages]` | `order`: any of `index map journeys stages patterns decisions collisions distribution gaps evidence gallery method mobile` |
| `[[origin]]` | a claim origin: `key`, `label`, `sets = [{ dir = "claims-…", assign = "assign-…", medium = "page\|video" }]`; `chip`/`class` optionally set the chip text/class |
| `[[by_url]]` | a claim set whose origin is decided by `source_url` (`default`, `rules = [{ contains, origin }]`) |
| `[stamp.claim]` | origin -> stamp kind (`stated`, `mockup`, `tp`, `read`) |
| `[stamp.picture]` | picture origin -> stamp kind |
| `[stamp.label]` | the display word of a kind (`tp = "THIRD-PARTY LIVE"` for a subject with teachers' recordings) |
| `[stamp.definition]`, `[stamp.where]`, `[stamp.note]` | the hover text, the Method page's "where", and the provenance note shown in the zoom dialog |
| `[[picture]]` | a picture source: `kind` (`records`, `web`, `frames`, `extra`), its dir/dirs, `key` template (`{id}`, `{file}`, `{stem}`), `match` regex, default `origin`, `label` (`url`, `caption`, `demo`, `none`), `caption_strip`, `pack_path` template, `rules` (prefix/suffix/url_contains -> origin; `demo = true` reads a Storylane step) |
| `frames_records`, `web_records` | root-level lists of judged frame / classified web-image record dirs |
| `[storylane]` | `dir` of `*.drive.json` + `*.steps.json` demos, or `[storylane.demo.<slug>]` |
| `[stages]` | `axis`, `offaxis` (the assignment's own off-axis name, e.g. `none`), `gates` |
| `[[videos.source]]` | a video source list, its `origin`, and how to read the id from a URL (`id = "v"` or `"url"`) |
| `[picks]` | `files`, `frames` dirs, `key` template, `[picks.origin]` (`vendor`, `third_party`) |
| `[moments]` | `clips` dirs, `frames_judged` files, `[moments.usage]` paths (the Method funnel and cost) |
| `[sources]` | `vendor`, `third_party` dirs for the "pages read" count |
| `[decisions]` | `min_rows`, `max_rows`, `min_result_share`, `result_screens`, `pack` (verify out/replicate/decisions.*), `[decisions.actors/screens/elements]`, `[decisions.lens_label]` |
| `[checks]` | `artifact_counts = false` to skip the kit `gates.against_artifact` cross-check |
| `[palette.light]`, `[palette.dark]` | CSS variables overriding the kit's warm-paper defaults |

TOML rule that cost a build: **root-level keys must sit before the first table header.** `frames_records = [...]` placed
after `[[origin]]` belongs to that origin; put root keys at the top of the file.

## content.toml

- `[site]` (optional; overrides `[subject]`), `[verdict]`, `[[flow]]`, `[[step]]`, `[[gap]]`, `[[loop]]`, `[[finding]]`
- distribution: `[[timeline]]` (`when`, `step`, `claims`), `[[channel]]` (`name`, `what`), `[[price]]` (`segment`, `price`), `[[proof]]` (`title`, `text`), `[kuze_note].text`
- optional `[[tp_note]]`, `[moment_label.step/screen/state]`, `[[mobile.section]]` (`title`, `text`, `claims`, `pictures`)
- page copy: `[index]` (`loops_title`, `stamps_note`), `[stages]` (`title`, `derive_note`, `offaxis_name`, `offaxis_note`), `[distribution]` (`title`, `lead`, `kuze_title`), `[method]` (`title`, `lead`, `stamp_note`, `checks_note`, `caveats`, `moments_note`, `spend_note`, `pipeline` as `[[method.pipeline]] what/value`), `[who]` (role id -> label for collision sides), `[gap_kind]`, and the small `journey_note`, `patterns_lead`, `collisions_title`, `evidence_title`, `gallery_title`, `gaps_title`, `gaps_lead`.

Inline markup in every text field: `[c:<claim id>]` (a chip), `[#N]` (a map hand-off), `[P05]` (a pattern), `[s:flow:N]`
(a journey step), `[OUR READ]` (the stamp), `**bold**`, `` `code` ``. Every id is asserted when the site is bound.

## Adding a page

1. Write the builder in `src/teardown_kit/site/pages.py` (return the main-column HTML; read numbers from `numbers.build()`
   and text from `CONTENT`; never type a count).
2. Register it in `build.py` (a branch in the page loop; gallery and evidence stay last because they read what the other
   pages drew and cited), in `shell.NAV_LABEL`, and in `config.PAGES`.
3. Its data file is optional only if the page is optional: raise `SiteError` from `build` when an enabled page's file is missing.
4. Add its checks to `check.py` (the rules that must fail when violated) and a defect to `selftest.defects` (generated
   from the page's own HTML, so the list keeps working for every subject).
5. Add a test to `tests/site/test_site.py` on the tiny fixture; keep the fixture under a second of build time.

## What is still per subject

- `site/` files (site.toml, content.toml, map.toml, collisions.toml, decisions.toml) are authored data, like the briefs.
- `out/replicate/patterns.jsonl` is the pack's own artifact; the kit reads it, never writes it.
- Page copy that used to live in the Graide/ExamAI/Smart Paper scripts now belongs in `content.toml` (`[index]`, `[stages]`,
  `[method]`, `[distribution]`, `[who]`): it is subject data, not code.
- The Stage page's three evidence columns are labelled Site, Tour and Video. A subject without tours/videos shows zeros;
  renaming the columns is a content change that needs a small page edit (not yet a token).
- Map geometry is the teardown's own drawing (`map.toml`), never a fact about the company; the page says so.

## Proof: Graide, built by the kit

The kit build was compared page by page with Graide's committed site (`teardowns/graide/artifact/site`), from a
`site.toml` derived from Graide's four TOML files. Same 16 pages, and on every page the same counts of figures, claim chips
and stamps (245 claim ids, 1,081 chips of which 221 third-party, 304 figures of which 26 third-party, 57 picked moments,
24 hand-offs, 63 decisions, 28 patterns, 5 collision cards). Intentional differences: the Method page names the kit's
`site check|selftest` instead of the old `scripts/check_artifact.py`; the gallery holds 89 pictures (the old build also
counted pictures it never drew); the decisions pack is not regenerated unless `[decisions] pack = true`.

## Across subjects: the cross comparison

Comparing several subjects (jobs, decision grid, a scored backlog, the live re-weighting page) is a separate tool, `teardown-kit cross`, with its own
portfolio folder; it reuses this package's stamps, shell and picture helpers (`site/base.py`, `site/stamp.py`). See `docs/cross-guide.md`.

## Friction

See `docs/site-friction.md` for the surprises met while promoting the four subject sites.

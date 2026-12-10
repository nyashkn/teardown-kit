# 0011. The cross-product comparison is a kit subpackage with a portfolio folder of judgement files

- Status: accepted
- Date: 2026-12-10

## Context
After four teardowns the operator compared them in `teardowns/cross-product/`: 18 jobs, 39 decision types, a 66-row scored backlog, a whitespace list, a seven-page
site with a live Re-weight page. It worked, but every piece was a script written for those four products and for one client (the fit parts, the product name, the
picture-origin rules and the loaders for each subject's layout were Python), and the Re-weight engine existed twice (Python and JS) with only a hand-run check.
A fifth teardown or another client could not reuse any of it without copying the scripts.

## Decision
- `teardown_kit.cross` is a subpackage that may import `teardown_kit.site` and the contracts but not providers (`.importlinter`). The per-subject site's stamp,
  shell and picture helpers it needs moved to `site/base.py`; the cross site imports them instead of repeating them.
- **A portfolio is a folder**: `portfolio.toml` (the subject folders, their adapters, the reader's product, fit parts, measures), `data/weights.toml` (the rubric),
  and five judgement files (`jobs`, `grid`, `backlog`, `whitespace`, `presets`, plus `findings`). The kit ships generic defaults and a copier template
  (`template-cross/`); it has no subject, product, job, decision type, weight or backlog row in code (a test fails if one appears).
- **Subjects go through adapters, not copies.** Claims, patterns, decisions, reviews and pictures are read in each subject's own layout: decisions through
  `teardown_kit.decisions.normalise` (the four legacy layouts), patterns from `patterns.jsonl` or derived from the briefs (and marked), picture origin from ordered
  declarative rules (`prefix`, `contains`, `regex`, `listed`, `frame`, ...); a picture no rule covers is an error.
- **The judgement is data.** The agent writes `jobs.toml`, `grid.toml` and `backlog.toml`; the kit validates them against the subjects (every reference resolves,
  every decision in one cell, every pattern in one row) and refuses to write while a problem stands. Scores, ranks and labels are computed from the rubric, never typed.
- **One model, three readers.** `Analysis.model()` feeds the pack (`out/*.md|jsonl`), the site and the check; the check parses the built pages and recomputes every
  score from what they show. The JS engine of the Re-weight page is generic code with the portfolio's data injected; a **parity gate** runs it under node or bun and
  requires the scorer's ranking exactly (default, fixed control sets, every preset, the exported weights file read back). Without a runtime the gate fails unless
  `--skip-parity` says it was left out.
- **A gate is shown to catch a bad case**: `cross selftest` builds its defects from the pages as they are and requires each to be reported; a defect that no longer
  matches fails the run.
- Labels that carry method are fixed: scores and summaries are OUR READ, third-party and brief-derived sources are marked everywhere, a product counts once per row,
  and no external demand data is used unless the rubric says so.

## Consequences
- The real portfolio reproduces: `out/backlog.jsonl`, `out/decision-grid.jsonl` and `out/whitespace.jsonl` are byte-equal to the committed ones; the Markdown files
  differ only in generic wording; the site has the same seven pages (proof run in `docs/friction-log.md`).
- A new client changes `portfolio.toml` and the data folder, not Python. The reader's product (`product_name`, `version_key`, `fit_parts`) is configuration.
- The formulas still exist twice (scorer and engine); the parity gate is the guard, and it runs only where node or bun is installed.
- The judgement is not checked for quality: a wrong score or a bad fold passes every gate. Human review of the rubric, labels and first rows stays in the process.

"""Cross-product comparison: finished teardowns read side by side into jobs, a decision grid, a merged backlog and a whitespace list.

A *portfolio* is a folder with `portfolio.toml` (which subject folders to read and how), the judgement files an agent writes
(`weights.toml`, `jobs.toml`, `grid.toml`, `backlog.toml`, `whitespace.toml`, `presets.toml`, `findings.toml`) and the outputs
(`out/`, `docs/findings.md`, `out/site/`). Nothing about a subject, a product or a rubric value is written in this package.

  portfolio  the file that names the subjects and the reader's product
  corpus     each subject's claims, patterns, decisions, reviews and picture origins, normalised to one model
  refs       an evidence reference in a judgement file, resolved against the corpus
  weights    the rubric and its presets
  analysis   the scores: jobs, decision types, backlog rows, the ranking under any weights
  pack       out/*.md and out/*.jsonl
  rw         the re-weighting page's data, controls and the check that its engine equals the scorer
  site       the HTML pages; check and selftest read them back

Commands: `teardown-kit cross init|score|pack|site|check|selftest` (see docs/cross-guide.md).
"""

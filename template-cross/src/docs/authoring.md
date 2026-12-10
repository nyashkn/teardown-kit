# Authoring guide: the files of a portfolio

What each file holds, which keys the kit reads and what it checks. Examples are in the commented skeletons of `data/` and `portfolio.toml`.

## portfolio.toml

`[portfolio]` (title, deck, audience, `product_name`, `version_key`, `fit_parts`, `type_notes`, `notes_key`, `headline_measure`, `groups`, `lenses`), `[paths]`,
`[[measure]]`, `[control."<path>"]`, `[stamp.*]`, `[palette.*]` and one `[[subject]]` per finished teardown (`key`, `name`, `short`, `path` and the adapters). The kit refuses a
portfolio with fewer than two subjects, a repeated key or short, or a subject path that is not a folder.

Subject adapters (all relative to the subject folder): `claims`, `claim_skip`, `third_party_marker`, `claim_vendor_urls`, `patterns`, `decisions`, `reviews`, `video_sources`,
`[subject.derive_patterns]` (`briefs`, `section`, `id_prefix`, `screens`, `flows`), `[[subject.registry]]` (`dir`, `origin`) and `[[subject.picture]]` rules
(`prefix`, `contains`, `regex`, `listed`, `listed_origin`, `listed_kind`, `frame`, then `origin`).

## data/weights.toml

The rubric and every weight: `[job]` (pain share, relevance weights, the f, p and r rubric texts, the E rubric), `[item]` (breadth bonus and cap, convergence step, evidence exponent,
effort mode, the E rubric), `[priority]` (P1 and P2 thresholds, minimum fit, per-part fit minimum, effort values), `[convergence_label]`, `[view]`, `[filter]`, `[job_override]`.
Every key a weights file or preset sets must exist here; a value out of range is refused.

## data/jobs.toml, grid.toml, backlog.toml, whitespace.toml

Fields and checks are in the skeleton comments. In short: a job needs actor, name, situation, outcome, f, p, r with a reason each and resolving evidence; a decision type needs a name, a
group, jobs, a definition, options, a default, a test, its notes and at least one cell whose decision ids exist, each decision in exactly one cell; a backlog row needs a title, summary, risks,
jobs, fit scores (0-2) and sources, each pattern in exactly one row; a whitespace item needs kind, title, who, open, served, angle, risk and evidence.

## What the kit writes

`out/jobs.md`, `decision-grid.md`/`.jsonl`, `backlog.md`/`.jsonl`, `whitespace.md`/`.jsonl`, `docs/findings.md` and the site in `out/site/`. `just check` fails when any of them is not what
the files above produce now.

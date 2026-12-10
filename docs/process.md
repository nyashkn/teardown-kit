# Process: from seeds to a teardown, with the kit alone

The order that cost least across the 2026-12-09/10 runs (SchoolAI, ExamAI, Graide, Smart Paper). Every step writes JSONL
under `evidence/` and has a gate; do not start the next step until its gate passes. Commands are the template's `just`
recipes (the scaffold is `uvx copier copy --trust <kit>/template ../teardowns/<subject>`).

## 0. Describe the subject

Edit `subject.yml`: name, homepage, one-or-two-sentence `description` (every prompt reads it), segments, seed URLs,
third-party URLs, a provisional `axis`, the `harvest` include/exclude rules, the `flows` (name, blocks, videos) and
`video_origins`. `derive` needs a non-empty axis; the axis is replaced by what the evidence supports, the field never
stays empty. Edit `moments.yml` (the question bank) and `reviews.yml` (theme rules) for the subject.

## 1. Evidence

| # | Step | Command | Fan-out | Gate |
|---|---|---|---|---|
| 1 | Seeds | `just seeds` | none | `just verify` |
| 2 | Map the site (Firecrawl map) | `just discover` | none | read the list; third-party pages go through Tavily |
| 3 | Filter to the lens | `just merge-seeds` | none | `evidence/harvest-in` holds no blog/legal/events page; `llms*.txt` land in `harvest-llms` |
| 4 | Scrape | `just harvest` | 2 workers | a blocked page is a gap record; `just verify` (sources) |
| 5 | Third-party pages | `just harvest-3p` | 1 worker | Tavily refusal (Reddit 403) is a gap record |
| 6 | Claims with a verbatim quote | `just extract` | one Claude call per doc, 4 workers | rejected claims in `evidence/claims-dropped`; `just verify` after dedupe |
| 7 | Fold claims with the same quote | `just dedupe` | none | `just verify` (claims-dedup) |
| 8 | Derive the axis | `just derive` | Opus | 8–12 blocks |
| 9 | Put every claim on a block | `just assign` | Sonnet | `just gate` (MECE: largest share ≤ 0.40, smallest ≥ 3 claims) |
| 10 | Data sources and lineage (optional for a UI lens) | `just data` | Claude | re-runs need `--force` |

Videos: list them by hand in `evidence/video-seeds` (vendor) and `evidence/video-seeds-3p` (third-party), then `just video`
and `just video-3p` (transcripts → claims → assignments). A direct mp4 needs no special handling now: a `#v=` fragment sets
a stable file stem; without one the path's stem is used. A transcript fetch that hits 429 is retried; a fetch still failing
is a gap.

Screens: `just screens` captures pages (fold, full page, sections, page images) and samples video frames on a clock
(`every=6`; scene changes are too sparse on UI recordings). `just merge-screens` folds duplicates by sha256 and keeps gap
records apart; `just classify` adds image kind, block and has-text.

Best moments (ADR 0009): `just moments-src`, `just segment` (price it with `--param dry_run=true`), then `just moments`
(plan) / `just moments true` (send), `just pick` (free and exact), `just frames` / `just frames true`.

## 2. The claim lens

`just lens` = judge A over every claim, judge B over the claims A was unsure about, disagreed with Sonnet on, or tagged.
The default bank asks: which axis block, does the quote support the claim, and which lens term the quote *itself* states
with its mechanism. Answers cache under `evidence/judge-claims-cache/<bank sha>/`, so a capped or killed run resumes;
`cap_usd` is required to send. The output is `ClaimReview` rows: per-question cells (`agree`, `judges_differ`, `a_only`,
`b_only`, `unanswered`), `lens_tags` (both judges, same term, both confidences over 0.5) and flags. A `judges_differ` cell
is a finding, not a tie to break: read it.

## 3. The app-store / mobile pass

Do this by default; briefs forget apps. `just reviews` pulls the public reviews of every store URL in `subject.yml`
(App Store via the public RSS feeds over a storefront list; Play via the public endpoint swept across interface languages,
because Play serves reviews per language). `just store-listings` stores the listing text (installs, versions, permissions,
what's new) as SourceDocs. `just themes` tags the reviews from `reviews.yml`: the themes are OUR READ, counts are keyword
hits, and a page must say so and show the number read. A store or storefront that refuses is a gap record.

Also check: links in the vendor's own JS bundle (an iOS app was found only there), APK mirrors, third-party videos, and
the state/partner app when the product rides one.

## 4. The decisions catalogue

One row per micro design decision seen on a screen (or, marked `seen: string`, read from UI strings only). The prompt is
`teardown-kit/src/teardown_kit/prompts/decisions.md`. `just decisions` validates `out/replicate/decisions.jsonl`: every
screen on disk, every claim and lens id real, a box inside the image, a stated reason with a claim, a new term with a
definition. `just decisions-propose` asks a vision model for candidate rows (`P01..`, no box, no claims) and a human
promotes them; the validator is what refuses an unpromoted proposal.

## 5. Flows and briefs

`just flows` writes `evidence/flows/<flow>.json`: the claims on the flow's blocks, the classified screens on those blocks,
the frames of the flow's videos (with origin), and the video claims. A brief may cite nothing else.
`just check-brief <flow>` fails on an unknown claim, a screen not on disk or not a candidate of the flow, a third-party
claim or frame above `## Third-party live-UI evidence` (or a vendor item below it), a front-matter count that disagrees
with the body, a missing section, or fewer than 10 web screens. `just check-briefs` runs every brief.

## 6. Gates, numbers, site

`just gates` writes `evidence/gates.json`: MECE, grounding of every claim set (web, video, third-party, mobile — each
quote against its own source file), and lineage. `just usage` sums the stage ledgers. The site is a separate package
(`teardown-kit site build|check|selftest`, wired into the template's justfile by the site step): it reads the briefs, the
decisions, the picks and the evidence, and its checks re-read the pages. Rebuilds are seconds; look at the pages early.

## 6b. Comparing finished teardowns

When two or more subjects are done, `teardown-kit cross init` scaffolds a portfolio folder (`portfolio.toml`, the rubric, empty judgement files) that reads them
read-only: jobs to be done, a decision grid, a merged backlog, a whitespace list, a site with a re-weighting page, each gated. The agent writes the judgement files,
the kit computes and checks. See `docs/cross-guide.md`.

## 7. Running several products in parallel

- One agent per subject, each owning only `teardowns/<slug>/`; no kit edits, no commits from the agents.
- Firecrawl's slot is shared (~10 scrapes/min across every run): one harvest worker per subject, retries with backoff, and
  third-party pages on Tavily (`tvly`).
- The paid stages are capped: `cap_usd` on the claim lens, `send=true` on moments and proposals, `cap` on requests.
- Check the OpenRouter balance before a paid run: a 402 stops the run by design; log the gap and rerun after a top-up.
- Name scratch dirs per subject. Two agents on one `/tmp/mob` overwrote each other.

## 8. What is per subject and what is the kit's

Per subject: `subject.yml`, `moments.yml`, `reviews.yml`, the seed and video lists, the briefs, the decisions catalogue,
and the site's content files. The kit: every stage, provider, prompt, contract, gate and command above.

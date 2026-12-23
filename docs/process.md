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
hits, and a page must say so and show the number read. A store or storefront that refuses is a gap record. `just reviews`
looks each listing up first: a delisted package or app id yields one gap record and no reviews (Google Play still serves
reviews for delisted packages), so fix the URL in `subject.yml` to the listing the vendor ships now.

Also check: links in the vendor's own JS bundle (an iOS app was found only there), APK mirrors, third-party videos, and
the state/partner app when the product rides one.

## 3b. Signed-in walks and onboarding emails (agent/manual, no command)

Only with the owner's permission for the account: free sign-up, no payment or card trial, made-up class data. Drive the
product in a browser (or a cloud phone for Android) and write:

- `inside/walkthrough.md`: what was reached and what was not, then tables of `screen | what it shows`;
- `inside/screens/<nn-name>.webp`: one picture per row, other people's names blurred;
- `inside/emails.md`: every product mail to the sign-up address: minutes from the first mail, sender, subject, what it asks
  (observed) and the move it shows (OUR READ).

The learning page cites a screen as `subject:w:<stem>`: the stem needs a walkthrough table row naming `` `<stem>.webp` ``.
A product that could not be entered is a recorded gap, never "no such feature".

## 3c. Release logs (command + agent/manual)

What the vendor shipped over time. Agent/manual: fetch the public change log into `releases/raw/`, write
`releases/harvest.py`, `log.jsonl` (one change per line, the vendor's words) and `source.md`. Command:
`teardown-kit releases init|label|diff|graph|build|check`, and `releases cross` across products; the feature, edge and
override files are agent/manual. Guide: `docs/releases-guide.md`.

App-store version notes: `just store-listings` keeps only the current version's "What's new" / "Recent changes"; no command
collects their history, so a history is manual and belongs in `releases/`.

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

## 6c. Money (command + agent/manual)

Agent/manual: `<subject>/money/money.toml` (parties, flows, facts, levers, gaps, each citing claims) for every subject, and the
portfolio's `data/playbooks.toml`. Command: `teardown-kit money check`, then `money build`. Check numbers in lever outcome
text by hand, and whether an "independent" result is really a founder or company interview: the gate cannot tell.
Rules and evidence strength: `docs/cross-guide.md`.

## 6d. Customer comments (command + agent/manual)

What teachers, learners, parents and leaders say, from app stores and everywhere else. The portfolio's `feedback/` folder
holds only data.

| Step | Command (`teardown-kit cross comments ...`) or agent/manual |
|---|---|
| Products, app ids, search terms, vendor patterns, single-role apps, forums a vendor runs | agent/manual: `sources.toml` |
| Topics and tie-breaks shown to the judges | agent/manual: `taxonomy.md` |
| Gather | `collect apps`, `collect search`, `collect pages`, `collect video` (network; `web_urls.tsv` is edited by hand between search and pages) |
| Dedupe | `build` writes `corpus.jsonl` first |
| Label | `judge run`, `judge kinds` (OpenRouter, costs money, cached, capped by `CAP_USD`) |
| Pick the judge | `check draw`; agent/manual: a second reader writes `hand.tsv` from the printed text alone; `check judge`; `check` |
| "What the product should do" | agent/manual: the actions file named in `sources.toml` |
| Page | `build` (offline; a Claude Haiku call only for a quote not yet cached), `selftest` |

Before collecting, check that each app id is the listing the vendor ships now: `collect apps` does not look the listing up.

## 6e. Learning page (command + agent/manual)

Agent/manual: the portfolio's `learning/moves.toml`: topics, moves (each citing decisions, claims or walk screens), ideas and
the `[page]` prose. Command: `teardown-kit cross learning build`, `cross learning check`. A cited decision whose title changed
fails the build; re-read the line, then `build --relock`.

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

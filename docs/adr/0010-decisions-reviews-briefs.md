# 0010. Decisions, reviews and briefs are kit contracts, with a legacy loader

- Status: accepted
- Date: 2026-12-10

## Context
The four subject runs (SchoolAI, ExamAI, Graide, Smart Paper, 2026-12-09/10) each ended with a micro-decision catalogue, an
app-store pass and a per-flow brief checker, but every one was a script copied from the previous subject and bent:

- the catalogue files had four layouts (`region` vs `box`; `screen` as a path or as a screen class with `pic`; lens tags as
  `{lens, id}`, `{lens, new}` or `{lens, term, name, definition, new}`; graide kept the reason's claims apart);
- the review collectors were written twice (`fetch_store.py`, `mobile_play.py`), kept reviewer names in raw pulls, and a
  403/429 was handled differently in each;
- `merge_seeds.py`, `run_gates.py` and `check_brief.py` were copied per subject, and the URL filter (blog, legal, events)
  was hard-coded inside `merge_seeds.py`;
- `verify_pack.py` checked review quotes only because the reviews had been moved to `evidence/reviews-3p`.

A new subject could not be scaffolded without copying Python.

## Decision
- **Decision** (`contracts.py`) is the one catalogue row: id, title, screen + `also`, box (percent), seen `screen|string`,
  element, kind, what, communicates, why + `why_by` + `why_claims`, claims, lens tags (existing term or new term), actor,
  stage, patterns, handoffs, kuze, caveat, stamp. `decisions.normalise` accepts all four legacy layouts; `decisions.load`
  reads JSONL or a directory. `decisions.validate` is the gate (screen on disk, claim ids, lens ids from `lenses/*.yml`,
  box inside the image, a stated reason with a claim, a new term with a definition, ordered unique ids, the axis block,
  and an optional row range / result-share). Limits are parameters (ADR 0006).
- **A candidate proposer** (`providers/decisions.py`, vision over OpenRouter) writes `P01..` rows with no box and no claims.
  It is off until `send=true`; the validator refuses a proposal as a catalogue row, which is exactly the review step.
- **ClaimReview** is the two-judge reading of a claim: a cell per bank question (agree / judges_differ / a_only / b_only /
  unanswered), lens tags where both judges agree, and flags. `providers/decide_claims.py` keeps the append-only cache,
  the per-run caps, the escalation reasons, the case-insensitive quote locate and the no-Sonnet-assignment tolerance; the
  bank wording (quote must carry the mechanism) is `prompts/decide_claims.yml`, and the lens options are `lenses/*.yml`.
- **Review** is one public store review or a store/storefront gap: id, source, app, date, rating, text, script,
  storefront, language, version, helpful count, developer reply, themes, gap. Reviewer names and avatars are never stored.
  `providers/stores.py` collects Google Play reviews/listing (deferred `google-play-scraper`) and App Store reviews/listing
  (stdlib lookup + RSS), paced, with a gap record on any refusal. `themes/keywords` tags from a subject's `reviews.yml`;
  themes are OUR READ. `reviews.load` reads one out dir per store.
- **Subject data stays subject data.** `subject.yml` carries the harvest include/exclude rules, the flows (blocks and
  videos), the description every prompt uses, and video origins. The kit carries the commands: `merge-seeds`, `gates`
  (every claim set, quotes checked against their own source), `flows`, `check-brief`, `merge-screens`, `decisions validate`.
- The template's `justfile` is the real pipeline (seeds → discover → merge-seeds → harvest → extract → dedupe → derive →
  assign → gate → data, then video, screens, moments, lens, reviews, decisions, briefs), and every recipe creates what it
  needs. A scaffolded subject needs only `subject.yml`, `moments.yml` and `reviews.yml` edited.

## Consequences
- The four subjects' `out/replicate/decisions.jsonl` files load and validate without edits (the loader normalises them);
  a new subject gets one shape.
- A proposal is visibly not evidence: `P` id, no box, no claim. Promotion is a human step and cannot be mistaken for one.
- A store that refuses is a gap record, not an empty review set, and a single-language Play pull is treated as incomplete:
  the collector sweeps languages.
- The row range (40–80) and the result-screen share (60%) are the subjects' own limits, not kit law; the command takes them
  as parameters and defaults to no range.
- Stamps (STATED / MOCK-UP / THIRD-PARTY LIVE / OUR READ) remain a per-subject decision: the row may carry `stamp`, the
  loader does not derive it from a path.

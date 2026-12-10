# teardown-kit SPEC

Status: draft 0.2, 2026-12-10. Decisions: [adr/](adr/). Process: [process.md](process.md).

## Goal
Given a subject (a product or company) and a list of segments, produce an evidence-graded teardown: what it does per segment, how it is built, which data it uses and gives to clients, with every claim traceable to a quote in a stored source. Each stage runs alone, each provider is swappable, and each stage fans out.

## Non-goals (for now)
A scheduler, a database, a UI, durable workflows. Revisit DBOS only when monitor-mode (recurring re-teardown) is wanted.

## Flow
```
 subject.yml (segments, seeds, questions, axis)
      │
      ▼
 [harvest] ─► [extract] ─► [classify] ─► [derive] ─► [gate] ─► [render]
  shard:        shard:       shard:        one          one        per artifact
  source        doc/frame    claim batch   (open_code   (MECE +
                                           values only) grounding)
  providers:    providers:   providers:    providers:   checks:
  firecrawl     claude_agent gemini_dec.   claude_agent grounding (string)
  parallel_srch claude_wf    jev           claude_wf    mece_check
  llms_txt      gemini_vlm   claude_agent               judge-grounding

 side stages, same contract:
 [judge]  parallel_decisions (live web, cited) | gemini_decisions (over corpus) | jev
          questions -> Verdict(probability, citations, refusal)
 [lineage] second derivation over data_inputs -> data_sources.yml
```

Between boxes: JSONL + manifest on disk (ADR 0002). Any box can be replaced by a script, a Claude workflow or an Agent SDK run that writes the same files.

## Contracts (`src/teardown_kit/contracts.py`)
Seed, SourceDoc, Claim (with `data_inputs[]`, `client_outputs[]`, `grade`), Question, Verdict (answer, confidence, citations,
`refusal`), Block, Assignment, DataSource, LineageEdge, Screen, Clip, Moment, Review (one public store review or a gap),
Decision (one micro design decision), ClaimReview (two judges per claim), Manifest. `decisions.load` and `reviews.load`
also read the four subject runs' legacy layouts (ADR 0010).

## CLI
- `teardown-kit providers`: list registered (stage, provider) pairs.
- `teardown-kit run <stage> --provider P --in DIR --out DIR [--shard-by FIELD] [--workers N] [--param k=v] [--force] [--plugin MODULE]`
- `teardown-kit verify DIR --model NAME`: validate records against a contract.
- Subject data: `seeds`, `merge-seeds` (subject.yml URL rules), `merge-screens` (sha256 fold), `flows` (per-flow
  candidates), `check-brief` (a brief against its flow), `gates` (every claim set), `decisions validate`.
- `dedupe`, `gate mece`, `moments pick`, `usage`, `site build|check|selftest` as before.

## Gates
- **grounding** (deterministic, in `checks.py`): each claim's `quote` occurs in its `source_file` text.
- **MECE**: `gates.mece`, ported from an earlier teardown's gate.
- **judge-grounding** (todo): typed-decision provider asked "does this quote support this claim?"; route low confidence to a human.
- Every gate ships a test that feeds it a bad case and asserts it fires.

## Reuse
- From an earlier (private) teardown: the method (ADR 0005), harvest tier ladder, evidence rules, MECE gate.
- From dataplat: ADR format, import-linter layers, just recipes, friction log, live-fire principle, copier template, answer-or-refusal shape (`Verdict.refusal`). Not borrowed: DuckLake, DBOS, LinkML, RustFS, OpenObserve, graph layer (overkill here).
- Providers to wrap, not rebuild: Firecrawl CLI, Parallel SDK (`parallel-web`), Gemini Decisions via OpenRouter `/api/alpha/decisions`, jev-mcp.

## Open questions (verify before relying)
1. Claude Agent SDK on the signed-in Claude Code subscription from a headless script: confirm auth and limits.
2. Hamilton `Parallelizable/Collect` over shard files: confirm in a spike before wiring.
3. Parallel Decisions: API key, rate limits, how `state` should be shaped for company entities.
4. Gemini Decisions classify accuracy on real-estate claims: needs a hand-labelled sample and a confidence knee.
5. Does the subject publish an `llms.txt` or a public repo (harvest tiers).

## Phases
1. Kit skeleton: contracts, runner, registry, CLI, grounding check, tests (this commit).
2. Providers: firecrawl harvest, claude_agent extract, parallel_decisions judge.
3. Derive + MECE gate; first full run on a real subject.
4. Hamilton composition, gemini_decisions/jev classify, frame observation.

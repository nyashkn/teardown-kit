# 0003. Providers are swappable plug-ins

- Status: accepted
- Date: 2026-11-30

## Context
We have several overlapping capabilities and will gain more: Firecrawl and Parallel for retrieval; Claude, Gemini (via OpenRouter) and Jev for judgment; typed-decision APIs that are grounded in either our corpus or the live web.

## Decision
`registry.register(stage, name, inp=Model, out=Model)` decorates `fn(records, params) -> records`. Providers are discovered from the `teardown_kit.providers` entry-point group and `--plugin module`. Core never imports a provider (enforced by import-linter). Starting roster, none implemented yet:

| stage | providers |
|---|---|
| harvest | firecrawl (scrape/map/search/agent), parallel_search, llms_txt |
| extract | claude_agent, claude_workflow |
| observe (frames, images) | gemini_vlm, claude_vision |
| classify | gemini_decisions, jev, claude_agent |
| judge | parallel_decisions (live web, cited), gemini_decisions (over given input), jev |
| derive | claude_agent, claude_workflow |

Typed-decision APIs (noul / choice / score with probability) cannot write text, so they serve classify, judge and gate; open coding and axis derivation need a generative model.

## Consequences
Swapping is a CLI flag. Comparing two providers is two runs into two out dirs plus a diff. Provider-specific limits are learned (ADR 0006), not designed in.

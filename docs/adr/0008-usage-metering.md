# 0008. Usage is metered per stage, not estimated afterwards

- Status: accepted
- Date: 2026-12-02

## Context
The first Smart Bricks run could only be costed after the fact, from file sizes and assumed prices (see that teardown's docs/run-cost.md). The headless Claude CLI already returns input, output and cache tokens, `total_cost_usd` and duration in every JSON envelope, and the other providers know their call counts and latencies.

## Decision
- `teardown_kit.usage` is a core module (same layer as registry and checks). Providers call `usage.record(...)` or `usage.record_claude(provider, model, envelope)` once per external call, including failed and retried calls (they cost too).
- `runner.run_stage` resets the meter, runs the stage, and appends one entry to `<out_dir>/usage.json` when any call was made. A fully skipped resume adds nothing. Shard manifests are unchanged, so resume hashes are unaffected.
- The meter is keyed by (provider, model). It is per stage run, not per shard: shards run on threads of one process and provider pools nest inside them, so per-shard attribution would need plumbing through every provider.
- `teardown-kit usage <evidence root or stage dirs>` sums every usage.json into a table (`--json` for tooling).
- `cost_usd` is what the provider reports. For Claude it is the API-equivalent price of the tokens; on a subscription it is not billed. Providers with no reported price leave it unknown, and the summary shows `?`, never 0. Parallel Decisions records its list price (1 USD per 1,000 requests); Gemini Decisions and Firecrawl record calls and seconds only.

## Consequences
A run reports its own cost. A stage run in a process that also runs another stage concurrently would mix their totals; the CLI runs one stage per process, so this does not arise today.

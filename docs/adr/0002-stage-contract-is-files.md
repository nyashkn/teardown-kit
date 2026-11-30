# 0002. A stage's contract is files, not function calls

- Status: accepted
- Date: 2026-11-30

## Context
Stages must be runnable alone, testable alone, replaceable, and shardable. Some stages are Python, some are Claude workflows, some are API calls.

## Decision
A stage reads `*.jsonl` records of a pydantic model (`contracts.py`) and writes one `<shard>.jsonl` + `<shard>.manifest.json` per shard (provider, version, params hash, input sha256, status, error). Re-running a shard whose manifest matches is skipped (`--force` overrides): that is the resume mechanism for expensive LLM calls. `teardown-kit verify <dir> --model M` validates any directory against a contract, whoever produced it.

## Consequences
A Claude workflow, an Agent SDK script, a shell tool and a Hamilton node are interchangeable producers. Hamilton (or anything) composes stages later without the stages knowing.

# 0007. Data lineage is derived in two providers, grounded by a gate

- Status: accepted
- Date: 2026-11-30

## Context
ADR 0005 adds a second, label-free derivation over `data_inputs[]` and `client_outputs[]` so a feature can be traced back to the data it needs. The runner gives each provider one input model and one output model, and lineage needs two inputs (Claim, DataSource).

## Decision
Stage `derive_data`, two providers in `providers/claude_derive_data.py` (headless `claude -p --model sonnet`, same pattern as `claude_extract`):

1. `claude_data_sources`: Claim -> DataSource. Claims are deduped in memory by normalised quote (llms-full.txt repeats pages), cut to those that state data inputs or client outputs or read like they imply data, mapped in batches, then merged by a second call (entity names normalised: CoStar, HM Land Registry, DLD, RERA...). `origin` is how the data is ACQUIRED; `vendor_tag` keeps the vendor's own word, so a disagreement is visible. Grade B only if a cited claim's quote or data_inputs carries the name (or records an input of the same acquisition class); anything the model inferred from a feature is grade C, a hypothesis.
2. `claude_lineage`: Claim -> LineageEdge, reading the DataSource files from `--param data_sources=DIR` (a file boundary, ADR 0002; core is unchanged). Raw feature names are merged to canonical ones. An edge is B only if the model says so, its source is B, and a cited claim is also evidence for the source.

Gate `gates.lineage_grounded`: every source and edge cites >=1 claim, every cited claim exists, every edge points at a known source, no edge outranks its source. Model output is also filtered in the provider to claim ids it was shown.

`python -m teardown_kit.providers.claude_derive_data render --subject DIR` writes `data_sources.yml` and `docs/data-findings.md` (no model calls; text under the hand-written marker is kept).

## Consequences
- Two runs, two directories; the runner does not hash `data_sources` into the shard key, so re-run lineage with `--force` after the sources change.
- Derivation is a sample, not a function: counts vary between runs (friction log).
- `DataSource` and `LineageEdge` are in `contracts.MODELS`, so `teardown-kit verify DIR --model DataSource` works.

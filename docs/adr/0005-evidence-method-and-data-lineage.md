# 0005. Keep the earlier evidence method; add data lineage

- Status: accepted
- Date: 2026-11-30

## Decision
Carried over unchanged: label-free open coding (no category field at extraction); single-axis derivation from `open_code` values only; classify then measure; a MECE gate; vendor self-description is grade B; a blocked retrieval writes a gap artifact; every artifact number traces to a claim id.

Added: every Claim may carry `data_inputs[]` (name, origin ∈ proprietary | licensed | public_record | client_supplied | derived | unknown, grain, freshness, geography) and `client_outputs[]`. A second label-free derivation over data-origin produces `data_sources.yml`, so a feature can be traced back to the data it must have used.

Added: third-party corroboration (press, investor pages, data-vendor pages, Parallel decisions with citations) is stored as separate documents with `origin="third_party"` and never merged into vendor claims.

## Consequences
Inferred data sources are hypotheses (grade C) until a document states them.

# 0006. No constraints up front; limits are learned

- Status: accepted
- Date: 2026-11-30

## Decision
No hard caps on concurrency, cost, context or provider choice in code. Parameters default to a reasonable value and are overridable per run. When a limit is hit, record it in `docs/friction-log.md`; when it recurs, promote it to a parameter default, a rule in `AGENTS.md`, or an ADR. Architecture boundaries (ADR 0002, 0003) are enforced; style and craft are not.

## Consequences
Early runs may waste money or hit rate limits. That is accepted and logged. Borrowed from dataplat: tiered rules, the friction log, import-linter layers, live-fire proof for gates.

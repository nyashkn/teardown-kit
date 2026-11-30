# 0001. Layout: one kit, one repo per teardown

- Status: accepted
- Date: 2026-11-30

## Context
An earlier private credit-decisioning teardown worked, but its harvest, evidence and gate scripts live inside one subject. Teardowns of this shape will recur (a real-estate vendor next).

## Decision
`dev_work/product-teardowns/` is a plain folder holding:
- `teardown-kit/`: git repo, installable uv package: contracts, stage runner, provider registry, checks, CLI, and a copier `template/`.
- `teardowns/<subject>/`: one git repo each, rendered from the template, depending on the kit as an editable path dependency. Corpus is gitignored.

That teardown stays where it is; it is the reference implementation the kit was extracted from, not a migration target.

## Consequences
Kit changes reach teardowns by editable install (code) and `copier update` (conventions). Subject-specific providers live in the teardown repo and plug in through the registry without touching the kit.

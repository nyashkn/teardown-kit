# 0001. Layout: one kit, one repo holding all teardowns

- Status: accepted
- Date: 2026-11-30

## Context
An earlier private credit-decisioning teardown worked, but its harvest, evidence and gate scripts live inside one subject. Teardowns of this shape will recur (a real-estate vendor next).

## Decision
`dev_work/product-teardowns/` is a plain folder holding:
- `teardown-kit/`: git repo, installable uv package: contracts, stage runner, provider registry, checks, CLI, and a copier `template/`.
- `teardowns/`: ONE private git repo with one folder per subject (`teardowns/<subject>/`), each rendered from the template and an independent uv project depending on the kit (git source; local path override for kit development). Corpus is gitignored. A new product is a new folder, not a new repo. (Amended 2026-12-01: first version had one repo per teardown.)

That teardown stays where it is; it is the reference implementation the kit was extracted from, not a migration target.

## Consequences
Kit changes reach teardowns by editable install (code) and `copier update` (conventions). Subject-specific providers live in the teardown repo and plug in through the registry without touching the kit.

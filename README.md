# teardown-kit

Reusable engine for evidence-graded product teardowns. Each teardown (`teardowns/<subject>/`) installs this
package and supplies a `subject.yml`; every pipeline stage is independently runnable, its provider is
swappable, and it fans out over shards.

- Design: [docs/SPEC.md](docs/SPEC.md)
- Decisions: [docs/adr/](docs/adr/)
- Surprises and learned limits: [docs/friction-log.md](docs/friction-log.md)

```bash
just setup && just ci
uv run teardown-kit providers
uv run teardown-kit run extract --provider claude_agent --in corpus-docs/ --out claims/ --shard-by source_file --workers 8
uv run teardown-kit verify claims/ --model Claim
uv run teardown-kit usage evidence/        # calls, tokens and cost per stage, from the runs themselves
```

New teardown: `uvx copier copy --trust ./template ../teardowns/<subject>`

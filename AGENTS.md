# Agent guide: teardown-kit

1. **Stage boundary = files.** A stage reads JSONL records and writes JSONL records plus a manifest. No stage calls another stage's Python. (ADR 0002)
2. **Providers are leaves.** Core never imports `teardown_kit.providers`. A provider registers itself with `@register(stage, name, inp=, out=)`. (ADR 0003)
3. **Evidence rules are not optional** (ADR 0005): vendor self-description is grade B; a blocked fetch is a gap artifact, never an absence; every claim carries `source_url` + `source_file` + a verbatim `quote`; extraction has no category field.
4. **A gate is not done until it has been shown to catch a bad case** (see `tests/test_checks.py`).
5. **Do not add limits up front.** When a limit is hit (rate, context, cost), add a line to `docs/friction-log.md` and make it a parameter. (ADR 0006)
6. Claude work: Agent SDK or a workflow script, both on the signed-in Claude Code subscription; both just have to write the stage contract files.

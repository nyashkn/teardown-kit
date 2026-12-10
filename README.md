# teardown-kit

Reusable engine for evidence-graded product teardowns. Each teardown (`teardowns/<subject>/`) installs this
package and supplies a `subject.yml`; every pipeline stage is independently runnable, its provider is
swappable, and it fans out over shards.

- Design: [docs/SPEC.md](docs/SPEC.md)
- Decisions: [docs/adr/](docs/adr/)
- Surprises and learned limits: [docs/friction-log.md](docs/friction-log.md)

The template (`template/`) is the real pipeline: `uvx copier copy --trust ./template ../teardowns/<subject>` renders a
subject whose `justfile` carries every stage below. Only `subject.yml`, `moments.yml` and `reviews.yml` are subject data;
the URL filters, flows, axis and description live in `subject.yml`, so a new subject needs no copied Python.

```bash
just setup && just ci
uv run teardown-kit providers
uv run teardown-kit run extract --provider claude_agent --in corpus-docs/ --out claims/ --shard-by source_file --workers 8
uv run teardown-kit verify claims/ --model Claim
uv run teardown-kit usage evidence/        # calls, tokens and cost per stage, from the runs themselves
uv run teardown-kit run segment --provider video_segments --in sources-video/ --out clips/ --param dry_run=true --param bank=moments.yml   # whole video vs 30 s segments: requests and estimated cost; downloads nothing
uv run teardown-kit run segment --provider video_segments --in sources-video/ --out clips/ --param out_dir=corpus/clips --param keep_video=corpus/video-full   # download once, cut 30 s clips (5 s overlap) of at most 12 MB
uv run teardown-kit run moments --provider decide_clips --in clips/ --out moments/ --param bank=moments.yml --param cache_dir=moments-cache --param cap=300   # a clip is one request with every bank question; prints the plan only until --param send=true (decide_moments does the same for Screens)
uv run teardown-kit moments pick --in moments/ --by step --top 3 --per-origin 2 --min live_ui=0.7 --out picks.jsonl   # best clips per step, with a deep link to the clip start
uv run teardown-kit moments pick --in moments/ --by step --top 3 --frames --param bank=moments.yml --param cache_dir=moments-cache --param send=true --out best.jsonl   # then a frame a second inside each pick, judged, the best one per clip
uv run teardown-kit run frames --provider video_frames --in sources-video/ --out frames/ --param out_dir=corpus/screens --param every=5 --param height=720   # frames on a clock (`every=auto` = 6), not only at scene changes

# the subject-data commands (template recipes wrap them)
uv run teardown-kit seeds subject.yml --out evidence/seeds
uv run teardown-kit merge-seeds --subject subject.yml --evidence evidence          # harvest.include/exclude rules
uv run teardown-kit merge-screens --in evidence/screens-capture --in evidence/screens-video --out evidence/screens-raw
uv run teardown-kit flows --subject subject.yml --evidence evidence               # per-flow candidates for the briefs
uv run teardown-kit check-brief briefs/teacher.md --evidence evidence
uv run teardown-kit gates --evidence evidence                                     # MECE, every claim set grounded, lineage -> gates.json
uv run teardown-kit decisions validate --in out/replicate/decisions.jsonl --claims evidence --lenses lenses

# the claim lens and the app-store pass are ordinary stages
uv run teardown-kit run judge_claims --provider decide_claims --in evidence/claims-dedup --out evidence/judge-claims --param subject_file=subject.yml --param blocks=evidence/blocks --param lenses=lenses --param cache_dir=evidence/judge-claims-cache --param only=all --param judge=a --param send=true --param cap_usd=0.25
uv run teardown-kit run reviews --provider itunes --in evidence/seeds --out evidence/reviews-3p/itunes --shard-by id
uv run teardown-kit run themes --provider keywords --in evidence/reviews-3p/itunes --out evidence/reviews-tagged/itunes --param rules=reviews.yml
```

Comparing finished teardowns (jobs, decision grid, merged backlog, whitespace, a re-weighting page): `uvx copier copy --trust ./template-cross ../cross-<name>`
or `uv run teardown-kit cross init DEST --name ...`, then [docs/cross-guide.md](docs/cross-guide.md) ([ADR 0011](docs/adr/0011-cross-product-contracts.md)).

Process (the order and its gates): [docs/process.md](docs/process.md). Contracts and their legacy loaders:
[ADR 0010](docs/adr/0010-decisions-reviews-briefs.md). The claim-lens bank is
`src/teardown_kit/prompts/decide_claims.yml`; the decisions prompt is `src/teardown_kit/prompts/decisions.md`.

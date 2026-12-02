"""CLI: providers | run | verify | seeds | dedupe | usage | gate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from teardown_kit import dedupe, gates, registry, runner, subject, usage
from teardown_kit.contracts import MODELS, Assignment, Block, Claim, Manifest


def _kv(items: list[str]) -> dict:
    return dict(i.split("=", 1) for i in items)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="teardown-kit")
    ap.add_argument(
        "--plugin", action="append", default=[], help="module that registers providers"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("providers")
    r = sub.add_parser("run")
    r.add_argument("stage")
    r.add_argument("--provider", required=True)
    r.add_argument("--in", dest="in_dir", required=True, type=Path)
    r.add_argument("--out", dest="out_dir", required=True, type=Path)
    r.add_argument("--shard-by")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--param", action="append", default=[])
    r.add_argument("--force", action="store_true")
    sd = sub.add_parser("seeds", help="subject.yml -> seeds.jsonl")
    sd.add_argument("subject", type=Path)
    sd.add_argument("--out", required=True, type=Path)
    v = sub.add_parser("verify")
    v.add_argument("dir", type=Path)
    v.add_argument("--model", required=True, choices=sorted(MODELS))
    d = sub.add_parser("dedupe", help="fold claims with the same normalised quote")
    d.add_argument("--in", dest="in_dir", required=True, type=Path)
    d.add_argument("--out", dest="out_dir", required=True, type=Path)
    d.add_argument("--dups", type=Path, help="sidecar jsonl (default OUT.dups.jsonl)")
    u = sub.add_parser(
        "usage", help="sum recorded calls, tokens and cost over stage dirs"
    )
    u.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="evidence root, stage dir(s) or usage.json file(s)",
    )
    u.add_argument("--json", action="store_true")
    g = sub.add_parser("gate", help="run a gate; non-zero exit on failure")
    g.add_argument("gate", choices=["mece"])
    g.add_argument("--claims", required=True, type=Path)
    g.add_argument("--blocks", required=True, type=Path)
    g.add_argument("--assign", required=True, type=Path)
    g.add_argument(
        "--exclude-unmapped",
        type=Path,
        metavar="OFFAXIS_DIR",
        help="gate only claims the classifier placed on a block; write the 'unmapped' (off-axis) claims to this dir",
    )
    g.add_argument("--max-share", type=float, default=0.40)
    g.add_argument("--min-count", type=int, default=3)
    g.add_argument("--min-blocks", type=int, default=8)
    g.add_argument("--max-blocks", type=int, default=12)
    a = ap.parse_args(argv)
    registry.load_plugins(a.plugin)

    if a.cmd == "providers":
        for p in registry.all_providers():
            print(
                f"{p.stage:10} {p.name}@{p.version}  {p.inp.__name__} -> {p.out.__name__}"
            )
        return 0
    if a.cmd == "usage":
        files = usage.find(a.paths)
        if not files:
            print(
                "no usage.json found (stages record usage from this kit version on)",
                file=sys.stderr,
            )
            return 1
        rows = usage.summarize(files)
        print(json.dumps(rows, indent=2) if a.json else usage.format_table(rows))
        return 0
    if a.cmd == "seeds":
        seeds = subject.seeds_from_subject(a.subject.read_text())
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "seeds.jsonl").write_text(
            "".join(s.model_dump_json() + "\n" for s in seeds)
        )
        print(f"{len(seeds)} seeds -> {a.out / 'seeds.jsonl'}")
        return 0
    if a.cmd == "dedupe":
        claims = runner.read_records(a.in_dir, Claim)
        kept, dups = dedupe.dedupe(claims)
        a.out_dir.mkdir(parents=True, exist_ok=True)
        (a.out_dir / "all.jsonl").write_text(
            "".join(c.model_dump_json() + "\n" for c in kept)
        )
        (a.out_dir / "all.manifest.json").write_text(
            Manifest(
                stage="dedupe",
                provider="builtin@1",
                shard="all",
                params_sha="",
                input_sha="",
                n_in=len(claims),
                n_out=len(kept),
            ).model_dump_json(indent=2)
        )
        side = a.dups or a.out_dir.with_name(a.out_dir.name + ".dups.jsonl")
        side.write_text("".join(json.dumps(d) + "\n" for d in dups))
        print(
            f"{len(claims)} claims -> {len(kept)} kept, {len(dups)} groups folded -> {side}"
        )
        return 0
    if a.cmd == "gate":
        claims = runner.read_records(a.claims, Claim)
        asg = runner.read_records(a.assign, Assignment)
        if a.exclude_unmapped:
            off = {x.claim_id for x in asg if x.block_id == "unmapped"}
            a.exclude_unmapped.mkdir(parents=True, exist_ok=True)
            (a.exclude_unmapped / "all.jsonl").write_text(
                "".join(c.model_dump_json() + "\n" for c in claims if c.id in off)
            )
            print(
                f"excluded {len(off)} of {len(claims)} claims as off-axis -> {a.exclude_unmapped}"
            )
            claims = [c for c in claims if c.id not in off]
            asg = [x for x in asg if x.claim_id not in off]
        rep = gates.mece(
            [c.id for c in claims],
            runner.read_records(a.blocks, Block),
            asg,
            max_share=a.max_share,
            min_count=a.min_count,
            block_range=(a.min_blocks, a.max_blocks),
        )
        print(f"mece {'PASS' if rep.ok else 'FAIL'}  claims={len(claims)}")
        for b, n in rep.per_block.items():
            print(f"  {b:40} {n:5}  {n / max(1, len(claims)):.2f}")
        for f in rep.fails:
            print(f"FAIL {f}")
        for w in rep.advisory:
            print(f"note {w}")
        return 0 if rep.ok else 1
    if a.cmd == "verify":
        print(f"{runner.verify(a.dir, MODELS[a.model])} {a.model} records valid")
        return 0
    ms = runner.run_stage(
        a.stage,
        a.provider,
        a.in_dir,
        a.out_dir,
        shard_by=a.shard_by,
        workers=a.workers,
        params=_kv(a.param),
        force=a.force,
    )
    for m in ms:
        print(f"{m.status:7} {m.shard}  in={m.n_in} out={m.n_out} {m.error or ''}")
    return 1 if any(m.status == "failed" for m in ms) else 0


if __name__ == "__main__":
    sys.exit(main())

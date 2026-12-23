"""CLI: providers | run | verify | seeds | merge-seeds | dedupe | merge-screens | gate | gates | flows |
check-brief | decisions | usage | moments | site | cross | money | releases."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from teardown_kit import (
    briefs,
    decisions,
    dedupe,
    flows,
    funnel,
    gates,
    moments,
    registry,
    runner,
    subject,
    usage,
)
from teardown_kit.contracts import (
    MODELS,
    Assignment,
    Block,
    Claim,
    Manifest,
    Moment,
    Screen,
    Seed,
)
from teardown_kit.cross import cli as cross_cli
from teardown_kit.cross import money_cli
from teardown_kit.releases import cli as releases_cli
from teardown_kit.site import cli as site_cli


def _kv(items: list[str]) -> dict:
    return dict(i.split("=", 1) for i in items)


def _claims(evidence: Path) -> list[Claim]:
    """Every claim the subject holds, from any of the claim dirs the kit knows."""
    out: dict[str, Claim] = {}
    for d in gates.claim_dirs(evidence):
        out.update({c.id: c for c in runner.read_records(d, Claim)})
    return list(out.values())


def _assignments(evidence: Path) -> list[Assignment]:
    out: list[Assignment] = []
    for d in gates.assign_dirs(evidence):
        out += runner.read_records(d, Assignment)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="teardown-kit")
    ap.add_argument(
        "--plugin", action="append", default=[], help="module that registers providers"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    site_cli.register(sub)
    cross_cli.register(sub)
    money_cli.register(sub)
    releases_cli.register(sub)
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
    ms = sub.add_parser(
        "merge-seeds",
        help="seeds + discover -> harvest-in (URL rules live in subject.yml)",
    )
    ms.add_argument("--subject", type=Path, default=Path("subject.yml"))
    ms.add_argument("--evidence", type=Path, default=Path("evidence"))
    v = sub.add_parser("verify")
    v.add_argument("dir", type=Path)
    v.add_argument("--model", required=True, choices=sorted(MODELS))
    d = sub.add_parser("dedupe", help="fold claims with the same normalised quote")
    d.add_argument("--in", dest="in_dir", required=True, type=Path)
    d.add_argument("--out", dest="out_dir", required=True, type=Path)
    d.add_argument("--dups", type=Path, help="sidecar jsonl (default OUT.dups.jsonl)")
    msc = sub.add_parser(
        "merge-screens", help="fold captured screens and video frames by sha256"
    )
    msc.add_argument("--in", dest="in_dirs", action="append", required=True, type=Path)
    msc.add_argument("--out", dest="out_dir", required=True, type=Path)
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
    ga = sub.add_parser(
        "gates", help="every deterministic gate over evidence/ -> gates.json"
    )
    ga.add_argument("--evidence", type=Path, default=Path("evidence"))
    ga.add_argument("--out", type=Path, help="default <evidence>/gates.json")
    fl = sub.add_parser(
        "flows", help="per-flow candidate claims and screens -> evidence/flows"
    )
    fl.add_argument("--subject", type=Path, default=Path("subject.yml"))
    fl.add_argument("--evidence", type=Path, default=Path("evidence"))
    fl.add_argument("--out", dest="out_dir", type=Path, default=Path("evidence/flows"))
    fl.add_argument("--frames", type=Path, default=Path("evidence/screens-video"))
    cb = sub.add_parser(
        "check-brief",
        help="a flow brief against the evidence (claim ids, screens, stamps)",
    )
    cb.add_argument("brief", type=Path)
    cb.add_argument("--evidence", type=Path, default=Path("evidence"))
    cb.add_argument("--root", type=Path, default=Path("."))
    cb.add_argument("--min-screens", type=int, default=10)
    dc = sub.add_parser("decisions", help="the Decision catalogue")
    dcs = dc.add_subparsers(dest="decisions_cmd", required=True)
    dv = dcs.add_parser("validate", help="validate a catalogue in any legacy layout")
    dv.add_argument("--in", dest="in_path", required=True, type=Path)
    dv.add_argument("--claims", type=Path, default=Path("evidence"))
    dv.add_argument("--lenses", type=Path, default=Path("lenses"))
    dv.add_argument("--root", type=Path, default=Path("."))
    dv.add_argument(
        "--rows-range",
        metavar="MIN-MAX",
        help="required row count, e.g. 40-80 (default: no limit)",
    )
    mo = sub.add_parser("moments", help="work with Moment records")
    mos = mo.add_subparsers(dest="moments_cmd", required=True)
    pk = mos.add_parser("pick", help="best moments per value of a bank question")
    pk.add_argument("--in", dest="in_dir", required=True, type=Path)
    pk.add_argument(
        "--by", required=True, help="the bank question to group by, e.g. step"
    )
    pk.add_argument("--top", type=int, default=3, help="picks per value")
    pk.add_argument(
        "--min-gap",
        type=float,
        default=20.0,
        help="seconds between picks from one video",
    )
    pk.add_argument(
        "--per-origin",
        type=int,
        help="most picks one origin may supply per value; below --top, so both origins can appear",
    )
    pk.add_argument(
        "--min",
        action="append",
        default=[],
        metavar="QUESTION=P",
        help="keep moments whose numeric answer to QUESTION is at least P, e.g. live_ui=0.7",
    )
    pk.add_argument("--out", type=Path, help="JSONL file (default: stdout)")
    pk.add_argument(
        "--frames",
        action="store_true",
        help="second pass over the picked clips: a frame every --every seconds inside each, judged with the same "
        "bank, then the best frame per clip by the product of --rank. Needs --param bank=... cache_dir=... "
        "send=true (without send=true it prints the plan and stops)",
    )
    pk.add_argument("--every", type=float, default=1.0, help="seconds between frames")
    pk.add_argument(
        "--rank",
        default="legible,live_ui",
        help="noul questions whose product picks the best frame",
    )
    pk.add_argument(
        "--work", type=Path, help="directory for the frame pass (default <in>.frames)"
    )
    pk.add_argument(
        "--param",
        action="append",
        default=[],
        help="k=v for the frame pass's decide_moments (bank, cache_dir, send, cap, escalate_to, ...)",
    )
    a = ap.parse_args(argv)
    registry.load_plugins(a.plugin)

    if a.cmd in ("site", "cross", "money", "releases"):
        return a.func(a)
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
        home = subject.context(a.subject.read_text())["homepage"]
        root = a.out.with_name("seeds-root") / "seeds.jsonl"  # what `discover` maps
        if home and not root.exists():
            root.parent.mkdir(exist_ok=True)
            seed = Seed(id=subject.seed_id(home), url=home)
            root.write_text(seed.model_dump_json() + "\n")
        return 0
    if a.cmd == "merge-seeds":
        spec = yaml.safe_load(a.subject.read_text()) or {}
        known: dict[str, Seed] = {
            x.id: x for x in subject.seeds_from_subject(a.subject.read_text())
        }
        for d in ("seeds", "discover"):
            for f in sorted((a.evidence / d).glob("*.jsonl")):
                for ln in f.read_text().splitlines():
                    if ln.strip():
                        x = Seed.model_validate_json(ln)
                        known.setdefault(x.id, x)
        seeds = list(known.values())
        rules = spec.get("harvest") or {}
        pages, llms = subject.harvest(seeds, rules.get("include"), rules.get("exclude"))
        for name, recs in (("harvest-in", pages), ("harvest-llms", llms)):
            (a.evidence / name).mkdir(parents=True, exist_ok=True)
            (a.evidence / name / "seeds.jsonl").write_text(
                "".join(x.model_dump_json() + "\n" for x in recs)
            )
        print(
            f"{len(pages)} pages -> {a.evidence / 'harvest-in'}, {len(llms)} llms -> {a.evidence / 'harvest-llms'}"
        )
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
    if a.cmd == "merge-screens":
        recs = [
            s for d in a.in_dirs if d.exists() for s in runner.read_records(d, Screen)
        ]
        kept, folded, gaps = dedupe.screens(recs)
        a.out_dir.mkdir(parents=True, exist_ok=True)
        (a.out_dir / "all.jsonl").write_text(
            "".join(s.model_dump_json() + "\n" for s in [*kept, *gaps])
        )
        (a.out_dir / "all.manifest.json").write_text(
            Manifest(
                stage="merge-screens",
                provider="builtin@1",
                shard="all",
                params_sha="",
                input_sha="",
                n_in=len(recs),
                n_out=len(kept) + len(gaps),
            ).model_dump_json(indent=2)
        )
        (a.out_dir / "folded.jsonl").write_text(
            "".join(json.dumps(d) + "\n" for d in folded)
        )
        print(
            f"{len(recs)} screens -> {len(kept)} kept, {len(folded)} folded, {len(gaps)} gap records -> {a.out_dir}"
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
    if a.cmd == "gates":
        rep = gates.evidence_report(a.evidence)
        out = a.out or (a.evidence / "gates.json")
        out.write_text(json.dumps(rep, indent=1))
        print(json.dumps({k: v for k, v in rep.items() if k != "mece"}, indent=1))
        print(
            f"mece {'PASS' if rep['mece']['ok'] else 'FAIL'}: {rep['mece']['fails'] or 'ok'}"
        )
        ok = (
            rep["mece"]["ok"]
            and not rep["grounded_quotes"]["ungrounded"]
            and not rep["lineage_grounded"]["failures"]
        )
        print(f"gates {'PASS' if ok else 'FAIL'} -> {out}")
        return 0 if ok else 1
    if a.cmd == "flows":
        spec = subject.context(a.subject.read_text())
        evidence = a.evidence
        blocks = {
            b.id: b
            for b in (
                runner.read_records(evidence / "blocks", Block)
                if (evidence / "blocks").exists()
                else []
            )
        }
        claims = _claims(evidence)
        asg = _assignments(evidence)
        screens = (
            runner.read_records(evidence / "screens-classified", Screen)
            if (evidence / "screens-classified").exists()
            else []
        )
        frames = runner.read_records(a.frames, Screen) if a.frames.exists() else []
        if not spec["flows"]:
            print("subject.yml has no flows", file=sys.stderr)
            return 1
        a.out_dir.mkdir(parents=True, exist_ok=True)
        for f in spec["flows"]:
            name = f if isinstance(f, str) else f.get("name")
            ids = list(blocks) if isinstance(f, str) else list(f.get("blocks") or [])
            videos = [] if isinstance(f, str) else list(f.get("videos") or [])
            body = flows.build(
                name,
                {k: blocks[k] for k in ids if k in blocks},
                claims,
                asg,
                screens,
                frames,
                videos,
                spec.get("video_origins"),
            )
            (a.out_dir / f"{name}.json").write_text(json.dumps(body, indent=1))
            print(
                f"{name}: {len(body['claims'])} claims, {len(body['screens'])} screens, "
                f"{len(body['frames'])} frames, {len(body['video_claims'])} video claims"
            )
        return 0
    if a.cmd == "check-brief":
        ev = a.evidence
        flow = json.loads((ev / "flows" / f"{a.brief.stem}.json").read_text())
        problems = briefs.check(
            a.brief.read_text(),
            claim_ids={c.id for c in _claims(ev)},
            flow=flow,
            root=a.root,
            min_screens=a.min_screens,
        )
        for p in problems:
            print(f"PROBLEM {p}")
        print(
            f"{a.brief}: {'OK' if not problems else f'{len(problems)} problems'} "
            f"| claims {len(flow.get('claims', []))} | screens {len(flow.get('screens', []))}"
        )
        return 0 if not problems else 1
    if a.cmd == "decisions":
        rows = decisions.load(a.in_path)
        claims = {c.id for c in _claims(a.claims)} if a.claims.exists() else set()
        terms = decisions.lens_ids(a.lenses) if a.lenses.exists() else None
        stages = (
            {b.id for b in runner.read_records(a.claims / "blocks", Block)}
            if (a.claims / "blocks").exists()
            else None
        )
        rng: tuple[int, int] | None = None
        if a.rows_range:
            lo, hi = a.rows_range.split("-", 1)
            rng = (int(lo), int(hi))
        problems = decisions.validate(
            rows,
            claim_ids=claims,
            terms=terms,
            root=a.root,
            stages=stages,
            rows_range=rng,
        )
        for p in problems:
            print(f"PROBLEM {p}")
        print(
            f"{len(rows)} decisions ({len({t.lens for r in rows for t in r.lens})} lenses) "
            f"problems: {len(problems) or 'none'}"
        )
        return 0 if not problems else 1
    if a.cmd == "moments":
        moms = runner.read_records(a.in_dir, Moment)
        if not any(a.by in m.answers for m in moms):
            seen = sorted({q for m in moms for q in m.answers})
            print(
                f"no moment has an answer for {a.by!r}; answered: {seen}",
                file=sys.stderr,
            )
            return 1
        rows = moments.pick(
            moms,
            a.by,
            top=a.top,
            min_gap=a.min_gap,
            per_origin=a.per_origin,
            minimums={k: float(v) for k, v in _kv(a.min).items()},
        )
        if a.frames:
            try:
                rows = funnel.refine(
                    rows,
                    a.work or a.in_dir.with_name(a.in_dir.name + ".frames"),
                    _kv(a.param),
                    every=a.every,
                    rank=tuple(a.rank.split(",")),
                )
            except ValueError as e:  # picks that are whole videos have no local file
                print(e, file=sys.stderr)
                return 1
            if rows is None:
                print(
                    "frame pass not sent: the plan is above; add --param send=true",
                    file=sys.stderr,
                )
                return 0
        text = "".join(json.dumps(r) + "\n" for r in rows)
        if a.out:
            a.out.write_text(text)
        else:
            sys.stdout.write(text)
        print(
            f"{len(rows)} {'best frames' if a.frames else 'picks'} over {len({r['value'] for r in rows})} values of {a.by!r}",
            file=sys.stderr,
        )
        return 0
    if a.cmd == "verify":
        print(f"{runner.verify(a.dir, MODELS[a.model])} {a.model} records valid")
        return 0
    ms_ = runner.run_stage(
        a.stage,
        a.provider,
        a.in_dir,
        a.out_dir,
        shard_by=a.shard_by,
        workers=a.workers,
        params=_kv(a.param),
        force=a.force,
    )
    for m in ms_:
        print(f"{m.status:7} {m.shard}  in={m.n_in} out={m.n_out} {m.error or ''}")
    return 1 if any(m.status == "failed" for m in ms_) else 0


if __name__ == "__main__":
    sys.exit(main())

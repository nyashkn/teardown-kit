"""`teardown-kit cross` commands: init | score | pack | site | check | selftest | comments | learning.

  init      scaffold a portfolio folder from the kit's `template-cross/` (copier)
  score     the ranking: write out/backlog.jsonl, or rank under another weights file or preset (nothing is written)
  pack      write out/*.md and out/*.jsonl and the findings list
  site      build the HTML site (overview, jobs, grid, backlog, re-weight, whitespace, method)
  check     data, pack and pages: every reference resolves, every score recomputes, the engine ranks as the scorer does
  selftest  break copies of the pages one defect at a time and require the check to notice each
  comments  what users say: collect | judge | build | check | selftest (see pages_cli.py)
  learning  the learning-science page: build | check

`score`, `pack` and `site` write nothing while the judgement files have a problem. See docs/cross-guide.md.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

KIT = (
    Path(__file__).resolve().parents[3]
)  # the repo root: template-cross/ sits beside src/


def register(sub) -> None:
    """Add the `cross` command to an argparse subparsers object (called by teardown_kit.cli)."""
    p = sub.add_parser(
        "cross",
        help="compare finished teardowns: jobs, decision grid, merged backlog, whitespace",
    )
    sp = p.add_subparsers(dest="cross_cmd", required=True)

    def folder(x):
        x.add_argument(
            "--portfolio",
            type=Path,
            default=Path("."),
            help="the portfolio folder (holds portfolio.toml; default .)",
        )

    i = sp.add_parser(
        "init", help="scaffold a portfolio folder (needs copier on PATH, or uvx)"
    )
    i.add_argument("dest", type=Path)
    i.add_argument("--name", required=True, help="what the comparison is called")
    i.add_argument(
        "--product",
        default="",
        help="the reader's product, in prose (empty: 'the product')",
    )
    i.add_argument(
        "--kit-path",
        default="../../teardown-kit",
        help="path from the new folder to the kit",
    )
    i.set_defaults(func=run)

    s = sp.add_parser(
        "score",
        help="the ranking; --weights/--preset rank under other weights and write nothing",
    )
    folder(s)
    s.add_argument(
        "--check",
        action="store_true",
        help="fail if out/backlog.jsonl is not what the default weights produce",
    )
    s.add_argument(
        "--weights",
        metavar="FILE",
        help="a weights file (the schema of weights.toml plus [job_override])",
    )
    s.add_argument("--preset", metavar="ID", help="a preset id from presets.toml")
    s.add_argument(
        "--print",
        dest="do_print",
        action="store_true",
        help="print the ranking instead of writing out/backlog.jsonl",
    )
    s.add_argument(
        "--types",
        action="store_true",
        help="rank the decision types instead of the backlog rows",
    )
    s.add_argument("--json", action="store_true", help="print the ranking as JSON")
    s.add_argument(
        "--top", type=int, default=None, help="with --print or --json, only the first N"
    )
    s.set_defaults(func=run)

    k = sp.add_parser("pack", help="write out/*.md, out/*.jsonl and the findings list")
    folder(k)
    k.set_defaults(func=run)

    w = sp.add_parser("site", help="build the HTML site")
    folder(w)
    w.add_argument(
        "--out", type=Path, help="output folder (default: the portfolio's [paths] site)"
    )
    w.set_defaults(func=run)

    c = sp.add_parser(
        "check",
        help="data, pack and pages: recompute every score and read the pages back against the evidence",
    )
    folder(c)
    c.add_argument(
        "--site",
        type=Path,
        help="the built site (default: the portfolio's [paths] site)",
    )
    c.add_argument(
        "--skip-parity",
        action="store_true",
        help="do not run the Re-weight engine under node or bun (the parity gate is then not run)",
    )
    c.set_defaults(func=run)

    t = sp.add_parser(
        "selftest",
        help="break copies of the pages one defect at a time; the check must notice every one",
    )
    folder(t)
    t.add_argument("--site", type=Path)
    t.add_argument("--skip-parity", action="store_true")
    t.set_defaults(func=run)

    from teardown_kit.cross import pages_cli

    pages_cli.register(sp, folder)


def _load(a):
    from teardown_kit.cross import validate
    from teardown_kit.cross.analysis import Analysis
    from teardown_kit.cross.portfolio import Portfolio

    an = Analysis(Portfolio.load(a.portfolio))
    return an, validate.problems(an)


def _refuse(problems: list[str]) -> int:
    print(f"{len(problems)} problems in the judgement files; nothing was written:")
    for x in problems[:60]:
        print(f"  {x}")
    return 1


def _print_table(rows: list[dict], types: bool = False) -> None:
    if types:
        print(
            f"{'rank':>4} {'id':6} {'value':>6} {'J':>5} {'E':>2} {'C':>4} {'k':>2}  name"
        )
        for r in rows:
            print(
                f"{r['rank']:>4} {r['id']:6} {r['value']:>6} {r['J']:>5} {r['E']:>2} {r['C']:>4} {r['k']:>2}  {r['name'][:60]}"
            )
    else:
        print(
            f"{'rank':>4} {'id':4} {'value':>6} {'P':>2} {'eff':>3} {'fit':>3}  {'jobs':22} title"
        )
        for r in rows:
            print(
                f"{r['rank']:>4} {r['id']:4} {r['value']:>6} P{r['priority']} {r['effort']:>3} {r['fit']:>3}  {' '.join(r['jobs']):22} {r['title'][:60]}"
            )


def run(a: argparse.Namespace) -> int:
    from teardown_kit.cross.portfolio import PortfolioError
    from teardown_kit.cross.weights import WeightsError

    try:
        return _run(a)
    except (PortfolioError, WeightsError) as e:
        print(e)
        return 1


def _run(a: argparse.Namespace) -> int:
    if a.cross_cmd == "init":
        return init(a)
    an, problems = _load(a)
    if a.cross_cmd == "check":
        return check(a, an, problems)
    if problems:
        return _refuse(problems)
    if a.cross_cmd == "score":
        return score(a, an)
    if a.cross_cmd == "pack":
        from teardown_kit.cross.pack import Pack

        files = Pack(an).write()
        c = an.model()["counts"]
        print(
            f"{an.p.out}: {c['jobs']} jobs, {c['types']} decision types ({c['decisions']} decisions), {c['backlog']} backlog rows, {c['whitespace']} whitespace items, {c['evidence_rows']} evidence rows; {len(files)} files"
        )
        return 0
    if a.cross_cmd == "site":
        from teardown_kit.cross.site import Site

        s = Site(an, a.out)
        pages = s.write()
        print(
            "site:",
            ", ".join(f"{k}.html {len(h) // 1024} KB" for k, h in pages.items()),
            f"; {len(s.figs)} pictures -> {s.out}",
        )
        if s.missing:
            print("pictures skipped (missing or svg):", len(s.missing), s.missing[:5])
        return 0
    from teardown_kit.cross.selftest import selftest

    return selftest(an, a.site, "skip" if a.skip_parity else "require")


def score(a: argparse.Namespace, an) -> int:
    custom = bool(a.weights or a.preset)
    reading = a.do_print or a.json or a.types
    if custom and not reading:
        print(
            "--weights and --preset only read: add --print or --json (the default outputs stay the default)"
        )
        return 2
    if reading:
        rows = an.ranking(an.load_weights(a.weights, a.preset), a.types, a.top)
        print(
            json.dumps(rows, ensure_ascii=False, indent=1)
        ) if a.json else _print_table(rows, a.types)
        return 0
    rows = an.backlog_rows()
    text = an.backlog_jsonl(rows)
    f = an.p.out / "backlog.jsonl"
    if a.check:
        ok = f.exists() and f.read_text() == text
        print(
            "backlog.jsonl reproduces"
            if ok
            else "backlog.jsonl DIFFERS from the recomputation"
        )
        return 0 if ok else 1
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    print(f"wrote {f}: {len(rows)} rows")
    _print_table(an.ranking(an.W, top=12))
    return 0


def check(a: argparse.Namespace, an, data_problems: list[str]) -> int:
    from teardown_kit.cross.check import check as check_site

    if data_problems:
        print(f"{len(data_problems)} problems in the judgement files:")
        for x in data_problems[:60]:
            print(f"  {x}")
        return 1
    problems, notes = check_site(an, a.site, "skip" if a.skip_parity else "require")
    for n in notes:
        print(f"note: {n}")
    if problems:
        print(f"{len(problems)} problems")
        for x in problems[:80]:
            print(f"  {x}")
        return 1
    m = an.model()["counts"]
    print(
        f"site ok: {m['jobs']} jobs, {m['types']} types, {m['backlog']} backlog rows, {m['evidence_rows']} evidence rows; scores recomputed from the pages; out/ is what the pack writes"
    )
    return 0


def init(a: argparse.Namespace) -> int:
    """Scaffold with the kit's copier template. copier is the repo's templating tool (see template/), so this only calls it."""
    template = KIT / "template-cross"
    if not template.is_dir():
        print(f"{template} not found: `cross init` runs from a checkout of the kit")
        return 1
    exe = (
        ["copier"]
        if shutil.which("copier")
        else ["uvx", "copier"]
        if shutil.which("uvx")
        else None
    )
    if exe is None:
        print("copier is needed: `uv tool install copier` (or have uvx on PATH)")
        return 1
    cmd = [
        *exe,
        "copy",
        "--trust",
        "--defaults",
        "-d",
        f"portfolio_name={a.name}",
        "-d",
        f"product_name={a.product}",
        "-d",
        f"kit_path={a.kit_path}",
        str(template),
        str(a.dest),
    ]
    return subprocess.run(cmd, check=False).returncode

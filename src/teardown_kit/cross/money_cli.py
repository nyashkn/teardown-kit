"""`teardown-kit money` commands: check | build.

check  --subject DIR     the mechanical rules on one teardown's money/money.toml
check  --portfolio DIR   every subject's money.toml and data/playbooks.toml
build  --portfolio DIR   money.html and playbooks.html into the portfolio's site folder
"""

from __future__ import annotations

import argparse
from pathlib import Path


def register(sub) -> None:
    """Add the `money` command to an argparse subparsers object (called by teardown_kit.cli)."""
    p = sub.add_parser(
        "money", help="how each product makes money, and the playbooks worth copying"
    )
    sp = p.add_subparsers(dest="money_cmd", required=True)
    c = sp.add_parser("check", help="the mechanical rules; exit 1 on any problem")
    g = c.add_mutually_exclusive_group()
    g.add_argument("--subject", type=Path, help="one teardown folder")
    g.add_argument(
        "--portfolio", type=Path, default=Path("."), help="the portfolio folder"
    )
    c.set_defaults(func=run)
    b = sp.add_parser("build", help="write money.html and playbooks.html")
    b.add_argument(
        "--portfolio", type=Path, default=Path("."), help="the portfolio folder"
    )
    b.add_argument(
        "--out", type=Path, help="output folder (default: the portfolio's [paths] site)"
    )
    b.set_defaults(func=run)


def run(a: argparse.Namespace) -> int:
    from teardown_kit.cross.portfolio import Portfolio, PortfolioError

    try:
        if a.money_cmd == "build":
            return build(Portfolio.load(a.portfolio), a.out)
        return check(a)
    except PortfolioError as e:
        print(e)
        return 1


def check(a: argparse.Namespace) -> int:
    from teardown_kit.cross import money
    from teardown_kit.cross.portfolio import Portfolio

    if a.subject:
        if not a.subject.is_dir():
            print(f"{a.subject} is not a folder")
            return 1
        subjects = [money.load_subject(a.subject)]
        problems = [*subjects[0].missing, *subjects[0].errors]
    else:
        r = money.load(Portfolio.load(a.portfolio))
        subjects, problems = r.subjects, [*r.missing, *r.errors]
    if problems:
        print(f"{len(problems)} problems")
        for x in problems:
            print(f"  {x}")
        return 1
    read = [s.money for s in subjects if s.money]
    print(
        f"money ok: {len(read)} subjects, {sum(len(m.flow) for m in read)} flows, {sum(len(m.fact) for m in read)} facts, "
        f"{sum(len(m.lever) for m in read)} levers, {sum(len(s.claims) for s in subjects)} claims grounded"
    )
    return 0


def build(p, out: Path | None) -> int:
    from teardown_kit.cross import moneypages

    pages, report = moneypages.build(p)
    if not pages:
        print("no subject has money/money.toml yet; nothing to build")
        return 1
    out = out or p.site
    out.mkdir(parents=True, exist_ok=True)
    for k, h in pages.items():
        (out / f"{k}.html").write_text(h)
    if "playbooks" not in pages:
        (out / "playbooks.html").unlink(missing_ok=True)
    for x in report.missing if report else []:
        print(f"missing: {x}")
    print("built:", ", ".join(f"{out / k}.html" for k in pages))
    index = out / "index.html"
    if index.is_file() and any(
        f'href="{k}.html"' not in index.read_text() for k in pages
    ):
        print("the other pages do not link these yet: run `teardown-kit cross site`")
    return 0

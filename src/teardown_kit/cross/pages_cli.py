"""`teardown-kit cross comments` and `teardown-kit cross learning`: two pages built from data the portfolio holds.

comments collect apps|search|pages|video [product ...]   network: gather comments into <portfolio>/feedback/raw
comments judge run|kinds|place [--dry ...]               label and place them with decision models (costs money, cached)
comments build                                           offline: corpus, hand-check figures, rows.jsonl, feedback.html
comments check [draw|judge]                              score the hand-labelled rows and pick the judge (method.toml)
comments selftest                                        the guards of the pipeline
learning build [--relock] | check                        <portfolio>/learning/learning.html from moves.toml
"""

from __future__ import annotations

import argparse


def register(sp, folder) -> None:
    """Add both commands under `cross` (called by cross.cli); `folder` adds --portfolio to a parser."""
    c = sp.add_parser("comments", help="what users say: collect, judge, build the page")
    cs = c.add_subparsers(dest="comments_cmd", required=True)

    def add(name, help_):
        x = cs.add_parser(name, help=help_)
        folder(x)
        x.set_defaults(func=run_comments)
        return x

    g = add("collect", "network: gather comments")
    g.add_argument("step", choices=["apps", "search", "pages", "video"])
    g.add_argument("products", nargs="*", help="only these product keys")
    j = add("judge", "label comments with OpenRouter decision models")
    j.add_argument(
        "pass_", metavar="run|kinds|place", choices=["run", "kinds", "place"]
    )
    j.add_argument("--model")
    j.add_argument("--set", default="choice", choices=["choice", "noul"])
    j.add_argument(
        "--ids", help="JSONL of {product,id} to label instead of the whole corpus"
    )
    j.add_argument("--limit", type=int)
    j.add_argument(
        "--dry",
        action="store_true",
        help="print the count and an estimate; send nothing",
    )
    add("build", "offline: corpus, hand-check figures, rows.jsonl and feedback.html")
    k = add("check", "score the hand-labelled rows -> method.toml, agreement.json")
    k.add_argument("step", nargs="?", choices=["draw", "judge"])
    add("selftest", "the guards of the pipeline")

    m = sp.add_parser(
        "learning", help="what to copy in learning science: build or check the page"
    )
    ms = m.add_subparsers(dest="learning_cmd", required=True)
    for name, help_ in (
        ("build", "write learning.html and lock.json"),
        ("check", "fail if they are not what the files produce"),
    ):
        x = ms.add_parser(name, help=help_)
        folder(x)
        x.set_defaults(func=run_learning)
        if name == "build":
            x.add_argument(
                "--relock",
                action="store_true",
                help="accept the cited decisions' current titles",
            )


def run_comments(a: argparse.Namespace) -> int:
    from teardown_kit.cross.comments import check, corpus, judge, page, selftest

    if a.comments_cmd == "selftest":
        selftest.main()
        return 0
    here = a.portfolio / "feedback"
    if not here.is_dir():
        print(f"{here} not found: it holds sources.toml, taxonomy.md and raw/")
        return 1
    if a.comments_cmd == "collect":
        if a.step == "apps":
            from teardown_kit.cross.comments import collect

            collect.main(here, set(a.products))
        elif a.step == "search":
            from teardown_kit.cross.comments import discover

            discover.main(here, set(a.products))
        elif a.step == "video":
            from teardown_kit.cross.comments import video

            video.main(here, set(a.products))
        else:
            from teardown_kit.cross.comments import web

            web.main(here)
    elif a.comments_cmd == "judge":
        judge.main(here, a.pass_, a.model, a.set, a.ids, a.limit, a.dry)
    elif a.comments_cmd == "check":
        {"draw": check.draw, "judge": check.judge_rows, None: check.evaluate}[a.step](
            here
        )
    else:
        selftest.main()
        corpus.main(here)
        if (
            here / "method.toml"
        ).exists():  # "0 to send": every comment has its cached answer
            judge.main(here, "run", dry=True)
            judge.main(here, "kinds", dry=True)
        if (here / "hand.tsv").exists():
            check.evaluate(here)
        page.main(here)
    return 0


def run_learning(a: argparse.Namespace) -> int:
    from teardown_kit.cross import learning
    from teardown_kit.cross.portfolio import PortfolioError

    try:
        return learning.main(
            a.portfolio, getattr(a, "relock", False), a.learning_cmd == "check"
        )
    except PortfolioError as e:
        print(e)
        return 1

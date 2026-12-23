"""CLI: releases init | label | diff | graph | build | check | cross."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from teardown_kit import registry
from teardown_kit.cross.portfolio import Portfolio, PortfolioError
from teardown_kit.cross.shell import nav_for
from teardown_kit.releases import audit, cross, label, treepage
from teardown_kit.releases.build import build, portfolio_ids
from teardown_kit.releases.data import (
    STATES,
    Product,
    ReleasesError,
    check_data,
    check_log,
)
from teardown_kit.releases.graph import (
    JUDGES,
    answers,
    graph,
    need_features,
    settled,
)

STARTERS = {
    "config.toml": """# What the two decision models and the page need to know about this product. The capabilities are not listed here:
# every product is filed on the shared tree (teardown-kit/src/teardown_kit/releases/tree.toml).
[product]
name = "{name}"
about = ""  # one phrase for the models, e.g. "an AI exam creation and grading platform"

[source]
short = "the vendor's own release notes"  # "From ...:" under the page title
about = ""  # where the log comes from, shown on the method tab
caveats = []  # extra "read with care" lines, e.g. gaps in the harvest

# key = [label, who it is]. 'all' (everyone or not said) is added by the kit.
[users]
teacher = ["Teacher", "A teacher or instructor gets the change"]
student = ["Student", "A student gets the change"]
""",
    "features.tsv": "# One row per feature, written after the first `releases label`. key: branch.area (the area is one feature) or\n"
    "# branch.area.leaf, from tree.toml; users: config user keys; jobs, backlog: ids of the portfolio's jobs.toml and\n"
    "# backlog.toml (comma separated, may be empty).\n"
    "key\tusers\tjobs\tbacklog\tname\twhat\n",
    "edges.tsv": "# Links between feature keys, e.g. author.item<TAB>feeds<TAB>score.auto. Drawn on the map tab (hidden while empty).\nfrom\trel\tto\n",
    "overrides.tsv": "# Hand corrections, always final. field: cap (a tree area) | persona | type | feature | move (added, extended,\n"
    "# improved, fixed, removed, routine). id: a bullet id from `releases diff`.\nid\tfield\tvalue\n",
    "hand.tsv": "# Bullets labelled by hand BEFORE reading the judges, to measure them. cap: a tree area.\nid\tcap\tpersona\ttype\n",
    "milestones.tsv": "# Optional. Cards on the story tab. cap: a tree area; ids: bullet ids, comma separated.\ncap\tids\ttitle\n",
    "eras.tsv": "# Optional. Periods of the story tab, dates YYYY-MM-DD.\nfrom\tto\tname\tabout\n",
}


def register(sub) -> None:
    """Add the `releases` command to an argparse subparsers object (called by teardown_kit.cli)."""
    p = sub.add_parser(
        "releases",
        help="a vendor's change log over time, per product and across products",
    )
    sp = p.add_subparsers(dest="releases_cmd", required=True)

    def add(name: str, text: str, subject: bool = True):
        x = sp.add_parser(name, help=text)
        x.set_defaults(func=run)
        if subject:
            x.add_argument(
                "--subject",
                type=Path,
                default=Path("."),
                help="the teardown folder (holds releases/)",
            )
            x.add_argument(
                "--portfolio",
                type=Path,
                help="default: cross-product beside the subject",
            )
        return x

    add("init", "write commented starter data files into <subject>/releases")
    x = add("label", "ask two decision models about every bullet (paid, cached)")
    x.add_argument(
        "--cap",
        type=float,
        default=0.30,
        help="most USD ever spent on this log (cache included)",
    )
    x.add_argument("--dry", action="store_true", help="print the plan, spend nothing")
    x = add(
        "audit",
        "file a sample of lines again, blind, with another model (paid, cached)",
    )
    x.add_argument(
        "--round",
        type=int,
        required=True,
        help="1, 2, ...: a round never takes an earlier round's lines",
    )
    x.add_argument("--n", type=int, default=30, help="lines to sample (default 30)")
    x.add_argument(
        "--cap",
        type=float,
        default=1.0,
        help="most USD ever spent on this log (cache included)",
    )
    x.add_argument("--dry", action="store_true", help="print the plan, spend nothing")
    add("diff", "how the judges compare: agreement, hand sample, every disagreement")
    add("graph", "print the feature states")
    add("build", "write releases/releases.html and graph.json")
    add("check", "log lines verbatim in raw/, data files consistent")
    x = add("cross", "write the portfolio's releases.html", subject=False)
    x.add_argument(
        "--portfolio",
        type=Path,
        default=Path("."),
        help="the portfolio folder (default .)",
    )
    x.add_argument(
        "--subjects-root",
        type=Path,
        help="folder of teardowns (default: beside the portfolio)",
    )


def run(a: argparse.Namespace) -> int:
    try:
        return globals()[f"cmd_{a.releases_cmd}"](a)
    except (ReleasesError, PortfolioError) as e:
        print(f"releases: {e}")
        return 1


def cmd_init(a) -> int:
    folder = a.subject.resolve() / "releases"
    (folder / "raw").mkdir(parents=True, exist_ok=True)
    for name, text in STARTERS.items():
        f = folder / name
        if f.exists():
            print(f"kept  {f}")
            continue
        f.write_text(text.replace("{name}", a.subject.resolve().name))
        print(f"wrote {f}")
    return 0


def _ask(p: Product, requests: list, cap: float, dry: bool) -> None:
    registry.load_plugins(["teardown_kit.providers.decide_releases"])
    provider = registry.get("judge_releases", "decide_releases")
    try:
        provider.fn(
            requests,
            {"cache": p.folder / "judgments.jsonl.gz", "cap_usd": cap, "send": not dry},
        )
    except registry.DryRun:
        pass


def _unanswered(missing: list[str], what: str) -> None:
    if missing:
        raise ReleasesError(
            f"{len(missing)} bullets still have no {what} answer (cap reached or requests failed): run `label` again"
        )


def cmd_label(a) -> int:
    p = Product.load(a.subject)
    print("first pass: capability, user, kind of change")
    _ask(p, label.first_pass(p), a.cap, a.dry)
    rows, missing = settled(p)
    if a.dry and missing:
        print(
            "second pass (features, widening) is planned once the first pass is answered"
        )
        return 0
    _unanswered(missing, "first pass")
    if not p.features:
        print(
            f"first pass done. Write {p.folder / 'features.tsv'}, then run `releases label` again."
        )
        return 0
    need_features(p, rows)
    print("second pass: feature, widening")
    _ask(p, label.second_pass(p, rows), a.cap, a.dry)
    if not a.dry:
        fa, fb = answers(p, "feat")
        _unanswered(
            [
                x["id"]
                for x in rows
                if x["type"] != "routine"
                and ("w" not in fa.get(x["id"], {}) or "w" not in fb.get(x["id"], {}))
            ],
            "second pass",
        )
    return 0


def cmd_audit(a) -> int:
    p = Product.load(a.subject)
    rows = audit.sample(p, a.round, a.n)
    if rows:
        _ask(p, audit.requests(p, rows, a.round), a.cap, a.dry)
    if not a.dry:
        n, differs = audit.write(p, rows, a.round)
        print(f"{p.slug}: round {a.round}, {n} lines sampled, {differs} differ")
    return 0


def cmd_diff(a) -> int:
    p = Product.load(a.subject)
    ja, jb = answers(p, "log")
    ids = [b["id"] for b in p.bullets if b["id"] in ja and b["id"] in jb]
    if not ids:
        raise ReleasesError("nothing labelled yet: run `releases label`")
    fields = (("c", "cap"), ("p", "persona"), ("t", "type"))
    for f, n in fields:
        print(
            n,
            "judges agree",
            round(sum(ja[i].get(f) == jb[i].get(f) for i in ids) / len(ids), 3),
        )
    hand = p.rows("hand.tsv")
    for m, got in zip(JUDGES, (ja, jb)):
        for f, n in fields:
            if hand:
                bad = [
                    (r["id"], got.get(r["id"], {}).get(f))
                    for r in hand
                    if got.get(r["id"], {}).get(f) != r[n]
                ]
                print(m, n, f"{len(hand) - len(bad)}/{len(hand)}", bad)
    for b in p.bullets:
        i = b["id"]
        if i not in ids:
            continue
        d = [
            f"{n}:{ja[i].get(f)}|{jb[i].get(f)}"
            for f, n in fields
            if ja[i].get(f) != jb[i].get(f)
        ]
        if d:
            fixed = [
                f"{n}={p.overrides[i, n]}" for _, n in fields if (i, n) in p.overrides
            ]
            print(
                i,
                b["date"],
                b["text"][:70].rstrip(),
                "::",
                " ".join(d),
                f"-> {' '.join(fixed)}" if fixed else "",
            )
    return 0


def cmd_graph(a) -> int:
    p = Product.load(a.subject)
    g = graph(p)
    bs = g["bullets"]
    print(dict(Counter(x["move"] for x in bs)))
    print(f"lately = from {g['since']}")
    for k, v in STATES.items():
        fs = [f for f in g["features"] if f["state"] == k]
        lately = {x["id"] for x in bs if x["date"] >= g["since"]}
        print(
            f"{v[0]} {len(fs)}:",
            " ".join(
                f"{f['key']}({len(f['ids'])}/{sum(i in lately for i in f['ids'])})"
                for f in fs
            ),
        )
    if g["empty"]:
        print("features with no change (not shown):", " ".join(g["empty"]))
    return 0


def cmd_build(a) -> int:
    p, g = build(a.subject, a.portfolio)
    c = Counter(f["state"] for f in g["features"])
    print(
        f"{p.folder / 'releases.html'}: {len(g['bullets'])} bullets, {len(g['features'])} features"
    )
    print(", ".join(f"{c[k]} {v[0].lower()}" for k, v in STATES.items()))
    if g["empty"]:
        print("features with no change (not shown):", " ".join(g["empty"]))
    return 0


def cmd_check(a) -> int:
    p = Product.load(a.subject)
    ids = portfolio_ids(a.subject.resolve(), a.portfolio)
    problems = check_log(p) + check_data(p, ids.jobs or None, ids.items or None)
    for x in problems:
        print(f"PROBLEM {x}")
    print(f"{p.slug}: {len(p.bullets)} bullets, problems: {len(problems) or 'none'}")
    return 1 if problems else 0


def cmd_cross(a) -> int:
    pf = Portfolio.load(a.portfolio)
    nav = nav_for(pf)
    nav["releases"], nav["tree"] = "Releases", "Feature tree"
    nav["method"] = nav.pop("method")
    html = cross.page(pf, nav, a.subjects_root and a.subjects_root.resolve())
    pf.site.mkdir(parents=True, exist_ok=True)
    (pf.site / "releases.html").write_text(html)
    root = a.subjects_root and a.subjects_root.resolve()
    (pf.site / "tree.html").write_text(treepage.page(pf, nav, root))
    print(
        f"{pf.site / 'releases.html'} written; run `teardown-kit cross site` to put the tab on the other pages"
    )
    return 0

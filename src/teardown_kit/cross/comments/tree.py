"""The comment topics on the shared feature tree: `feedback/tree.toml` files each topic under one `branch.area`, so
what users say sits beside what vendors ship and what is in the backlog. A topic left out is not about one feature."""

from __future__ import annotations

import json
import os
import tomllib
from collections import Counter, defaultdict
from html import escape
from pathlib import Path

from teardown_kit.releases import treepage
from teardown_kit.releases.data import AREAS, TREE, area, graphs

OTHER = "Not about one feature"
KINDS = ("complaint", "praise", "request")


def load(here: Path, tax: dict) -> dict[str, list[tuple[str, str, list[str]]]]:
    """branch name -> [(area key, area label, topics)] in tree order, topics without an area last. Empty without tree.toml."""
    f = here / "tree.toml"
    if not f.is_file():
        return {}
    where = tomllib.loads(f.read_text()).get("topics", {})
    bad = sorted(set(where) - set(tax)) + sorted(set(where.values()) - set(AREAS))
    if bad:
        raise SystemExit(f"{f}: unknown topics or areas: {', '.join(bad)}")
    by_area = defaultdict(list)
    for t in tax:
        by_area[where.get(t, "")].append(t)
    out: dict[str, list] = {}
    for key, v in AREAS.items():
        if by_area[key]:
            out.setdefault(TREE[key.split(".")[0]]["name"], []).append(
                (key, v[1], by_area[key])
            )
    if by_area[""]:
        out[OTHER] = [("", "", by_area[""])]
    return out


def shipped(portfolio) -> tuple[dict[str, list[str]], Counter]:
    """(area -> products with a feature there, area -> backlog items filed there)."""
    products: dict[str, list[str]] = defaultdict(list)
    for _, g in graphs(portfolio.root.parent, [s.path for s in portfolio.subjects]):
        for a in sorted({area(n["id"]) for n in g["nodes"] if n["kind"] == "feature"}):
            products[a].append(g["meta"]["product"])
    backlog = Counter(
        a for ref, (a, _) in treepage.filing(portfolio).items() if ":" not in ref
    )
    return products, backlog


def table(portfolio, here: Path, tree: dict, tax: dict, total: dict, cell) -> str:
    """One row per branch, area and topic: comment counts, who ships there, backlog items there."""
    products, backlog = shipped(portfolio)
    link = Path(os.path.relpath(portfolio.site / "tree.html", here)).as_posix()

    def counts(topics) -> str:
        out = ""
        for k in KINDS:
            c: Counter = Counter()
            for t in topics:
                c.update(total.get((t, k), {}))
            out += cell(c, bar=k)
        return out

    def beside(keys) -> str:
        who = sorted({p for a in keys for p in products.get(a, [])})
        n = sum(backlog[a] for a in keys)
        return (
            f'<td class="m" title="{escape(", ".join(who))}">{len(who) or "–"}</td>'
            f'<td class="m">{n or "–"}</td>'
        )

    rows = []
    for branch, areas in tree.items():
        keys = [a for a, _, _ in areas if a]
        rows.append(
            f'<tr class="tb"><th>{escape(branch)}</th>{counts([t for _, _, ts in areas for t in ts])}{beside(keys)}</tr>'
        )
        for a, label, topics in areas:
            if a:
                rows.append(
                    f'<tr class="ta"><th>{escape(label)}</th>{counts(topics)}{beside([a])}</tr>'
                )
            rows += [
                f'<tr class="tt"><th><a href="#t-{t}">{escape(tax[t]["name"])}</a></th>{counts([t])}<td></td><td></td></tr>'
                for t in topics
            ]
    return (
        '<div class="scroll"><table class="counts themes tree"><tr><th>Branch, area, topic</th><th>Complaints</th>'
        "<th>Praise</th><th>Requests</th><th>Products shipping</th><th>Our backlog</th></tr>"
        f'{"".join(rows)}</table></div><p class="note">Each topic sits under one area, by hand, so a topic that spans '
        f'two (marking covers capture and review) counts in one. <a href="{escape(link)}">The feature tree</a> has the '
        "features and backlog items.</p>"
    )


def filing_json(tree: dict) -> str:  # for the method section
    return json.dumps({a or OTHER: ts for areas in tree.values() for a, _, ts in areas})

"""What users say on the shared feature tree. Each point of a comment is placed by the judge (place.py), so a row counts
the comments about that branch, area or feature, beside what vendors ship there and what is in the backlog."""

from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from pathlib import Path

from teardown_kit.releases import treepage
from teardown_kit.releases.data import AREAS, TREE, area, graphs

from . import place

OTHER = "Not about one part"
KINDS = ("complaint", "praise", "request")
MIN_COMMENTS = 5  # a feature gets its own row from this many comments
YEARS = 8  # the curves cover this many calendar years, ending with the newest comment's
MIN_CURVE = 10  # a row is drawn from this many dated comments
DATED = re.compile(r"\d{4}-\d\d")


def tally(rows, node) -> dict[tuple[str, str], Counter]:
    """{(node, kind): {key: n}}; `node(area, feature)` names the row a point goes to, or None. A comment counts once per
    node and kind; mode 1 is where its primary point went, mode 3 any point."""
    c: dict = defaultdict(Counter)
    for r in rows:
        seen = set()
        for i, (_, k, a, f) in enumerate(r["places"]):
            n = node(a, f)
            if n is None or (n, k) in seen:
                continue
            seen.add((n, k))
            for s in ("a", r["src"]):
                c[n, k][s + "3"] += 1
                if i == 0:
                    c[n, k][s + "1"] += 1
    return c


def months(rows) -> dict[str, list]:
    """ "YYYY-MM" -> its comments, every month from January YEARS-1 years before the newest comment to that comment's month.
    A comment without a full date is in none."""
    got = defaultdict(list)
    for r in rows:
        if m := DATED.match(str(r.get("date") or "")):
            got[m[0]].append(r)
    if not got:
        return {}
    last = max(got)
    year, month = int(last[:4]) - YEARS + 1, 1
    out = {}
    while (key := f"{year}-{month:02}") <= last:
        out[key] = got.get(key, [])
        year, month = year + month // 12, month % 12 + 1
    return out


def by_area(a, _):
    return a


def by_branch(a, _):
    return TREE[a.split(".")[0]]["name"] if a else OTHER


def branches() -> dict[str, list[tuple[str, str]]]:
    """branch name -> [(area key, label)] in tree order."""
    out: dict[str, list] = {}
    for key, v in AREAS.items():
        out.setdefault(v[0], []).append((key, v[1]))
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


def features(portfolio, rows, shown) -> dict[str, dict[str, list[tuple]]]:
    """area -> topic (as on the Feature tree page) -> [(label, state, {kind: counter}, [{kind: counter} per month of
    `shown`])] for features with enough comments, most complaints first."""
    filed = treepage.filing(portfolio)
    out: dict = defaultdict(lambda: defaultdict(list))
    by_product = defaultdict(list)
    for r in rows:
        by_product[r["product"]].append(r)
    rel = place.releases(portfolio)
    for product, rs in by_product.items():
        have = place.of_product(rel, product)
        if not have:
            continue
        p, states = have
        names = {f["key"]: f["name"] for f in p.features}
        c = tally(rs, lambda _, f: f or None)
        monthly = [
            tally([r for r in ms if r["product"] == product], lambda _, f: f or None)
            for ms in shown.values()
        ]
        for f in {f for f, _ in c}:
            counts = {k: c.get((f, k), Counter()) for k in KINDS}
            if sum(v["a3"] for v in counts.values()) >= MIN_COMMENTS:
                b, a = area(f).split(".")
                _, t = filed.get(f"{p.slug}:{f}", ("", ""))
                out[area(f)][treepage.TOPICS[b][a][t] if t else "Not filed"].append(
                    (
                        f"{p.name} · {names[f]}",
                        states[f],
                        counts,
                        [at(m, f) for m in monthly],
                    )
                )
    for topics in out.values():
        for rowset in topics.values():
            rowset.sort(key=lambda x: (-x[2]["complaint"]["a1"], x[0]))
    return out


def at(c, node) -> dict[str, Counter]:
    return {k: c.get((node, k), Counter()) for k in KINDS}


def table(portfolio, here: Path, rows, vals) -> str:
    """One row per branch, area and feature: comment counts, who ships there, backlog items there."""
    products, backlog = shipped(portfolio)
    link = Path(os.path.relpath(portfolio.site / "tree.html", here)).as_posix()
    areas, whole = tally(rows, by_area), tally(rows, by_branch)
    shown = months(rows)
    feats = features(portfolio, rows, shown)
    area_months = [tally(ms, by_area) for ms in shown.values()]
    branch_months = [tally(ms, by_branch) for ms in shown.values()]
    undated = sum(1 for r in rows if not DATED.match(str(r.get("date") or "")))
    span = [datetime.strptime(m, "%Y-%m").strftime("%b %Y") for m in shown]

    def counts(c, series) -> str:
        """The three count cells: each kind's number, and its monthly counts for the curve."""
        cells = []
        for k in KINDS:
            data = " ".join(f"{i}:{vals(m[k])}" for i, m in enumerate(series) if m[k])
            cells.append(
                f'<td class="trend {k}" data-v="{vals(c.get(k, {}))}" data-t="{data}"><b>{c.get(k, {}).get("a1") or ""}</b></td>'
            )
        return "".join(cells)

    def beside(keys) -> str:
        who = sorted({p for a in keys for p in products.get(a, [])})
        n = sum(backlog[a] for a in keys)
        return (
            f'<td class="m" title="{escape(", ".join(who))}">{len(who) or "–"}</td>'
            f'<td class="m">{n or "–"}</td>'
        )

    out = []
    for branch, items in branches().items():
        out.append(
            f'<tr class="tb"><th>{escape(branch)}</th>{counts(at(whole, branch), [at(m, branch) for m in branch_months])}{beside([a for a, _ in items])}</tr>'
        )
        for a, label in items:
            out.append(
                f'<tr class="ta"><th>{escape(label)}</th>{counts(at(areas, a), [at(m, a) for m in area_months])}{beside([a])}</tr>'
            )
            for topic, rowset in sorted(feats.get(a, {}).items()):
                out.append(
                    f'<tr class="tp"><th>{escape(topic)}</th><td colspan="5"></td></tr>'
                )
                out += [
                    f'<tr class="tt"><th>{escape(name)}</th>{counts(c, series)}<td class="m">{escape(state)}</td><td></td></tr>'
                    for name, state, c, series in rowset
                ]
    out.append(
        f'<tr class="tb"><th>{OTHER}</th>{counts(at(whole, OTHER), [at(m, OTHER) for m in branch_months])}<td></td><td></td></tr>'
    )
    return (
        f'<div class="scroll"><table class="counts themes tree" data-months="{",".join(span)}" data-min="{MIN_CURVE}">'
        "<tr><th>Branch, area, topic, feature</th>"
        + "".join(
            f'<th class="yr">{k}<span><i>{span[0][-4:]}</i><i>{span[-1][-4:]}</i></span></th>'
            for k in ("Complaints", "Praise", "Requests")
        )
        + "<th>Products shipping</th><th>Our backlog</th></tr>"
        f'{"".join(out)}</table></div><p class="note">Each point of each comment was placed by a decision model, on an '
        f"area and, for the products whose releases we read, on a feature (its row shows from {MIN_COMMENTS} comments, "
        f'with its release state). <a href="{escape(link)}">The feature tree</a> has the features and backlog items.</p>'
        f'<p class="note">A curve is the comments of that kind over time, {span[0]} to {span[-1]}: a comment counts 1 in its '
        "month and half as much every three months after, as on the Feature tree. A row's three curves share one scale; rows "
        f"do not. Rows under {MIN_CURVE} dated comments have none. {undated:,} comments have no full date and are in the numbers "
        "but not the curves. We collected far more recent comments than old ones, and the products differ from year to year, "
        "so a rising line is not by itself a trend: open the quotes.</p>"
    )

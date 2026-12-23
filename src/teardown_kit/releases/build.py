"""Write `releases.html` and `graph.json` for one product from the settled labels and its data files."""

from __future__ import annotations

import calendar
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.releases.data import AREAS, MOVES, STATES, TREE, Product, area
from teardown_kit.releases.graph import JUDGES, answers, graph

TEMPLATE = (
    Path(__file__).resolve().parent.parent / "site_assets" / "releases" / "page.html"
)
MONTHS = list(calendar.month_abbr)[1:]
FULL = list(calendar.month_name)[1:]
LONG = 30  # months: a longer log is shown by quarter


@dataclass(frozen=True)
class Ids:
    """What the portfolio offers to match features to."""

    jobs: dict[str, list[str]]  # id -> [actor, name]
    items: dict[str, str]  # id -> title
    reader: str
    site: Path | None


def portfolio_ids(subject: Path, portfolio: Path | None) -> Ids:
    """Jobs and backlog of the portfolio (default: the `cross-product` folder beside the subject); empty without one."""
    root = portfolio or subject.parent / "cross-product"
    if not (root / "portfolio.toml").is_file():
        return Ids({}, {}, "", None)
    p = Portfolio.load(root)
    jobs = p.data_file("jobs.toml", required=False).get("job", [])
    items = p.data_file("backlog.toml", required=False).get("item", [])
    return Ids(
        {j["id"]: [j["actor"], j["name"]] for j in jobs},
        {i["id"]: i["title"] for i in items},
        p.cfg.get("portfolio", {}).get("product_name", ""),
        p.site,
    )


def _index(month: str) -> int:
    return int(month[:4]) * 12 + int(month[5:7]) - 1


def _month(index: int) -> str:
    return f"{index // 12}-{index % 12 + 1:02d}"


def periods(first: str, last: str, step: int) -> list[dict]:
    """Calendar periods of `step` months (1, 3 or 6) covering first..last (YYYY-MM): {from, to (exclusive), label, head}."""
    a, b = _index(first), _index(last)
    out = []
    for start in range(a - a % step, b + 1, step):
        lo, hi = max(start, a), min(start + step - 1, b)
        m0, m1 = _month(lo), _month(hi)
        short = MONTHS[int(m0[5:]) - 1]
        label = (
            f"{short} {m0[2:4]}"
            if lo == hi
            else f"{short}–{MONTHS[int(m1[5:]) - 1]} {m1[2:4]}"
        )
        head = short if step == 1 else f"Q{(start % 12) // 3 + 1}"
        out.append(
            {
                "from": _month(start) + "-01",
                "to": _month(start + step) + "-01",
                "label": label,
                "head": f"{head}<br>{m0[2:4]}",
            }
        )
    return out


def _long_date(day: str, precision: str) -> str:
    month = f"{FULL[int(day[5:7]) - 1]} {day[:4]}"
    return month if precision == "month" else f"{int(day[8:10])} {month}"


def _agreement(p: Product, bs: list[dict]) -> str:
    """How the two judges compared, for the method tab."""
    a, b = answers(p, "log")
    ids = [x["id"] for x in p.bullets]
    pct = [round(100 * sum(a[i][f] == b[i][f] for i in ids) / len(ids)) for f in "cpt"]
    out = (
        f"Two decision models ({JUDGES[0]} and {JUDGES[1]}) labelled every bullet with a capability, a kind of person and "
        f"a kind of change. They agreed on {pct[0]}%, {pct[1]}% and {pct[2]}%; where they differ a named capability beats a "
        "cross-cutting quality, a named user beats 'everyone', 'routine' beats 'improved', then the first judge, and hand "
        "overrides have the last word."
    )
    hand = p.rows("hand.tsv")
    if hand:
        right = [
            sum(j[r["id"]][f] == r[n] for r in hand)
            for j in (a, b)
            for f, n in zip("cpt", ("cap", "persona", "type"))
        ]
        out += f" On {len(hand)} bullets labelled by hand, each judge got {min(right)} to {max(right)} right on each question."
    fa, fb = answers(p, "feat")
    both = [
        x["id"]
        for x in bs
        if x["move"] != "routine"
        and "f" in fa.get(x["id"], {})
        and "f" in fb.get(x["id"], {})
    ]
    more = sum(bool(x["also"]) for x in bs)
    if more:
        out += (
            f" {more} bullets name more than one feature: each counts for every feature it names, so feature counts add "
            "up to more than the number of bullets. The extra features are a reader's judgement, not the judges'."
        )
    if both:
        out += (
            f" A second pass put each non-routine bullet into a feature inside its capability (the judges agreed on "
            f"{round(100 * sum(fa[i]['f'] == fb[i]['f'] for i in both) / len(both))}%)."
        )
    return out


def page_data(p: Product, g: dict, ids: Ids) -> dict:
    bs, feats = g["bullets"], g["features"]
    first, last = p.bullets[0], p.bullets[-1]
    months = periods(first["date"][:7], last["date"][:7], 1)
    long = len(months) > LONG
    commits = Counter()
    for r in p.rows("commits.tsv"):
        commits[r["month"]] += int(r["commits"])
    by_id = {b["id"]: b for b in bs}
    miles = []
    for r in p.rows("milestones.tsv"):
        mine = sorted((by_id[i] for i in r["ids"].split(",")), key=lambda b: b["date"])
        miles.append(
            {
                "date": mine[0]["date"],
                "precision": mine[0]["precision"],
                "cap": r["cap"],
                "ids": [b["id"] for b in mine],
                "title": r["title"],
            }
        )
    since = g["since"]
    lately_from = FULL[int(since[5:7]) - 1] + (
        "" if since[:4] == last["date"][:4] else f" {since[:4]}"
    )
    source = p.cfg.get("source", {})
    link = (
        (
            lambda page: Path(
                os.path.relpath((ids.site / page).resolve(), p.folder)
            ).as_posix()
        )
        if ids.site
        else (lambda page: "")
    )
    return {
        "product": p.name,
        "reader": ids.reader or "Our",
        "users": {k: v[0] for k, v in p.users.items()},
        "caps": {k: v[1] for k, v in AREAS.items()},
        "branches": [
            {
                "id": b,
                "name": node["name"],
                "areas": [
                    {"id": f"{b}.{a}", "name": v[0]}
                    for a, v in node.items()
                    if a != "name"
                ],
            }
            for b, node in TREE.items()
        ],
        "long": long,
        "periods": periods(first["date"][:7], last["date"][:7], 3 if long else 6),
        "cols": periods(first["date"][:7], last["date"][:7], 3) if long else months,
        "months": len(months),
        "commits": dict(commits),
        "eras": p.rows("eras.tsv"),
        "miles": sorted(miles, key=lambda x: x["date"]),
        "bullets": [
            [
                b["id"],
                b["date"],
                b["precision"],
                b["cap"],
                b["persona"],
                b["type"],
                b["feature"],
                b["move"],
                b["text"],
                sorted({area(f) for f, _ in b["also"]} - {b["cap"]}),
            ]
            for b in bs
        ],
        "features": [
            {"cap": area(f["key"])}
            | {
                k: f[k]
                for k in (
                    "key",
                    "users",
                    "jobs",
                    "backlog",
                    "name",
                    "what",
                    "state",
                    "intensity",
                    "trend",
                    "silent",
                    "curve",
                    "first",
                    "last",
                    "ids",
                    "moves",
                )
            }
            for f in feats
        ],
        "edges": g["edges"],
        "jobs": ids.jobs,
        "items": ids.items,
        "links": {"jobs": link("jobs.html"), "backlog": link("backlog.html")},
        "states": STATES,
        "moves": MOVES,
        "since": since,
        "range": f"{_long_date(first['date'], 'month')} to {_long_date(last['date'], 'month')}",
        "asof": _long_date(last["date"], last["precision"]),
        "lately": f"{lately_from} to {_long_date(last['date'], 'month')}",
        "source": {
            "short": source.get("short", "the vendor's own release notes"),
            "about": source.get("about", "The vendor's own change log."),
            "caveats": source.get("caveats", []),
        },
        "entries": len({(b["date"], b.get("section", "")) for b in bs}),
        "agreement": _agreement(p, bs),
    }


def graph_json(p: Product, g: dict, ids: Ids) -> dict:
    day = {x["id"]: x["date"] for x in g["bullets"]}
    nodes = [
        {"id": f["key"], "kind": "feature", "name": f["name"], "state": f["state"],
         "dates": [day[i] for i in f["ids"]]}  # the cross tree draws intensity on its own months
        for f in g["features"]
    ]  # fmt: skip
    nodes += [{"id": k, "kind": "job", "name": v[1]} for k, v in ids.jobs.items()]
    nodes += [{"id": k, "kind": "backlog", "name": v} for k, v in ids.items.items()]
    nodes += [
        {"id": f"user:{u}", "kind": "user", "name": v[0]} for u, v in p.users.items()
    ]
    links = [{"from": e["from"], "rel": e["rel"], "to": e["to"]} for e in g["edges"]]
    for f in g["features"]:
        links += [
            {"from": f"user:{u}", "rel": "uses", "to": f["key"]} for u in f["users"]
        ]
        links += [{"from": f["key"], "rel": "serves", "to": j} for j in f["jobs"]]
        links += [{"from": f["key"], "rel": "informs", "to": i} for i in f["backlog"]]
    meta = {
        "product": p.name,
        "first": p.bullets[0]["date"],
        "last": p.bullets[-1]["date"],
        "since": g["since"],
        "tree": 1,  # graph.json of the shared tree; older ones are skipped by the cross page
    }
    return {"meta": meta, "nodes": nodes, "edges": links}


def build(subject: Path, portfolio: Path | None = None) -> tuple[Product, dict]:
    p = Product.load(subject)
    g = graph(p)
    ids = portfolio_ids(subject.resolve(), portfolio)
    data = page_data(p, g, ids)
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    (p.folder / "releases.html").write_text(
        TEMPLATE.read_text().replace("/*DATA*/null", blob)
    )
    (p.folder / "graph.json").write_text(
        json.dumps(graph_json(p, g, ids), ensure_ascii=False, indent=1) + "\n"
    )
    return p, g

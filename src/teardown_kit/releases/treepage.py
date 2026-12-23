"""The Feature tree page of a portfolio: every product's features and the backlog on one tree, branch > area > topic >
item, filed by `data/tree.toml`. Each ref sits in one place (checked here); what is not filed shows as "Not filed"."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.shell import head, page_shell
from teardown_kit.releases.cross import ACTIVE
from teardown_kit.releases.cross import CSS as RS_CSS
from teardown_kit.releases.data import (
    HALF_LIFE,
    STATES,
    TREE,
    ReleasesError,
    area,
    graphs,
    tsv,
)
from teardown_kit.releases.graph import decayed, month_ends
from teardown_kit.site.base import esc

TOPICS = tomllib.loads((Path(__file__).parent / "topics.toml").read_text())
ALIASES = {k: name for name, keys in TOPICS.pop("persona").items() for k in keys}
STANDARDS = TOPICS.pop("standards")
PERSONAS = [*dict.fromkeys(ALIASES.values()), "Other"]
CSS = (
    RS_CSS
    + """
.tree td,.tree th{vertical-align:top}.tree td{text-align:center}.tree td.first{text-align:left}
.tree th{text-align:left;font-weight:400;min-width:300px}.tree thead th{font-weight:700;min-width:0}
.tree .l0 th{font-weight:700}.tree tr.l0{background:var(--panel-2)}.tree .l1 th{padding-left:26px;font-weight:700}
.tree .l2 th{padding-left:46px}.tree .l3 th{padding-left:68px;font-size:13px}
.tree button{all:unset;cursor:pointer}.tree button:focus-visible{outline:2px solid currentColor}
.tree button::before{content:"▸ ";opacity:.6}.tree button[aria-expanded=true]::before{content:"▾ "}
.tree .n2{font-size:11px;opacity:.65;margin-left:4px}.tree .who{font-size:11px;opacity:.6;margin-left:6px}
.tree .spark{display:block;width:100%;min-width:90px;height:26px;margin:0 auto 2px;overflow:visible}
.tree .spark path{fill:currentColor;fill-opacity:.2;stroke:currentColor;stroke-width:1.2;vector-effect:non-scaling-stroke}
.tree .spark line{stroke:currentColor;stroke-opacity:.25;vector-effect:non-scaling-stroke}
.tree .l3 .spark{height:18px}
.tree .spark line.yr{stroke-opacity:.18}
@media(max-width:700px){.tree th{min-width:160px;max-width:170px;position:sticky;left:0;background:var(--panel,#fff)}.tree .l0 th{background:var(--panel-2)}.tree .l2 th{padding-left:30px}.tree .l3 th{padding-left:38px}}
.tbar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0}.tbar b{margin-right:4px}
.tbar .btn[aria-pressed=true]{background:var(--ink,#222);color:var(--bg,#fff)}
"""
)


def personas(keys) -> list[str]:
    if {"all", "everyone"} & set(keys):
        return PERSONAS
    return sorted({ALIASES.get(k, "Other") for k in keys}, key=PERSONAS.index)


def filing(p: Portfolio) -> dict[str, tuple[str, str]]:
    """ref -> (area, topic) from data/tree.toml; ref is "product:featurekey" or a backlog id."""
    f = p.data / "tree.toml"
    out: dict[str, tuple[str, str]] = {}
    if not f.is_file():
        return out
    for b, areas in tomllib.loads(f.read_text()).items():
        for a, topics in areas.items():
            for t, refs in topics.items():
                if t not in TOPICS.get(b, {}).get(a, {}):
                    raise ReleasesError(
                        f"{f}: [{b}.{a}] {t} is not a topic of topics.toml"
                    )
                for ref in refs.split():
                    if ":" in ref:
                        slug, leaf = ref.split(":", 1)
                        ref = f"{slug}:{b}.{a}" + (f".{leaf}" if leaf else "")
                    if ref in out:
                        raise ReleasesError(f"{f}: {ref} is filed twice")
                    out[ref] = (f"{b}.{a}", t)
    return out


def items(p: Portfolio, subjects_root: Path | None = None):
    """(product names, their first month on the shared axis, the month ends, items): every feature of every built product,
    with its intensity on months shared by all products, then every backlog item."""
    found = graphs(subjects_root or p.root.parent, [s.path for s in p.subjects])
    months = month_ends(
        min(g["meta"]["first"] for _, g in found), max(g["meta"]["last"] for _, g in found)
    ) if found else []  # fmt: skip
    ym = [m.isoformat()[:7] for m in months]
    products, starts, out = [], [], []
    for n, (path, g) in enumerate(found):
        products.append(g["meta"]["product"])
        starts.append(ym.index(g["meta"]["first"][:7]))
        users = {r["key"]: r["users"] for r in tsv(path / "releases" / "features.tsv")}
        for x in g["nodes"]:
            if x["kind"] == "feature":
                if "dates" not in x:
                    raise ReleasesError(
                        f"{path}/releases/graph.json is old (run `releases build`)"
                    )
                who = [
                    u.strip() for u in users.get(x["id"], "").split(",") if u.strip()
                ]
                out.append(
                    {"ref": f"{path.name}:{x['id']}", "area": area(x["id"]), "p": n,
                     "name": x["name"], "state": x["state"], "who": personas(who),
                     "c": [round(decayed(x["dates"], m), 2) for m in months]}
                )  # fmt: skip
    backlog = p.root / "out" / "backlog.jsonl"
    if backlog.is_file():
        actors = {j["id"]: j["actor"] for j in p.data_file("jobs.toml").get("job", [])}
        for line in backlog.read_text().splitlines():
            b = json.loads(line)
            out.append(
                {"ref": b["id"], "area": None, "p": None, "name": b["title"], "pr": b["priority"],
                 "who": personas([actors[j] for j in b["jobs"] if j in actors])}
            )  # fmt: skip
    return products, starts, [m.strftime("%b %Y") for m in months], out


def build(p: Portfolio, subjects_root: Path | None = None):
    """(product names, first months, month labels, nested nodes, refs not filed, filed refs that no longer exist)."""
    products, starts, months, rows = items(p, subjects_root)
    where = filing(p)
    stale = sorted(set(where) - {r["ref"] for r in rows})
    unfiled = [r["ref"] for r in rows if r["ref"] not in where]
    at: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        a, t = where.get(r["ref"], (r["area"] or "", ""))
        at.setdefault((a, t), []).append(r)

    def node(name: str, kids: list) -> dict:
        return {"name": name, "kids": kids}

    def leaves(a: str, t: str) -> list[dict]:
        return sorted(
            at.get((a, t), []),
            key=lambda r: (r["p"] is None, r.get("pr", 0), r["p"] or 0, r["name"]),
        )

    tree = []
    for b, branch in TREE.items():
        areas = []
        for a, v in branch.items():
            if a == "name":
                continue
            key = f"{b}.{a}"
            topics = TOPICS.get(b, {}).get(a, {})
            kids = [node(label, leaves(key, t)) for t, label in topics.items()]
            kids.append(node("Not filed", leaves(key, "")))
            kids = [k for k in kids if k["kids"]]
            if kids:
                areas.append(node(v[0], kids))
        if areas:
            tree.append(node(branch["name"], areas))
    if at.get(("", "")):  # backlog items with no place yet
        tree.append(node("Not filed", leaves("", "")))
    return products, starts, months, tree, unfiled, stale


def standards_table() -> str:
    rows = "".join(
        f'<tr><th scope="row">{esc(node["name"])}</th>'
        + "".join(f"<td>{esc(v) or '–'}</td>" for v in STANDARDS[b])
        + "</tr>"
        for b, node in TREE.items()
    )
    return (
        '<section class="card rel"><h2>How the tree lines up with published standards</h2><p class="muted">No standard '
        "classifies edtech features as a whole, so the tree is ours. These are the parts of published vocabularies that "
        'cover each branch; a dash means we found none.</p><div class="pane"><table class="t stack"><thead><tr>'
        "<th>Branch</th><th>Jisc assessment lifecycle</th><th>1EdTech Caliper profile</th><th>1EdTech standard</th>"
        f"</tr></thead><tbody>{rows}</tbody></table></div></section>"
    )


def page(p: Portfolio, nav: dict[str, str], subjects_root: Path | None = None) -> str:
    products, starts, months, tree, unfiled, stale = build(p, subjects_root)
    for what, refs in (("not filed", unfiled), ("filed but gone", stale)):
        if refs:
            print(f"tree: {len(refs)} {what} in data/tree.toml: {' '.join(refs)}")
    data = {
        "products": products,
        "starts": starts,
        "months": months,
        "tree": tree,
        "states": {k: STATES[k][0] for k in ACTIVE},
        "personas": PERSONAS,
    }
    lede = (
        "Every product's features and our backlog on one tree: branch, area, topic, then the single features and "
        "backlog items. Each sits in one place. A cell shows the most active state below it and how many features; "
        "a dash means no line of that product's log reached it, not that the product lacks it. The curve is intensity "
        f"over time, {months[0] if months else ''} to {months[-1] if months else ''}: a change counts 1 and half as much every {HALF_LIFE} days. "
        "Each curve is scaled to its own peak, so read its shape, not its height against another cell; it starts "
        "where that product's log starts; upright lines mark each January. Personas come from each log's users and, for the backlog, from the jobs an item serves. The filing is by hand."
    )
    main = (
        head("Feature tree", lede)
        + '<section class="card rel"><div class="tbar" id="who"><b>Persona</b></div><div class="tbar" id="depth"><b>Open to</b></div>'
        + '<div class="pane"><table class="t tree"><thead></thead><tbody id="tb"></tbody></table></div></section>'
        + standards_table()
    )
    return page_shell(
        p,
        nav,
        "tree",
        "Feature tree",
        main,
        lede,
        scripts=("tree.js",),
        data=data,
        css=CSS,
    )

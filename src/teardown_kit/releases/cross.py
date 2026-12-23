"""The Releases page of a portfolio: hand-written findings (`data/releases-findings.md`, when there), every product with a
`releases/graph.json` and its state counts, then the shared tree and the portfolio's jobs against each product's most
active state. Built by `releases cross`, and by `cross site` so the two never disagree."""

from __future__ import annotations

import calendar
import os
import re
from collections import Counter
from pathlib import Path

from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.shell import head, page_shell
from teardown_kit.releases.data import (
    STATES,
    TREE,
    ReleasesError,
    area,
    graphs,
)
from teardown_kit.site.base import esc

MONTHS = list(calendar.month_abbr)[1:]
ACTIVE = ["new", "investing", "maintaining", "occasional", "dormant", "retired"]  # most active first
CSS = """
.rs{display:inline-block;font:700 11px var(--sans);border:1px solid currentColor;border-radius:4px;padding:0 5px;white-space:nowrap}
.rs-retired{color:#b3262b}.rs-new{color:#1c5bbd}.rs-investing{color:#1b7a46}.rs-maintaining{color:#4c6578}.rs-dormant{color:#94520a}.rs-occasional{color:#77736a}
:root[data-theme="dark"] .rs-retired{color:#ff7a72}:root[data-theme="dark"] .rs-new{color:#8fb4ff}:root[data-theme="dark"] .rs-investing{color:#6fd093}
:root[data-theme="dark"] .rs-maintaining{color:#9ab4c6}:root[data-theme="dark"] .rs-dormant{color:#f0b45a}:root[data-theme="dark"] .rs-occasional{color:#a8a292}
.t tbody th.branch{font-weight:700;background:var(--panel-2)}
.findings{max-width:110ch}.findings h2{margin:10px 0 4px}.findings ul,.findings ol{margin-bottom:6px}
.rel summary{cursor:pointer}.rel ul{margin:4px 0;padding-left:16px}.rel{margin-bottom:12px}
"""


def _month(day: str) -> str:
    return f"{MONTHS[int(day[5:7]) - 1]} {day[:4]}"


def _badge(state: str) -> str:
    return f'<span class="rs rs-{state}">{esc(STATES[state][0])}</span>'


def _inline(s: str) -> str:
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", s)

    def link(m: re.Match) -> str:
        out = ' target="_blank" rel="noopener"' if m[2].startswith("http") else ""
        return f'<a href="{m[2]}"{out}>{m[1]}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)


def markdown(text: str) -> str:
    """The part of markdown a findings note uses: headings, paragraphs, flat lists, pipe tables, bold, italic, code and
    links. Anything else reads as plain text."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.strip().splitlines()
        while lines and (m := re.match(r"(#+)\s+(.*)", lines[0])):
            level = min(len(m[1]) + 1, 4)  # the page already has its h1
            out.append(f"<h{level}>{_inline(m[2])}</h{level}>")
            lines = lines[1:]
        if not lines:
            continue
        if lines[0].startswith("|"):
            rows = [
                [_inline(c.strip()) for c in ln.strip().strip("|").split("|")]
                for ln in lines
                if not re.fullmatch(r"[\s|:-]+", ln)
            ]
            head_, *body = rows
            out.append(
                '<div class="pane"><table class="t"><thead><tr>'
                + "".join(f"<th>{c}</th>" for c in head_)
                + "</tr></thead><tbody>"
                + "".join(
                    "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body
                )
                + "</tbody></table></div>"
            )
        elif m := re.match(r"\s*([-*]|\d+\.)\s+", lines[0]):
            items: list[str] = []
            for ln in lines:
                if item := re.match(r"\s*(?:[-*]|\d+\.)\s+(.*)", ln):
                    items.append(item[1])
                else:  # a wrapped line
                    items[-1] += " " + ln.strip()
            tag = "ol" if m[1][0].isdigit() else "ul"
            out.append(
                f"<{tag}>"
                + "".join(f"<li>{_inline(i)}</li>" for i in items)
                + f"</{tag}>"
            )
        else:
            out.append(f"<p>{_inline(' '.join(ln.strip() for ln in lines))}</p>")
    return "".join(out)


def _features(graph: dict) -> list[dict]:
    """Features with their state and the jobs they serve."""
    jobs: dict[str, list[str]] = {}
    for e in graph["edges"]:
        if e["rel"] == "serves":
            jobs.setdefault(e["from"], []).append(e["to"])
    return [
        n | {"jobs": jobs.get(n["id"], [])}
        for n in graph["nodes"]
        if n["kind"] == "feature"
    ]


def page(p: Portfolio, nav: dict[str, str], subjects_root: Path | None = None) -> str:
    found = graphs(subjects_root or p.root.parent, [s.path for s in p.subjects])
    if not found:
        raise ReleasesError(
            f"no product under {subjects_root or p.root.parent} has releases/graph.json (run `releases build`)"
        )
    jobs = p.data_file("jobs.toml").get("job", [])
    prods = []
    for path, g in found:
        page_file = path / "releases" / "releases.html"
        prods.append(
            {
                "meta": g["meta"],
                "name": g["meta"]["product"],
                "href": Path(os.path.relpath(page_file, p.site.resolve())).as_posix(),
                "features": _features(g),
            }
        )

    def name_link(x: dict) -> str:
        return f'<a href="{esc(x["href"])}">{esc(x["name"])}</a>'

    counts = []
    for x in prods:
        c = Counter(f["state"] for f in x["features"])
        counts.append(
            f'<tr><th scope="row">{name_link(x)}</th>'
            + "".join(f'<td class="n" data-label="{esc(v[0])}">{c[k]}</td>' for k, v in STATES.items())
            + f'<td data-label="Log covers">{_month(x["meta"]["first"])} to {_month(x["meta"]["last"])}</td></tr>'
        )  # fmt: skip

    def matrix_row(head_: str, cells: list[list[dict]], label: str = "name") -> str:
        """One row of a product matrix: per product the most active state, opening onto the features and their states."""
        tds = []
        for x, fs in zip(prods, cells):
            fs = sorted(fs, key=lambda f: (ACTIVE.index(f["state"]), f[label]))
            if not fs:
                tds.append(
                    f'<td data-label="{esc(x["name"])}"><span class="ns">–</span></td>'
                )
                continue
            items = "".join(
                f"<li>{esc(f['name'])} {_badge(f['state'])}</li>" for f in fs
            )
            tds.append(
                f'<td data-label="{esc(x["name"])}"><details><summary>{_badge(fs[0]["state"])}</summary>'
                f'<ul>{items}</ul><a href="{esc(x["href"])}">{esc(x["name"])} releases</a></details></td>'
            )
        return f'<tr><th scope="row">{head_}</th>{"".join(tds)}</tr>'

    def matrix_table(first: str, rows: list[str]) -> str:
        return (
            f'<div class="pane"><table class="t stack"><thead><tr><th>{first}</th>'
            + "".join(f"<th>{name_link(x)}</th>" for x in prods)
            + f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )

    tree = []
    for b, node in TREE.items():
        tree.append(
            f'<tr><th class="branch" colspan="{len(prods) + 1}" scope="colgroup">{esc(node["name"])} <span class="id">{b}</span></th></tr>'
        )
        for a, v in node.items():
            if a == "name":
                continue
            cells = [
                [f for f in x["features"] if area(f["id"]) == f"{b}.{a}"] for x in prods
            ]
            tree.append(
                matrix_row(f'{esc(v[0])} <span class="id">{b}.{a}</span>', cells)
            )

    matrix, pushed, nothing = [], [], []
    for j in jobs:
        cells = [[f for f in x["features"] if j["id"] in f["jobs"]] for x in prods]
        link = f'<a href="jobs.html#det-{esc(j["id"])}">{esc(j["id"])}</a> {esc(j["name"])}'
        hot = [
            x["name"]
            for x, fs in zip(prods, cells)
            if any(f["state"] in ("new", "investing") for f in fs)
        ]
        if len(hot) >= 2:
            pushed.append(f"<li>{link}: {esc(', '.join(hot))}</li>")
        if not any(cells):
            nothing.append(f"<li>{link}</li>")
        matrix.append(matrix_row(link, cells))

    def listing(rows: list[str], empty: str) -> str:
        return f"<ul>{''.join(rows)}</ul>" if rows else f'<p class="muted">{empty}</p>'

    note = p.data / "releases-findings.md"
    findings = (
        f'<section class="card rel findings">{markdown(note.read_text())}</section>'
        if note.is_file()
        else ""
    )

    lede = (
        f"What {len(prods)} {'product has shipped, from its own change log' if len(prods) == 1 else 'products have shipped, from their own change logs'}, "
        "as one state per feature. Counts are not comparable across vendors, because each writes release notes at its own "
        "grain; states within one vendor are."
    )
    main = (
        head("Releases over time", lede)
        + findings
        + '<section class="card rel"><h2>Features by state</h2><div class="pane"><table class="t stack"><thead><tr><th>Product</th>'
        + "".join(
            f'<th class="n" title="{esc(v[1])}">{esc(v[0])}</th>'
            for v in STATES.values()
        )
        + f"<th>Log covers</th></tr></thead><tbody>{''.join(counts)}</tbody></table></div></section>"
        + '<section class="card rel"><h2>The feature tree by product</h2><p class="muted">Every product\'s features are '
        "filed on one tree. Each cell is the most active state among the product's features in that area; open it for the "
        "features. A dash means no line of the log reached the area, not that the product lacks it.</p>"
        + matrix_table("Branch and area", tree)
        + "</section>"
        + '<div class="two"><section class="card rel"><h2>Jobs two or more products are investing in or have just launched for</h2>'
        + listing(pushed, "No job has two such products yet.")
        + '</section><section class="card rel"><h2>Jobs no product has anything for</h2>'
        + listing(nothing, "Every job has at least one feature.")
        + "</section></div>"
        + '<section class="card rel"><h2>Jobs by product</h2><p class="muted">Each cell is the most active state among the '
        "product's features that serve the job; open it for the features. The matching of features to jobs is by hand.</p>"
        + matrix_table("Job", matrix)
        + "</section>"
    )
    return page_shell(p, nav, "releases", "Releases", main, lede, css=CSS)

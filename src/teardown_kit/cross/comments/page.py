"""corpus.jsonl + judgments + the actions file -> rows.jsonl, search_log.tsv and feedback.html (offline, one self-contained file;
Claude Haiku is called only for quotes not yet in raw/quotes.jsonl). The top bar, list, tabs and theme are the kit's cross shell.
Run by `teardown-kit cross comments build`.

Optional top-level keys of sources.toml: `actions` (the hand-written "what the product should do" TOML, default actions.toml) and
`hand_reader` (who read the hand-labelled rows, for the method text).
"""

import json
import re
import sys
import tomllib
from collections import Counter, defaultdict
from html import escape
from types import SimpleNamespace
from urllib.parse import urlsplit

from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.shell import ASSETS, head, nav_for, page_shell
from teardown_kit.releases.data import AREAS
from teardown_kit.site import stamp as st

from . import place, quotes
from . import tree as ftree
from .collect import read_jsonl, write_jsonl
from .corpus import STORES, informative
from .discover import canonical
from .labels import judgments, label, method
from .taxonomy import topics

KINDS = ("complaint", "praise", "request")
ACTORS = {
    "teacher": "Teachers",
    "learner": "Learners",
    "parent": "Parents",
    "leader": "School and district leaders",
    "staff": "Institution staff",
    "other": "Others",
    "unknown": "Not known",
}
MAIN = ("teacher", "learner", "parent", "leader", "staff")
SRC, MODES = ("a", "s", "w"), ("1", "3")
KEYS = [s + m for s in SRC for m in MODES]
SOURCES = {
    "google_play": "Google Play",
    "app_store": "App Store",
    "reclame_aqui": "Reclame Aqui",
    "reddit": "Reddit",
    "g2": "G2",
    "trustpilot": "Trustpilot",
    "common_sense": "Common Sense",
    "hacker_news": "Hacker News",
    "chrome_web_store": "Chrome Web Store",
    "edtech_impact": "EdTech Impact",
    "turnitin_forum": "Turnitin forum",
    "gartner": "Gartner",
    "vendor_forum": "Vendor forum",
    "youtube": "YouTube",
    "quora": "Quora",
    "student_doctor": "Student Doctor Network",
    "student_room": "The Student Room",
    "zhihu": "Zhihu",
    "capterra": "Capterra",
    "software_advice": "Software Advice",
    "consumer_complaints": "ConsumerComplaints.in",
    "facebook": "Facebook",
    "hardwarezone": "HardwareZone",
    "kiasuparents": "KiasuParents",
    "mouthshut": "MouthShut",
    "mumsnet": "Mumsnet",
    "allnurses": "allnurses",
    "another71": "Another71",
    "product_hunt": "Product Hunt",
    "web": "Web page",
    "file": "File",
}
FLAGS = {
    "vendor_run": "vendor-run place",
    "incentivised": "invited or rewarded review",
    "testimonial": "marketing testimonial",
    "promotional": "reads as promotion",
}


def load(here):
    """Every corpus comment with its labels, and whether the second judge agrees on the primary topic."""
    cfg = tomllib.loads((here / "sources.toml").read_text())
    m, got = method(here), judgments(here)
    first, second = (
        got.get((m["model"], m["qset"]), {}),
        got.get((m["second_model"], m["second_qset"]), {}),
    )
    kinds = got.get((m["model"], "kinds"), {})
    rows, missing = [], 0
    for r in read_jsonl(here / "corpus.jsonl"):
        key = (r["product"], r["id"])
        if key not in first:
            missing += 1
            continue
        lab = label(r, first[key] | kinds.get(key, {}), m["qset"], m["threshold"], cfg)
        other = second.get(key)
        primary = lab["tags"][0][0] if lab["tags"] else "none"
        rows.append(
            r
            | lab
            | {
                "judges_agree": None
                if other is None
                else other["topic"]["choice"] == primary,
                "src": "s" if r["source"] in STORES else "w",
            }
        )
    if missing:
        print(
            f"{missing} comments have no judgment yet and are left out: run `comments judge run`",
            file=sys.stderr,
        )
    return cfg, rows, missing


def tally(rs):
    """{(topic, kind): {key: n}} over counted rows; mode 1 is the primary topic, mode 3 any of up to three."""
    c = defaultdict(Counter)
    for r in rs:
        for i, (t, k, _) in enumerate(r["tags"]):
            for s in ("a", r["src"]):
                c[t, k][s + "3"] += 1
                if i == 0:
                    c[t, k][s + "1"] += 1
    return c


def vals(counter):
    return "|".join(str(counter.get(k, 0)) for k in KEYS)


def cell(counter, cls="n", bar=None):
    mark = f'<span class="bar {bar}"></span>' if bar else ""
    return f'<td class="{cls}" data-v="{vals(counter)}">{mark}<b>{counter.get("a1") or ""}</b></td>'


def link(r):
    if (
        r["source"] == "app_store" and r.get("app") and r.get("country")
    ):  # Apple has no per-review link
        return f"https://apps.apple.com/{r['country'].lower()}/app/id{r['app']}?see-all=reviews"
    return r.get("url") or ""


def where(r):
    name = SOURCES.get(r["source"], r["source"])
    ch = r.get("channel") or ""
    if r["source"] == "reddit" and ch.startswith("r/"):
        return f"Reddit {ch}"
    if r["source"] == "web" and ch:
        return ch
    return name


class Quotes:
    """Picks the rows to quote; the spans are filled in one pass before rendering."""

    def __init__(self, names):
        self.names, self.wanted, self.shown, self.topic_names = names, [], {}, {}

    def pick(self, rows, topic, kind, n, per_source=True):
        """n rows with this primary topic and kind from each source: agreed by both judges first, newest first, products in turn."""
        out = []
        for src in ("s", "w") if per_source else (None,):
            by_product = defaultdict(list)
            for r in rows:
                if (
                    r["tags"]
                    and r["tags"][0][:2] == [topic, kind]
                    and (src is None or r["src"] == src)
                    and informative(r["text"])
                ):
                    by_product[r["product"]].append(r)
            for rs in by_product.values():
                rs.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
                rs.sort(
                    key=lambda r: (
                        not r["judges_agree"],
                        not 60 <= len(r["text"]) <= 420,
                        -r["tags"][0][2],
                    )
                )
            queues = sorted(by_product.values(), key=len, reverse=True)
            got = []
            for i in range(max((len(q) for q in queues), default=0)):
                got += [q[i] for q in queues if i < len(q)]
                if len(got) >= n:
                    break
            out += got[:n]
        self.wanted += [(r, self.topic_names[topic]) for r in out]
        return out

    def html(self, r):
        key = (r["product"], r["id"])
        quote, en = self.shown[key]
        meta = [self.names[r["product"]], where(r)]
        if r["actor"] != "unknown":
            meta.append(
                ACTORS[r["actor"]].rstrip("s").lower()
                + (
                    ""
                    if r["actor_basis"] == "text or channel"
                    else f" (by {r['actor_basis']})"
                )
            )
        if r.get("rating"):
            stars = round(r["rating"])
            meta.append("★" * stars + "☆" * (5 - stars))
        if re.match(r"\d{4}-\d\d", str(r.get("date") or "")):
            meta.append(str(r["date"])[:10])
        if r.get("flag"):
            meta.append(FLAGS[r["flag"]])
        meta = [escape(x) for x in meta]
        if link(r).startswith("http"):
            meta.append(
                f'<a href="{escape(link(r))}" target="_blank" rel="noopener">source</a>'
            )
        tr = f'<p class="en">{escape(en)}</p>' if en else ""
        return (
            f'<blockquote class="{r["src"]}" data-id="{escape(r["id"])}" title="row {escape(r["id"])}"><p>{escape(quote)}</p>{tr}'
            f"<footer>{' · '.join(meta)}</footer></blockquote>"
        )

    def block(self, rows):
        return '<div class="qs">' + "".join(self.html(r) for r in rows) + "</div>"


def chips(counts, tax, kind, key, n=5):
    top = sorted(
        (
            (c[key], t)
            for (t, k), c in counts.items()
            if k == kind and t != "general" and c[key]
        ),
        reverse=True,
    )[:n]
    if not top:
        return ""
    return (
        f'<p class="chips"><i class="{kind}">{kind}s</i> '
        + " ".join(f"<span>{escape(tax[t]['name'])} <b>{n}</b></span>" for n, t in top)
        + "</p>"
    )


def toggled(counts, tax, src, n=5):
    """The top themes of one source, in both counting modes."""
    return "".join(
        f'<div class="m{m}">{"".join(chips(counts, tax, k, src + m, n) for k in KINDS) or "<p class=note>No topic came up.</p>"}</div>'
        for m in MODES
    )


def view(vid, name, sub, sections, intro=""):
    """One item at a time: a sticky header with a tab per section, as on the money page. sections = [(key, tab, html)]."""
    tabs = "".join(f'<a href="#{vid}-{k}">{t}</a>' for k, t, _ in sections)
    nav = (
        f'<nav class="secnav" aria-label="{escape(name)}: sections">{tabs}</nav>'
        if tabs
        else ""
    )
    secs = "".join(
        f'<section class="sec" id="{vid}-{k}"><h3>{t}</h3>{body}</section>'
        for k, t, body in sections
    )
    return (
        f'<section class="view" id="{vid}" data-name="{escape(name)}" tabindex="-1">'
        f'<div class="phead"><h2>{escape(name)}</h2><p>{sub}</p>{nav}</div>{intro}{secs}</section>'
    )


def item(href, title, sub, find=""):
    return (
        f'<li data-find="{escape((title + " " + sub + " " + find).lower())}">'
        f'<a href="#{href}"><b>{escape(title)}</b><span>{escape(sub)}</span></a></li>'
    )


def group(href, title, find=""):
    return f'<li class="grp" data-find="{escape((title + " " + find).lower())}"><a href="#{href}">{escape(title)}</a></li>'


def search_log(here, cfg, products):
    """search_log.tsv: every query, on which engine, what it returned and what was read from it."""
    log = [x for x in read_jsonl(here / "raw" / "discovery.jsonl") if x.get("engine")]
    listed = {
        tuple(x.split("\t"))
        for x in (here / "web_urls.tsv").read_text().split("\n")
        if x.strip()
    }
    pages = {
        (p["product"], canonical(p["url"])): p
        for p in read_jsonl(here / "raw" / "extract.jsonl")
    }
    listed = {(k, canonical(u)) for k, u in listed}
    out = [
        "product\tangle\tengine\tdate\tquery\tresults\tpages_listed\tpages_with_comments\tcomments_on_those_pages"
    ]
    for x in sorted(
        log, key=lambda x: (x["product"], x["angle"], x["engine"], x["query"])
    ):
        keys = {(x["product"], canonical(r["url"])) for r in x["results"]}
        used = [pages[k] for k in keys & listed if k in pages]
        out.append(
            "\t".join(
                map(
                    str,
                    [
                        x["product"],
                        x["angle"],
                        x["engine"],
                        x.get("date", ""),
                        x["query"],
                        "failed" if x.get("error") else len(x["results"]),
                        len(keys & listed),
                        sum(1 for p in used if p["comments"]),
                        sum(len(p["comments"]) for p in used),
                    ],
                )
            )
        )
    (here / "search_log.tsv").write_text("\n".join(out) + "\n")
    return {
        p: (
            Counter(x["engine"] for x in log if x["product"] == p),
            sum(1 for k, _ in listed if k == p),
        )
        for p in products
    }


def gaps(here):
    """{product: [what could not be read]} from the coverage records of the collectors."""
    out = defaultdict(list)
    blocked, empty = defaultdict(Counter), defaultdict(Counter)
    for p in read_jsonl(here / "raw" / "coverage_web.jsonl"):
        host = urlsplit(p["url"]).netloc.removeprefix("www.")
        if p["status"] == "blocked":
            blocked[p["product"]][host] += 1
        elif p["status"] == "no comments":
            empty[p["product"]][host] += 1
    for k, c in blocked.items():
        out[k].append(
            "pages that could not be read: "
            + ", ".join(f"{h} {n}" for h, n in c.most_common())
        )
    for k, c in empty.items():
        out[k].append(f"{sum(c.values())} pages read with no user comment on them")
    videos = {
        (v["product"], v["video"]): v for v in read_jsonl(here / "raw" / "videos.jsonl")
    }
    for k, n in Counter(
        v["product"] for v in videos.values() if v["status"] == "blocked"
    ).items():
        out[k].append(f"{n} YouTube videos not read (YouTube refused the reader)")
    return out


def main(here):
    portfolio = Portfolio.load(here.parent)
    product = escape(portfolio.product)
    cfg, rows, unjudged = load(here)
    unplaced = place.attach(portfolio, here, rows)
    if unplaced:
        print(
            f"{unplaced} comments are not placed on the feature tree: run `comments judge place`",
            file=sys.stderr,
        )
    placed = any(a for r in rows for _, _, a, _ in r["places"])
    frame = {p["key"]: p for p in cfg["product"]}
    names = {k: p["name"] for k, p in frame.items()}
    tax = topics(here)
    write_jsonl(
        here / "rows.jsonl",
        [
            {
                k: r.get(k)
                for k in (
                    "product",
                    "id",
                    "source",
                    "channel",
                    "url",
                    "date",
                    "rating",
                    "actor",
                    "actor_basis",
                    "flag",
                    "tags",
                    "places",
                    "judges_agree",
                    "text",
                )
            }
            for r in rows
        ],
    )
    counted = [r for r in rows if not r["flag"]]
    about = [r for r in counted if r["tags"]]
    by_product, by_actor = defaultdict(list), defaultdict(list)
    for r in counted:
        by_product[r["product"]].append(r)
        by_actor[r["actor"]].append(r)
    total = tally(counted)
    per_product = {p: tally(rs) for p, rs in by_product.items()}
    per_actor = {a: tally(rs) for a, rs in by_actor.items()}
    order = sorted(
        tax,
        key=lambda t: (
            t == "general",
            -total[t, "complaint"]["a1"],
            -total[t, "praise"]["a1"],
        ),
    )
    products = sorted(frame, key=lambda p: -len(by_product[p]))
    q = Quotes(names)
    q.topic_names = {k: v["name"] for k, v in tax.items()}

    # ---- pick every quote first, so the spans are fetched once
    actions_path = here / cfg.get("actions", "actions.toml")
    actions = tomllib.loads(actions_path.read_text()) if actions_path.exists() else {}
    do_rows = []
    for d in actions.get("do", []):
        pairs = [x.split(":") for x in d["themes"]]
        pool = [r for r in counted if d["actor"] in (r["actor"], "all")]
        picked = []
        for t, k in pairs:
            picked += q.pick(pool, t, k, 2, per_source=False)
        do_rows.append((d, pairs, picked[:4]))
    actor_quotes = {
        a: {
            k: [
                (t, q.pick(by_actor[a], t, k, 2))
                for _, t in sorted(
                    (
                        (c["a1"], t)
                        for (t, kk), c in per_actor.get(a, {}).items()
                        if kk == k and t != "general" and c["a1"] >= 2
                    ),
                    reverse=True,
                )[:3]
            ]
            for k in KINDS
        }
        for a in MAIN
    }
    # per speaker on the tree: every area with 2 or more comments of a kind, one quote per source. The quote comes from
    # comments whose primary point is in that area.
    q.topic_names |= {a: v[1] for a, v in AREAS.items()}
    primary = [
        r | {"tags": [[r["places"][0][2], *r["tags"][0][1:]]]}
        for r in counted
        if r["places"]
    ]
    places = {a: ftree.tally(by_actor[a], ftree.by_area) for a in MAIN if placed}
    tree_quotes = {
        a: {
            (node, k): q.pick([r for r in primary if r["actor"] == a], node, k, 1)
            for (node, k), c in places[a].items()
            if node and c["a1"] >= 2
        }
        for a in places
    }
    theme_quotes = {t: {k: q.pick(counted, t, k, 3) for k in KINDS} for t in order}
    product_quotes = {}
    for p in products:
        for src in ("s", "w"):
            rs = [r for r in by_product[p] if r["src"] == src]
            c = tally(rs)
            product_quotes[p, src] = [
                (t, k, q.pick(rs, t, k, 2, per_source=False))
                for k in KINDS
                for _, t in sorted(
                    (
                        (n[src + "1"], t)
                        for (t, kk), n in c.items()
                        if kk == k and t != "general" and n[src + "1"]
                    ),
                    reverse=True,
                )[:2]
            ]
    flagged = [r for r in rows if r["flag"] and r["tags"]]
    flag_quotes = [
        r
        for f in FLAGS
        for r in sorted(
            (r for r in flagged if r["flag"] == f and informative(r["text"])),
            key=lambda r: (not r["judges_agree"], r["id"]),
        )[:4]
    ]
    q.wanted += [(r, q.topic_names[r["tags"][0][0]]) for r in flag_quotes]
    q.shown = quotes.fill(here, q.wanted)

    # ---- what the product should do
    do_secs = []
    for actor, title in [
        ("teacher", "For teachers"),
        ("learner", "For learners"),
        ("parent", "For parents"),
        ("leader", "For school and district leaders"),
        ("all", "For everyone"),
    ]:
        items = []
        for d, pairs, picked in do_rows:
            if d["actor"] != actor:
                continue
            src = per_actor.get(actor, {}) if actor != "all" else total
            evidence = " · ".join(
                f"{tax[t]['name']}: {src.get((t, k), {}).get('a3', 0)} {k}s"
                for t, k in pairs
            )
            evidence += f" (comments from {ACTORS[actor].lower() if actor != 'all' else 'anyone'}, any of top 3)"
            items.append(
                f'<li><h4>{escape(d["title"])}</h4><p>{escape(d["detail"])}</p><p class="evn">{escape(evidence)}</p>'
                f"<details><summary>Quotes</summary>{q.block(picked)}</details></li>"
            )
        if items:
            n = (
                f'<p class="note">{len(by_actor[actor])} comments from {ACTORS[actor].lower()}.</p>'
                if actor != "all"
                else ""
            )
            do_secs.append((actor, title, f'{n}<ol class="do">{"".join(items)}</ol>'))

    # ---- by actor
    actor_cols = [a for a in ACTORS if by_actor[a]]
    actor_tables = []
    for k in KINDS:
        head_ = "".join(f"<th>{ACTORS[a]}</th>" for a in actor_cols)
        body = "".join(
            f'<tr><th><a href="#t-{t}">{escape(tax[t]["name"])}</a></th>'
            + "".join(cell(per_actor[a].get((t, k), {}), bar=k) for a in actor_cols)
            + "</tr>"
            for t in sorted(order, key=lambda t: -total[t, k]["a1"])
            if total[t, k]["a3"]
        )
        actor_tables.append(
            (
                k,
                f"{k.title()}s",
                f'<div class="scroll"><table class="counts actors"><tr><th>Topic</th>{head_}</tr>{body}</table></div>',
            )
        )

    def said(c, node):
        """ "12 complaints · 3 praise", following the source and counting switches."""
        out = []
        for k in KINDS:
            n = c.get((node, k), {})
            if n.get("a1"):
                word = "praise" if k == "praise" else f"{k}s"
                out.append(
                    f'<span data-v="{vals(n)}"><b>{n["a1"]}</b></span> <i class="{k}">{word}</i>'
                )
        return " · ".join(out)

    def quotes_on_tree(a):
        """This speaker's quotes, branch then area, branches with most complaints first."""
        whole = ftree.tally(by_actor[a], ftree.by_branch)
        out = []
        for branch, areas in sorted(
            ftree.branches().items(),
            key=lambda x: -whole.get((x[0], "complaint"), {}).get("a1", 0),
        ):
            inner = ""
            for node, title in areas:
                qs = "".join(
                    f'<h5 class="{k}">{k}</h5>{q.block(tree_quotes[a][node, k])}'
                    for k in KINDS
                    if tree_quotes[a].get((node, k))
                )
                if qs:
                    inner += f"<h4>{escape(title)} <span>{said(places[a], node)}</span></h4>{qs}"
            if inner:
                out.append(
                    f'<details class="br"{" open" if not out else ""}><summary><b>{escape(branch)}</b> '
                    f"<span>{said(whole, branch)}</span></summary>{inner}</details>"
                )
        return "".join(out)

    actor_views, actor_items = [], []
    for a in MAIN:
        rs = by_actor[a]
        if not rs:
            continue
        basis = Counter(r["actor_basis"] for r in rs)
        known = ", ".join(f"{n} from {b}" for b, n in basis.most_common())
        srcs = Counter(r["src"] for r in rs)
        tops = "".join(
            f'<div class="g g-{s}">{toggled(per_actor[a], tax, s)}</div>' for s in SRC
        )
        blocks = "".join(
            f'<h4 class="{k}">{escape(tax[t]["name"])} <span>{k}</span></h4>{q.block(qs)}'
            for k in KINDS
            for t, qs in actor_quotes[a][k]
            if qs
        )
        if placed:
            blocks = quotes_on_tree(a)
        counted_line = (
            f"{len(rs)} comments: {srcs['s']} app store, {srcs['w']} elsewhere"
        )
        actor_views.append(
            view(
                f"a-{a}",
                ACTORS[a],
                counted_line,
                [
                    ("themes", "Themes", f'<p class="note">Known {known}.</p>{tops}'),
                    ("quotes", "Quotes", blocks or '<p class="note">None.</p>'),
                ],
            )
        )
        actor_items.append(item(f"a-{a}", ACTORS[a], f"{len(rs)} comments", known))

    # ---- themes across products
    spread = {
        (t, k): {
            key: sum(
                1
                for p in per_product
                if per_product[p].get((t, k), {}).get(key, 0) >= 3
            )
            for key in KEYS
        }
        for t in order
        for k in KINDS
    }
    agree = {
        t: Counter(
            bool(r["judges_agree"])
            for r in counted
            if r["tags"] and r["tags"][0][0] == t
        )
        for t in order
    }
    table = "".join(
        f'<tr><th><a href="#t-{t}">{escape(tax[t]["name"])}</a></th>{cell(total[t, "complaint"], bar="complaint")}'
        f"{cell(spread[t, 'complaint'], 'm')}{cell(total[t, 'praise'], bar='praise')}{cell(total[t, 'request'], bar='request')}"
        f'<td class="m">{round(100 * agree[t][True] / max(sum(agree[t].values()), 1))}%</td></tr>'
        for t in order
    )
    theme_views, theme_items = [], []
    for t in order:
        secs = [
            (
                k,
                f'{"Praise" if k == "praise" else k.title() + "s"} <span data-v="{vals(total[t, k])}"><b>{total[t, k]["a1"]}</b></span>',
                q.block(theme_quotes[t][k]),
            )
            for k in KINDS
            if theme_quotes[t][k]
        ]
        counts = " · ".join(
            f"{total[t, k]['a1']} {k}s" for k in KINDS if total[t, k]["a1"]
        )
        theme_views.append(
            view(
                f"t-{t}",
                tax[t]["name"],
                counts,
                secs,
                f'<p class="def">{escape(tax[t]["def"])}</p>',
            )
        )
        theme_items.append(item(f"t-{t}", tax[t]["name"], counts, tax[t]["def"]))

    # ---- matrix
    cols = [p for p in products if len(by_product[p]) >= 30]
    size = {p: Counter() for p in cols}
    for p in cols:
        for r in by_product[p]:
            size[p]["a1"] += 1
            size[p][r["src"] + "1"] += 1
    matrix = (
        "<tr><th></th>"
        + "".join(f"<th class='v'><span>{escape(names[p])}</span></th>" for p in cols)
        + "</tr>"
    )
    for t in order:
        if t == "general" or not any(
            per_product[p].get((t, "complaint")) for p in cols
        ):
            continue
        matrix += f'<tr><th><a href="#t-{t}">{escape(tax[t]["name"])}</a></th>'
        for p in cols:
            c = per_product[p].get((t, "complaint"), {})
            pct = {
                s + m: round(100 * c.get(s + m, 0) / size[p][s + "1"])
                if size[p][s + "1"]
                else 0
                for s in SRC
                for m in MODES
            }
            matrix += (
                f'<td class="x" data-v="{vals(pct)}"><b>{pct["a1"] or ""}</b></td>'
            )
        matrix += "</tr>"

    # ---- per product
    logs, gap = search_log(here, cfg, products), gaps(here)
    product_views, product_items, product_rows = [], [], []
    for p in products:
        rs = by_product[p]
        everything = [r for r in rows if r["product"] == p]
        srcs, who = Counter(r["src"] for r in rs), Counter(r["actor"] for r in rs)
        places = Counter(where(r) for r in everything)
        flags = Counter(r["flag"] for r in everything if r["flag"])
        matrix_rows = "".join(
            f"<tr><th>{label_}</th><td>{sum(1 for r in rs if r['src'] == s)}</td>"
            + "".join(
                f"<td>{sum(1 for r in rs if r['src'] == s and r['actor'] == a) or ''}</td>"
                for a in ACTORS
            )
            + "</tr>"
            for s, label_ in (("s", "App stores"), ("w", "Elsewhere"))
        )
        counts_table = (
            '<div class="scroll"><table class="who"><tr><th></th><th>All</th>'
            + "".join(f"<th>{v}</th>" for v in ACTORS.values())
            + f"</tr>{matrix_rows}</table></div>"
        )
        sides = []
        for s, title in (("s", "App stores"), ("w", "Elsewhere")):
            mine = [r for r in rs if r["src"] == s]
            blocks = "".join(
                f'<h4 class="{k}">{escape(tax[t]["name"])} <span>{k}</span></h4>{q.block(qs)}'
                for t, k, qs in product_quotes[p, s]
                if qs
            )
            inner = (
                toggled(tally(mine), tax, s, 4)
                + (
                    f"<details><summary>Quotes</summary>{blocks}</details>"
                    if blocks
                    else ""
                )
                if mine
                else '<p class="note">Nothing collected.</p>'
            )
            sides.append(
                f'<div class="side {s}"><h4>{title} <span>{len(mine)}</span></h4>{inner}</div>'
            )
        engines, listed = logs[p]
        thin = '<em class="thin">too few to compare</em>' if len(rs) < 30 else ""
        note = (
            f'<p class="note">{escape(frame[p]["note"])}</p>'
            if frame[p].get("note")
            else ""
        )
        frame_line = (
            f"{len(everything)} comments collected, {len(rs)} counted ({srcs['s']} app store, {srcs['w']} elsewhere), "
            f"{sum(1 for r in rs if r['tags'])} about a topic. Speaker known for {len(rs) - who['unknown']}."
        )
        places_html = (
            f"<p>{escape(', '.join(f'{n} {c}' for n, c in places.most_common()))}.</p>"
            f'<p class="note">{sum(engines.values())} searches ({", ".join(f"{e} {n}" for e, n in engines.items())}), {listed} pages listed. '
            + (
                f"Not counted: {escape(', '.join(f'{FLAGS[f]} {n}' for f, n in flags.most_common()))}. "
                if flags
                else ""
            )
            + escape("; ".join(gap.get(p, [])))
            + "</p>"
        )
        product_views.append(
            view(
                f"p-{p}",
                names[p],
                frame_line,
                [
                    (
                        "voices",
                        "App stores and elsewhere",
                        f'<div class="sides">{"".join(sides)}</div>',
                    ),
                    ("who", "Who is speaking", counts_table),
                    ("places", "Places and gaps", places_html),
                ],
                (f'<p class="frame">{thin}</p>' if thin else "") + note,
            )
        )
        few = ", too few to compare" if len(rs) < 30 else ""
        product_items.append(item(f"p-{p}", names[p], f"{len(rs)} counted{few}"))
        product_rows.append(
            f'<tr><th><a href="#p-{p}">{escape(names[p])}</a></th><td>{len(everything)}</td><td>{len(rs)}</td>'
            f"<td>{srcs['s']}</td><td>{srcs['w']}</td></tr>"
        )

    # ---- not counted
    flag_total = Counter(r["flag"] for r in rows if r["flag"])
    not_counted = (
        f'<p class="note">{sum(flag_total.values())} comments are listed in rows.jsonl but left out of every count: '
        + escape(", ".join(f"{FLAGS[f]} {n}" for f, n in flag_total.most_common()))
        + ".</p>"
        + q.block(flag_quotes)
    )

    # ---- method
    a = json.loads((here / "agreement.json").read_text())
    best, t, sp, h = (
        a["chosen"],
        a["chosen"]["test"],
        a["chosen"]["speaker_test"],
        a["haiku"],
    )
    spend = sum(
        x.get("cost") or 0 for x in read_jsonl(here / "raw" / "judgments.jsonl.gz")
    )
    m = method(here)
    hand_reader = escape(cfg.get("hand_reader", "a second reader"))
    against_haiku = (
        f" Against the Claude Haiku labels of the first pass ({h['rows']} rows): precision {h['precision']:.0%}, recall {h['recall']:.0%},\n"
        f"same primary topic {h['primary_share']:.0%}."
        if h["rows"]
        else ""
    )
    both = [r for r in rows if r["judges_agree"] is not None]
    src_all = Counter(SOURCES.get(r["source"], r["source"]) for r in counted)
    others = "".join(
        f"<tr><td>{escape(x['model'])}</td><td>{x['qset']}</td><td>{x['threshold']}</td><td>{x['dev']['primary_share']:.0%}</td>"
        f"<td>{x['dev']['f1']:.2f}</td><td>{x['test']['primary_share']:.0%}</td><td>{x['test']['precision']:.0%}</td>"
        f"<td>{x['test']['recall']:.0%}</td><td>{x['speaker_test']['same']}/{x['speaker_test']['rows']}</td></tr>"
        for x in a["candidates"]
    )
    definitions = "".join(
        f"<tr><th>{escape(v['name'])}</th><td>{escape(v['def'])}</td></tr>"
        for v in tax.values()
    )
    method_html = f"""
<p><b>What is counted.</b> {len(rows):,} comments were collected and labelled: app-store reviews (up to 500 newest per storefront and app on
Apple, up to 200 newest per star rating, language and app on Google Play), review rows the teardowns had saved, pages found by search,
YouTube and Hacker News comments. {len(counted):,} are counted (the rest are vendor-run, invited or promotional); {len(about):,} of those
make a point about a topic. Counts are numbers of collected written comments, never of users. Google Play was read star by star, so
unhappy reviews are over-represented; web pages are whatever search and the sites let a reader see.
{f"{unjudged} comments still have no label." if unjudged else ""}</p>
<p class="note">{escape(", ".join(f"{s} {n}" for s, n in src_all.most_common()))}.</p>
<p><b>Finding places.</b> Each product was searched per speaker and angle (teacher, learner, parent, school leader, switching, money, news)
in its market languages on two engines. Every query is in <code>search_log.tsv</code>. Not reachable without an account, so not read:
TikTok and Instagram comments, private Facebook groups, WhatsApp and Telegram groups.</p>
<p><b>Labels.</b> Decision models on OpenRouter read one comment at a time with where it was posted. A comment gets up to three topics by
weight (the first is primary), what the writer does with each, and who is speaking ("not known" unless the text or the place says so;
apps and communities built for one role fill some of those, and quotes say when). The method was chosen against a hand reading by
{hand_reader} made before the models saw the rows: {best["dev"]["rows"]} rows to choose, {t["rows"]} fresh rows, half
from outside the app stores, to score. Chosen: <code>{escape(best["model"])}</code>, {"one yes/no per topic" if best["qset"] == "noul" else "one multiple choice"},
threshold {best["threshold"]}. On the fresh rows: primary topic right {t["primary_share"]:.0%}, topic set precision {t["precision"]:.0%} and recall
{t["recall"]:.0%}, praise/complaint/request right {t["kind"]} of {t["kind_n"]}. Speaker: same answer on {sp["same"]} of {sp["rows"]}; when the model
named a speaker it matched {sp["known_same"]} of {sp["known_both"]} the hand reading also named, and it named {sp["known_same"]} of the {sp["hand_known"]}
the hand reading named.{against_haiku} A second judge (<code>{escape(m["second_model"])}</code>) read {len(both):,} rows and gave the same primary
topic on {sum(r["judges_agree"] for r in both) / max(len(both), 1):.0%}; the last column of the themes table shows that share per topic.
Treat small differences between themes as noise. Model spend: USD {spend:.2f}.</p>
<div class="scroll"><table><tr><th>Judge</th><th>Questions</th><th>Threshold</th><th>Primary (choose)</th><th>F1 (choose)</th><th>Primary (fresh)</th>
<th>Precision</th><th>Recall</th><th>Speaker</th></tr>{others}</table></div>
<p><b>Traceability.</b> Each quote is a word-for-word span of one row in <code>rows.jsonl</code> (hover a quote for its id).
Translations are Claude Haiku's. Apple has no link per review, so those links open the app's review list. Author names are not stored.</p>
<div class="scroll"><table class="defs">{definitions}</table></div>"""

    css = (ASSETS / "comments.css").read_text()
    js = (ASSETS / "comments.js").read_text()
    controls = (
        '<div class="toggles"><span>Source</span><button type="button" class="fb" data-src="a">All</button>'
        '<button type="button" class="fb" data-src="s">App stores</button><button type="button" class="fb" data-src="w">Elsewhere</button>'
        '<span>Count</span><button type="button" class="fb" data-mode="1">Primary topic</button>'
        '<button type="button" class="fb" data-mode="3">Any of top 3</button></div>'
    )
    src_counted = Counter(r["src"] for r in counted)
    title = f"What users praise and complain about, and what {product} should do"
    lede = (
        f"{len(counted):,} written comments on {len([p for p in products if by_product[p]])} products we are tearing down, "
        f"{src_counted['s']:,} from app stores and {src_counted['w']:,} from elsewhere, sorted into {len(tax)} topics as praise, complaint "
        'or request. A count is a number of collected comments, never a share of users. <a href="#method">How it was built</a>.'
    )
    if placed:
        lede += ' <a href="#tree">See the comments on the feature tree</a>.'
    do_tabs = "".join(f'<a href="#overview-{k}">{t}</a>' for k, t, _ in do_secs)
    overview = (
        f'<section class="view" id="overview" data-where="What {product} should do" tabindex="-1"><span id="do"></span>'
        + head(title, lede, read=False)
        + (
            f'<nav class="secnav" aria-label="What {product} should do: audiences">{do_tabs}</nav>'
            if do_secs
            else ""
        )
        + "".join(
            f'<section class="sec" id="overview-{k}"><h3>{t}</h3>{body}</section>'
            for k, t, body in do_secs
        )
        + "</section>"
    )

    def single(vid, name, intro, body):
        return (
            f'<section class="view" id="{vid}" data-name="{escape(name)}" tabindex="-1"><div class="head"><h2>{escape(name)}</h2>'
            f"<p>{intro}</p></div>{body}</section>"
        )

    views = [
        overview,
        view(
            "actors",
            "By who is speaking",
            "Numbers are comments. Most app reviews do not say who wrote them.",
            actor_tables,
        ),
        *actor_views,
        single(
            "themes",
            "Themes across products",
            '"In" is the number of products with 3 or more complaints on the topic; "2nd judge" is how often a second model gave the same primary topic.',
            '<div class="scroll"><table class="counts themes"><tr><th>Topic</th><th>Complaints</th><th>In</th><th>Praise</th><th>Requests</th>'
            f"<th>2nd judge</th></tr>{table}</table></div>",
        ),
        *theme_views,
        *(
            [
                single(
                    "tree",
                    "On the feature tree",
                    "What users say, beside which vendors ship in that area and what we have in the backlog there.",
                    ftree.table(portfolio, here, counted, cell, vals),
                )
            ]
            if placed
            else []
        ),
        single(
            "matrix",
            "Complaints by product",
            "Percent of each product's counted comments (in the source chosen) that carry the complaint. Products with 30 or more comments.",
            f'<div class="scroll"><table class="matrix">{matrix}</table></div>',
        ),
        single(
            "products",
            "By product",
            "App stores beside everywhere else. Open a product for its themes and quotes.",
            '<div class="scroll"><table class="who"><tr><th>Product</th><th>Collected</th><th>Counted</th><th>App stores</th><th>Elsewhere</th></tr>'
            f"{''.join(product_rows)}</table></div>",
        ),
        *product_views,
        single(
            "flagged", "Not counted", "Vendor-run, invited or promotional.", not_counted
        ),
        single("method", "Method and limits", "How it was built.", method_html),
    ]
    side = [
        group("actors", "By who is speaking"),
        *actor_items,
        group("themes", "Themes across products"),
        *theme_items,
        group("matrix", "Complaints by product"),
        group("products", "By product", " ".join(names.values())),
        *product_items,
        group("flagged", "Not counted", "vendor incentivised promotional testimonial"),
        group("method", "Method and limits"),
    ]
    main_html = (
        '<div class="mapp" data-src="a" data-mode="1"><aside class="mside" id="mside" aria-label="Sections">'
        '<input type="search" id="mq" placeholder="Filter products and themes" aria-label="Filter products and themes" autocomplete="off">'
        f'<nav aria-label="Sections"><a class="all" href="#overview">What {product} should do</a>'
        f"{'<a class="all" href="#tree">Comments on the feature tree</a>' if placed else ''}<ul>{''.join(side)}</ul></nav>"
        '<p class="small muted" id="mnone" role="status" hidden>Nothing matches.</p></aside><div class="mmain">'
        '<div class="mbar"><button class="btn" id="mpick" type="button" aria-controls="mside" aria-expanded="false">Sections</button><span id="mwhere"></span></div>'
        f'{controls}<div class="views">{"".join(views)}</div></div></div><div class="mscrim" id="mscrim"></div>'
    )
    st.configure(SimpleNamespace(toml=portfolio.cfg, claim_kind={}, picture_kind={}))
    page = page_shell(
        portfolio,
        nav_for(portfolio),
        "feedback",
        "Comments",
        main_html,
        f"What users praise, complain about and ask for, and what {product} should do",
        scripts=("money.js",),
        body=f"<script>{js}</script>",
        css=css,
        at=here,
    )
    ids = {escape(r["id"]) for r in rows}
    shown = re.findall(r'<blockquote class="\w" data-id="([^"]*)"', page)
    assert shown and set(shown) <= ids, "a quote has no row"
    by_id = {(r["product"], r["id"]): r["text"] for r in rows}
    for r, _ in q.wanted:  # every span is in its row
        assert q.shown[r["product"], r["id"]][0] in by_id[r["product"], r["id"]], r[
            "id"
        ]
    (here / "feedback.html").write_text(page)
    print(
        f"{len(rows)} rows, {len(counted)} counted; {len(shown)} quotes on the page; {len(page) // 1024} KB"
    )

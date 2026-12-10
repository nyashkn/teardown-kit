"""Check a built site against the evidence (run: `teardown-kit site check`).

Fails (exit 1) when:
  - a claim id a page cites is not in the evidence, or a chip says another origin than its claim, or a third-party claim has no 3P mark;
  - an evidence stamp is missing or wrong: every figure has one stamp for its picture's origin, every chip group has the stamp of its
    kind and holds only chips of that kind, an OUR READ group holds no claim chip;
  - a collision card lacks its stamps, cites a claim that is not in the evidence, quotes a claim inexactly, shows a source mix that
    disagrees with its claims or pictures;
  - the map disagrees with map.toml: a number in the drawing without a panel entry (or the reverse), a panel entry without a claim chip,
    a dashed number that is not `none`, a hand-off that lacks a leg, a read hand-off without its OUR READ group;
  - a design decision disagrees with decisions.toml: its screen, region, claim ids, lens term (must exist in the kit's lenses), the
    OUR READ stamp on a reason no claim states, the UI-text-only mark;
  - a link, anchor or image does not resolve, an id repeats, an image has no alt, size or lazy loading, or a page has no h1;
  - a stage count, a heat cell, a pattern row, the evidence list, a picked moment (deep link, frame time) or a number on the index or
    method page disagrees with the evidence files.
"""

from __future__ import annotations

import collections
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

VOID = {
    "img",
    "br",
    "hr",
    "meta",
    "link",
    "input",
    "col",
    "source",
    "wbr",
    "path",
    "circle",
    "rect",
}


class Node:
    def __init__(self, tag, a, parent):
        self.tag, self.a, self.parent, self.kids, self.text = tag, a, parent, [], []

    @property
    def classes(self):
        return set((self.a.get("class") or "").split())

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()

    def alltext(self):
        return "".join(self.text) + "".join(k.alltext() for k in self.kids)

    def find(self, tag=None, cls=None, **attrs):
        """Descendants (self included) by tag, class and attributes; `data_row=True` means the attribute is present, `_` in a name reads as `-`."""
        for n in self.walk():
            if (tag and n.tag != tag) or (cls and cls not in n.classes):
                continue
            if all(
                (k.replace("_", "-") in n.a)
                if v is True
                else n.a.get(k.replace("_", "-")) == v
                for k, v in attrs.items()
            ):
                yield n

    def up(self):
        n = self.parent
        while n:
            yield n
            n = n.parent


class Parse(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node("root", {}, None)

    def handle_starttag(self, tag, attrs):
        n = Node(tag, dict(attrs), self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(Node(tag, dict(attrs), self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.text.append(data)


def parse(h: str) -> Node:
    p = Parse()
    p.feed(h)
    return p.root


def check(subject: Path, site_dir: Path | None = None, out: Path | None = None) -> int:
    from .build import bind

    bind(subject, site_dir, out)
    from . import decisions as dc
    from . import evidence as ev
    from . import numbers, render
    from .stamp import CLAIM_KIND, KINDS, PICTURE_KIND

    SITE = ev.SITE_OUT
    problems: list[str] = []
    raw = {p.name: p.read_text() for p in sorted(SITE.glob("*.html"))}
    if not raw:
        print(f"no pages in {SITE}: run `site build` first")
        return 1
    trees = {n: parse(h) for n, h in raw.items()}
    CL = ev.claims()
    PICS = ev.pictures()
    PICKS = {p["key"]: p for p in ev.picks()}
    CLAIM_ORIGIN = {i: c["origin"] for i, c in CL.items()}
    ev.check_content()
    try:
        dc.check_pack()
    except AssertionError as e:
        problems.append(str(e))
    HO, COLL, PAT, DEC = ev.handoffs(), ev.collisions(), ev.patterns(), dc.rows()
    D = numbers.build()
    stamps_of = lambda node: [
        b for b in node.walk() if b.tag == "span" and "stamp" in b.classes
    ]
    kinds_of = lambda node: [b.a.get("data-kind") for b in stamps_of(node)]
    direct = lambda node: [
        k for k in node.kids if k.tag == "span" and "stamp" in k.classes
    ]
    chip_ids = lambda node: [
        n.a["data-ev"] for n in node.walk() if n.tag == "a" and "data-ev" in n.a
    ]

    # ---------------------------------------------------------------- 1. claim ids, chips, stamps
    cited, n_fig, n_tp_fig, n_chip, n_tp_chip, n_stamp, n_pick = set(), 0, 0, 0, 0, 0, 0
    for name, tree in trees.items():
        for node in tree.walk():
            if "data-ev" in node.a:
                cited.add(node.a["data-ev"])
            if node.tag == "span" and "stamp" in node.classes:
                n_stamp += 1
                k = node.a.get("data-kind")
                if (
                    k not in KINDS
                    or node.alltext().strip() != KINDS[k][0]
                    or f"s-{k}" not in node.classes
                ):
                    problems.append(
                        f"{name}: malformed stamp {k!r} {node.alltext()[:30]!r}"
                    )
            if node.tag == "a" and "data-ev" in node.a:
                n_chip += 1
                want = CLAIM_ORIGIN.get(node.a["data-ev"])
                n_tp_chip += want == "tp"
                cls = render._chip_style(want)[1] if want else ""
                got = " ".join(sorted(x for x in node.classes if x != "chip"))
                if got != " ".join(sorted(x for x in cls.split() if x != "chip")):
                    problems.append(
                        f"{name}: chip {node.a['data-ev']} says origin {got}, the evidence says {want}"
                    )
                if (want == "tp") != node.alltext().startswith("3P "):
                    problems.append(
                        f"{name}: claim {node.a['data-ev']} third-party mark disagrees with its origin {want}"
                    )
            if node.tag == "span" and "cgroup" in node.classes:
                ss, kind, ids_ = direct(node), node.a.get("data-kind"), chip_ids(node)
                if (
                    len(ss) != 1
                    or ss[0].a.get("data-kind") != kind
                    or kind not in ("stated", "tp", "read")
                ):
                    problems.append(
                        f"{name}: a chip group has no matching stamp ({kind!r}, {len(ss)} stamps)"
                    )
                elif kind == "read" and ids_:
                    problems.append(f"{name}: an OUR READ group holds claim chips")
                elif kind != "read" and any(
                    CLAIM_KIND[CLAIM_ORIGIN[i]] != kind
                    for i in ids_
                    if i in CLAIM_ORIGIN
                ):
                    problems.append(
                        f"{name}: a {KINDS[kind][0]} chip group holds a chip of another kind"
                    )
            if node.tag == "figure" and "shot" in node.classes:
                n_fig += 1
                f = node.a.get("data-file", "")
                pk = "pick" in node.classes
                want = PICS[f]["origin"] if f in PICS else None
                if pk and (f not in PICKS or node.a.get("data-pick") != PICKS[f]["id"]):
                    problems.append(
                        f"{name}: picked moment {f} is not a row of the picks file"
                    )
                elif want is None:
                    problems.append(f"{name}: figure for unknown picture {f}")
                else:
                    n_tp_fig += want == "tp"
                    own = direct(node)
                    if (
                        node.a.get("data-origin") != want
                        or len(own) != 1
                        or own[0].a.get("data-kind") != PICTURE_KIND[want]
                    ):
                        problems.append(
                            f"{name}: picture {f} is {want} but its figure says {node.a.get('data-origin')} with stamps {[s.a.get('data-kind') for s in own]}"
                        )
            if node.tag == "img" and not any(
                u.tag == "figure" and "shot" in u.classes for u in node.up()
            ):
                problems.append(f"{name}: image outside a figure: {node.a.get('src')}")
            if node.tag == "img" and not (
                node.a.get("alt")
                and node.a.get("width")
                and node.a.get("height")
                and node.a.get("loading") == "lazy"
            ):
                problems.append(
                    f"{name}: image without alt, width, height or lazy loading: {node.a.get('src')}"
                )
            if (
                node.tag == "li"
                and "ev" in node.classes
                and "data-origin" in node.a
                and CLAIM_KIND[node.a["data-origin"]] not in kinds_of(node)
            ):
                problems.append(
                    f"{name}: evidence item {node.a.get('id')} has no {KINDS[CLAIM_KIND[node.a['data-origin']]][0]} stamp"
                )
    problems += [
        f"cited claim id not in the evidence: {i}" for i in sorted(cited - set(CL))
    ]

    # ---------------------------------------------------------------- 2. headings, ids, links, images
    ids = {}
    for name, tree in trees.items():
        if len([n for n in tree.walk() if n.tag == "h1"]) != 1:
            problems.append(f"{name}: expected one h1")
        if not any(n.tag == "title" and n.alltext().strip() for n in tree.walk()):
            problems.append(f"{name}: no title")
        seen = collections.Counter(n.a["id"] for n in tree.walk() if "id" in n.a)
        problems += [f"{name}: id repeated: {i}" for i, c in seen.items() if c > 1]
        ids[name] = set(seen)
    for name, tree in trees.items():
        for node in tree.walk():
            for attr in ("href", "src"):
                ref = node.a.get(attr)
                if (
                    not ref
                    or ref == "#"
                    or ref.startswith(
                        ("http://", "https://", "data:", "mailto:", "url(")
                    )
                ):
                    continue
                f, _, a = ref.partition("#")
                f = f or name
                if f not in raw and not (SITE / f).exists():
                    problems.append(f"{name}: missing file {f}")
                elif f.startswith("img/") and (SITE / f).stat().st_size < 500:
                    problems.append(f"{name}: empty image {f}")
                elif a and f in ids and a not in ids[f]:
                    problems.append(f"{name}: unresolved anchor {f}#{a}")
            if (
                node.tag == "span"
                and "crop" in node.classes
                and "url(" in node.a.get("style", "")
            ):
                m = re.search(r"url\(([^)]+)\)", node.a["style"])
                if m and not (SITE / m.group(1)).exists():
                    problems.append(f"{name}: crop image {m.group(1)} is missing")

    # ---------------------------------------------------------------- 3. stage counts, heat cells, index numbers
    html_all = "\n".join(raw.values())
    want_idx = "Claims by origin: " + ", ".join(
        f"{ev.LABEL[o]} {D['totals']['claims'].get(o, 0):,}" for o in ev.ORIGINS
    )
    if want_idx not in raw.get("index.html", ""):
        problems.append(f"index.html does not show {want_idx!r}")
    if (
        ev.CFG.toml.get("checks", {}).get("artifact_counts", True)
        and (ev.E / "blocks").is_dir()
    ):
        try:
            from teardown_kit import gates
        except ImportError:
            gates = None
        if gates is not None:
            from teardown_kit.contracts import Assignment, Block
            from teardown_kit.runner import read_records

            blocks = read_records(ev.E / "blocks", Block)
            assigns = []
            for cs in ev.CFG.origins[
                0
            ].sets:  # the axis is derived from the first origin's claims, so the page counts that set
                for a_dir in cs.assign:
                    if (ev.E / a_dir).is_dir():
                        assigns += read_records(ev.E / a_dir, Assignment)
            if assigns:
                problems += gates.against_artifact(html_all, blocks, assigns)
    for m in re.finditer(
        r'<tr id="st-[^"]+" data-block="([^"]+)" data-claim-count="(\d+)" data-claims-tour="(\d+)" data-claims-video="(\d+)"',
        html_all,
    ):
        b, site_n, t, v = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
        want_site = sum(
            1
            for c in CL.values()
            if c["origin"] == ev.CFG.origins[0].key and c["stage"] == b
        )
        if site_n != want_site:
            problems.append(
                f"stage {b}: page says {site_n} site claims, the evidence says {want_site}"
            )
        want_t = sum(
            1 for c in CL.values() if c["origin"] == "tour" and c["stage"] == b
        )
        want_v = sum(
            1 for c in CL.values() if c["origin"] == "video" and c["stage"] == b
        )
        if (t, v) != (want_t, want_v):
            problems.append(
                f"stage {b}: page says tour {t}, video {v}; the evidence says {want_t}, {want_v}"
            )
    cross = collections.Counter(
        (s["flow"], s["stage"]) for s in ev.content().get("step", [])
    )
    for m in re.finditer(
        r'<td class="hc heat" data-flow="([^"]+)" data-stage="([^"]+)" data-n="(\d+)"',
        html_all,
    ):
        if int(m.group(3)) != cross.get((m.group(1), m.group(2)), 0):
            problems.append(
                f"heatmap {m.group(1)} x {m.group(2)}: page says {m.group(3)}, the steps say {cross.get((m.group(1), m.group(2)), 0)}"
            )

    # ---------------------------------------------------------------- 4. collision cards
    norm_ = ev.norm
    ctree = trees.get("collisions.html")
    cards = (
        {
            n.a["id"]: n
            for n in ctree.walk()
            if n.tag == "article" and "collision" in n.classes
        }
        if ctree
        else {}
    )
    if ctree and len(cards) != len(COLL.get("card", [])):
        problems.append(
            f"collisions.html shows {len(cards)} cards, collisions.toml has {len(COLL.get('card', []))}"
        )
    for c in COLL.get("card", []) if ctree else []:
        node = cards.get(f"coll-{c['id']}")
        if not node:
            problems.append(f"collisions.html: no card {c['id']}")
            continue
        head = next((k for k in node.kids if k.tag == "header"), None)
        if not head or "read" not in [k.a.get("data-kind") for k in direct(head)]:
            problems.append(f"card {c['id']}: no OUR READ stamp in its header")
        parts = c["left"] + c["right"] + [c["lever"]]
        want_ids = list(
            dict.fromkeys(
                [i for p_ in parts for i in p_.get("claims", [])]
                + c.get("object_claims", [])
                + [c["quote"]["claim"]]
            )
        )
        if set(chip_ids(node)) != set(want_ids):
            problems.append(
                f"card {c['id']}: claims on the page and in the card data differ ({sorted(set(chip_ids(node)) ^ set(want_ids))[:3]})"
            )
        bq = next(
            (n for n in node.walk() if n.tag == "blockquote" and "cq" in n.classes),
            None,
        )
        if not bq:
            problems.append(f"card {c['id']}: no quote")
        else:
            shown = norm_(bq.kids[0].alltext()).strip("\u201c\u201d")
            qid = bq.a.get("data-claim")
            if qid != c["quote"]["claim"] or shown not in norm_(CL[qid]["quote"]):
                problems.append(
                    f"card {c['id']}: the quote on the page is not verbatim from claim {c['quote']['claim']}: {shown[:50]!r}"
                )
            foot = next((k for k in bq.kids if k.tag == "footer"), None)
            if not foot or CLAIM_KIND[CLAIM_ORIGIN[c["quote"]["claim"]]] not in [
                k.a.get("data-kind") for k in direct(foot)
            ]:
                problems.append(
                    f"card {c['id']}: the quote has no stamp of its claim's kind"
                )
        items = [
            n
            for n in node.walk()
            if (n.tag == "li" and "data-read" in n.a)
            or (n.tag == "div" and "lever" in n.classes)
        ]
        if len(items) != len(parts):
            problems.append(
                f"card {c['id']}: {len(items)} sides and levers on the page, {len(parts)} in the card data"
            )
        for it, part in zip(items, parts):
            ks = kinds_of(it)
            why = [CLAIM_ORIGIN[i] for i in part.get("claims", [])]
            if "tp" in why and "tp" not in ks:
                problems.append(
                    f"card {c['id']}: a side rests on a third-party claim without the THIRD-PARTY stamp"
                )
            if "tp" not in why and "tp" in ks:
                problems.append(
                    f"card {c['id']}: a side carries the THIRD-PARTY stamp without a third-party claim"
                )
            if any(CLAIM_KIND[w] == "stated" for w in why) and "stated" not in ks:
                problems.append(
                    f"card {c['id']}: a side rests on a vendor claim without the STATED stamp"
                )
            read_group_present = any(
                g.tag == "span"
                and "cgroup" in g.classes
                and g.a.get("data-kind") == "read"
                for g in it.walk()
            )
            if bool(part.get("read")) != read_group_present:
                problems.append(
                    f"card {c['id']}: a side marked read = {bool(part.get('read'))} shows the opposite OUR READ group"
                )
        mix = next(
            (n for n in node.walk() if n.tag == "footer" and "cmix" in n.classes), None
        )
        k = collections.Counter(CLAIM_ORIGIN[i] for i in want_ids)
        v, t = (
            sum(k[o] for o in ev.ORIGINS if CLAIM_KIND[o] != "tp"),
            sum(k[o] for o in ev.ORIGINS if CLAIM_KIND[o] == "tp"),
        )
        if not mix or (mix.a.get("data-vendor"), mix.a.get("data-tp")) != (
            str(v),
            str(t),
        ):
            problems.append(f"card {c['id']}: source mix disagrees with the claims")
        pics = [n.a.get("data-file") for n in node.walk() if n.tag == "figure"]
        if pics != c["pictures"]:
            problems.append(
                f"card {c['id']}: pictures {pics} differ from the card data {c['pictures']}"
            )

    # ---------------------------------------------------------------- 5. the map
    mt = trees.get("map.html")
    if mt:
        svg_nums = sorted(
            int(n.a["data-e"])
            for n in mt.walk()
            if n.tag == "a" and "map-bg" in n.classes
        )
        panel = {
            int(n.a["id"][3:]): n
            for n in mt.walk()
            if n.tag == "article" and n.a.get("id", "").startswith("ho-")
        }
        strip = sorted(
            int(n.a["data-e"])
            for n in mt.walk()
            if n.tag == "a" and "data-e" in n.a and "map-bg" not in n.classes
        )
        want_n = [h["n"] for h in HO.get("handoff", [])]
        if svg_nums != want_n or sorted(panel) != want_n or strip != want_n:
            problems.append(
                f"map: numbers in the drawing {svg_nums[:3]}.., panel entries {sorted(panel)[:3]}.. and the strip {strip[:3]}.. differ from map.toml {want_n[:3]}..{want_n[-1] if want_n else ''}"
            )
        nodes_on_page = {n.a["data-node"] for n in mt.walk() if "data-node" in n.a}
        if nodes_on_page != {n["id"] for n in HO.get("node", [])}:
            problems.append("map: the nodes drawn differ from map.toml")
        legs = collections.Counter(
            int(n.a["data-e"])
            for n in mt.walk()
            if n.tag == "path" and "map-ln" in n.classes
        )
        for h in HO.get("handoff", []):
            e = panel.get(h["n"])
            if legs[h["n"]] != len(h["legs"]):
                problems.append(
                    f"map: hand-off {h['n']} draws {legs[h['n']]} legs, map.toml has {len(h['legs'])}"
                )
            dashed = [
                n
                for n in mt.walk()
                if n.tag == "path"
                and "map-ln" in n.classes
                and n.a.get("data-e") == str(h["n"])
                and "dsh" in n.classes
            ]
            if bool(dashed) != (h["screen"] == "none"):
                problems.append(
                    f"map: hand-off {h['n']} dashed = {bool(dashed)} but screen = {h['screen']}"
                )
            if e is None:
                continue
            if not chip_ids(e):
                problems.append(f"map: hand-off {h['n']} has no claim chip")
            if (e.a.get("data-screen"), e.a.get("data-kind")) != (
                h["screen"],
                h["kind"],
            ):
                problems.append(
                    f"map: hand-off {h['n']} panel says {e.a.get('data-screen')}/{e.a.get('data-kind')}, map.toml {h['screen']}/{h['kind']}"
                )
            if bool(h.get("read")) != any(
                g.a.get("data-kind") == "read"
                for g in e.walk()
                if g.tag == "span" and "cgroup" in g.classes
            ):
                problems.append(
                    f"map: hand-off {h['n']} read = {bool(h.get('read'))} shows the opposite OUR READ group"
                )
            if h["screen"] == "none" and "not visible" not in e.alltext():
                problems.append(
                    f"map: hand-off {h['n']} is dashed but does not say not visible"
                )
            shown = [n.a.get("data-file") for n in e.walk() if n.tag == "figure"]
            if shown != h.get("screens", []):
                problems.append(
                    f"map: hand-off {h['n']} pictures {shown} differ from map.toml"
                )
            if "decisions.html" not in trees:
                continue
            want_d = sorted(r["id"] for r in DEC if h["n"] in r["handoffs"])
            got_d = sorted(
                n.a["href"].split("#")[1]
                for n in e.walk()
                if n.tag == "a" and n.a.get("href", "").startswith("decisions.html#")
            )
            if want_d != got_d:
                problems.append(
                    f"map: hand-off {h['n']} links decisions {got_d}, the decisions list {want_d}"
                )

    # ---------------------------------------------------------------- 6. design decisions
    dt = trees.get("decisions.html")
    if dt:
        drows = [
            n.a["href"][1:] for n in dt.walk() if n.tag == "a" and "row" in n.classes
        ]
        dets = {
            n.a["id"]: n for n in dt.walk() if n.tag == "article" and "det" in n.classes
        }
        if drows != [r["id"] for r in DEC] or sorted(dets) != sorted(
            r["id"] for r in DEC
        ):
            problems.append(
                f"decisions.html: {len(drows)} rows and {len(dets)} details, decisions.toml has {len(DEC)}"
            )
        n_res = 0
        for r in DEC:
            d = dets.get(r["id"])
            if d is None:
                continue
            n_res += r["screen"] in dc.RESULT_SCREENS
            fg = next((n for n in d.walk() if n.tag == "figure"), None)
            if (
                fg is None
                or fg.a.get("data-file") != r["pic_key"]
                or r["pic_key"] not in PICS
                or not (ev.ROOT / r["pic"]).exists()
            ):
                problems.append(
                    f"decision {r['id']}: its screen {r['pic_key']} is not on the page or not on disk"
                )
            elif (fg.a.get("data-box") or "") != (
                ",".join(str(v) for v in r["box"]) if r["box"] else ""
            ):
                problems.append(
                    f"decision {r['id']}: the marked region on the page differs from decisions.toml"
                )
            ids_ = set(chip_ids(d))
            if ids_ != set(r["claims"]) | set(r["why_claims"]):
                problems.append(
                    f"decision {r['id']}: claims on the page {sorted(ids_)} differ from decisions.toml"
                )
            key = f"{r['term']['lens']}:{r['term']['id']}" if r["term"] else "new"
            if d.a.get("data-term") != key or (
                r["term"] and key not in dc.lens_terms()
            ):
                problems.append(
                    f"decision {r['id']}: lens term {d.a.get('data-term')!r} is not the term of decisions.toml or not in the kit's lenses"
                )
            why = next(
                (n for n in d.walk() if n.tag == "dd" and "data-basis" in n.a), None
            )
            if (
                why is None
                or why.a["data-basis"] != r["why_basis"]
                or (r["why_basis"] == "OUR READ") != ("read" in kinds_of(why))
            ):
                problems.append(
                    f"decision {r['id']}: the reason's stamp does not follow its basis {r['why_basis']}"
                )
            if r["seen"] == "ui-string" and "UI text only" not in d.alltext():
                problems.append(
                    f"decision {r['id']}: seen only in UI text but not marked"
                )
            if "read" not in [
                k.a.get("data-kind")
                for dd in d.walk()
                if dd.tag == "dd"
                for k in direct(dd)
            ]:
                problems.append(
                    f"decision {r['id']}: no OUR READ stamp (the version for the reader's product is our reading)"
                )
        if n_res / max(len(DEC), 1) < dc.MIN_RESULT_SHARE:
            problems.append(
                f"decisions: fewer than {dc.MIN_RESULT_SHARE:.0%} on the result screens"
            )

    # ---------------------------------------------------------------- 7. patterns, evidence, gallery, method
    pt = trees.get("patterns.html")
    if pt:
        prow = [
            n.a["href"][1:] for n in pt.walk() if n.tag == "a" and "row" in n.classes
        ]
        pdet = {
            n.a["id"]: n for n in pt.walk() if n.tag == "article" and "det" in n.classes
        }
        if prow != [p["id"] for p in PAT] or sorted(pdet) != sorted(
            p["id"] for p in PAT
        ):
            problems.append(
                f"patterns.html shows {len(prow)} rows, out/replicate/patterns.jsonl has {len(PAT)}"
            )
        for p in PAT:
            d = pdet.get(p["id"])
            if d is not None and not set(p["why_it_works"]) <= set(chip_ids(d)):
                problems.append(
                    f"pattern {p['id']}: not every claim of patterns.jsonl is on the page"
                )
    if "evidence.html" in trees:
        evl = [
            n
            for n in trees["evidence.html"].walk()
            if n.tag == "li" and "ev" in n.classes
        ]
        ev_ids = {n.a["id"][3:] for n in evl}
        cited_elsewhere = {
            i
            for name, t in trees.items()
            if name != "evidence.html"
            for n in t.walk()
            if "data-ev" in n.a
            for i in [n.a["data-ev"]]
        }
        if ev_ids != cited_elsewhere:
            problems.append(
                f"evidence.html lists {len(ev_ids)} claims, the other pages cite {len(cited_elsewhere)}"
            )
    gal = trees.get("gallery.html")
    if gal:
        in_gal = sorted(
            n.a.get("data-pick", "")
            for n in gal.walk()
            if n.tag == "figure" and "pick" in n.classes
        )
        if in_gal != sorted(p["id"] for p in PICKS.values()):
            problems.append(
                f"gallery.html shows {len(in_gal)} picked moments, the picks files have {len(PICKS)}"
            )
    mmss = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"
    for name, tree in trees.items():
        for node in tree.walk():
            if node.tag == "figure" and "pick" in node.classes:
                n_pick += 1
                pk = PICKS.get(node.a.get("data-file", ""))
                link = next(
                    (n for n in node.walk() if n.tag == "a" and "watch" in n.classes),
                    None,
                )
                if pk and (
                    not link
                    or link.a.get("href") != pk["link"]
                    or link.alltext().strip() != f"Watch at {mmss(pk['t'])}"
                ):
                    problems.append(
                        f"{name}: pick {node.a.get('data-file')} has no correct deep link to its video at the frame time"
                    )
                if (
                    pk
                    and not (
                        SITE / next(n.a["src"] for n in node.walk() if n.tag == "img")
                    ).is_file()
                ):
                    problems.append(
                        f"{name}: pick {node.a.get('data-file')} has no frame on disk"
                    )
    mth = trees.get("method.html")
    if mth:
        got = {
            n.a["data-stage"]: n.a["data-n"]
            for n in mth.walk()
            if n.tag == "li" and "data-n" in n.a
        }
        mo = D["moments"]
        want = {
            "videos": mo["videos"],
            "clips": mo["clips"],
            "picks": mo["picks"],
            "frames": mo["frames_judged"],
            "best": mo["picks"],
        }
        if got != {k: str(v) for k, v in want.items()}:
            problems.append(
                f"method.html funnel says {got}, the evidence files say {want}"
            )
        mc = D["moments_cost"]
        calls = {
            "clips": mc["clips"]["calls"],
            "frames": mc["frames"]["calls"] + mc["frames_3p"]["calls"],
            "images": mc["images"]["calls"] + mc["screens"]["calls"],
        }
        rows_ = {
            n.a["data-stage"]: n.a["data-calls"]
            for n in mth.walk()
            if n.tag == "tr" and "data-calls" in n.a
        }
        if rows_ != {k: str(v) for k, v in calls.items()}:
            problems.append(
                f"method.html cost table says {rows_}, the usage files say {calls}"
            )
        tot = next(
            (
                n.a.get("data-cost")
                for n in mth.walk()
                if n.tag == "b" and "data-cost" in n.a
            ),
            None,
        )
        if (
            tot is None
            or abs(float(tot) - sum(v["cost"] for v in mc.values())) > 0.0006
        ):
            problems.append(
                f"method.html moments cost {tot} differs from the usage files"
            )

    print(
        "problems:",
        problems or "none",
        f"| pages: {len(raw)} | claim ids cited: {len(cited)} | chips: {n_chip} ({n_tp_chip} third-party) | figures: {n_fig} ({n_tp_fig} third-party) "
        f"| picks shown: {n_pick} | stamps: {n_stamp} | cards: {len(cards)} | map: {len(HO.get('handoff', []))} hand-offs | decisions: {len(DEC)} | patterns: {len(PAT)}",
    )
    return 1 if problems else 0


if __name__ == "__main__":  # pragma: no cover - convenience
    sys.exit(check(Path.cwd()))

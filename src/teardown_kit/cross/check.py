"""Check the built pages against the subjects' evidence and recompute every score from what the pages show (`teardown-kit cross check`).

It parses the pages (never the model's rows) and fails, one tagged line per problem, when:
  [structure]  a page lacks one h1, the tab bar or its current tab; an id repeats; an offline rule is broken (external script, style or picture)
  [anchor]     a link or fragment does not resolve; an image is missing, lacks size or lazy loading
  [a11y]       a picture frame has no role and label; a control has no name
  [stamp]      a stamp is not one of the four, says another word than its kind, a picture or evidence row has none or the wrong one
  [evidence]   an evidence row cites a claim, review, decision, pattern or gap that is not in the subject's files, quotes it inexactly, or differs from the stored list
  [picture]    a picture a page shows is not on disk, or its box differs from the decision's
  [score]      J, E, C, value, priority or rank cannot be recomputed from the weights and from what the pages show; a page disagrees with out/*.jsonl
  [grid]       a decision sits in no cell or in two; a cell cites a decision that does not exist; a convergence label disagrees with the options the cells show
  [backlog]    a source pattern is in no row or two rows; a cited claim does not exist; a brief-derived source lacks its mark
  [count]      a number on the overview or method page disagrees with the evidence files
  [weights]    the Re-weight page's data, controls, presets or engine differ from the scorer, or the engine (run under node or bun) ranks differently
  [pack]       an out/ file is not what the pack would write now
  [money]      a money rule fails, or money.html or playbooks.html is not what `teardown-kit money build` writes now
  [hygiene]    a banned word, a placeholder or a rendering accident (None, NaN, undefined) in our own prose
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from html import unescape
from pathlib import Path

from teardown_kit.cross import moneypages, rw
from teardown_kit.cross import site as cs
from teardown_kit.cross import weights as wt
from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.corpus import norm
from teardown_kit.cross.pack import Pack
from teardown_kit.cross.shell import ASSETS, BANNED, RENDER_ACCIDENT, nav_for, tabs
from teardown_kit.site import stamp as st
from teardown_kit.site.check import Node, parse

R2 = lambda x: round(x + 1e-9, 2)
RW_RUN = ASSETS / "rw_run.js"


def txt(n: Node) -> str:
    return re.sub(r"\s+", " ", n.alltext()).strip()


def num(s: str) -> float:
    return float(re.sub(r"[^\d.\-]", "", s))


def js_runtime() -> str | None:
    """node, else bun: whatever can run the Re-weight engine headless."""
    return shutil.which("node") or shutil.which("bun")


class Checker:
    def __init__(
        self,
        an: Analysis,
        site_dir: Path | None = None,
        js: str = "require",
        parse_cache: dict | None = None,
    ):
        """`js`: `require` fails when no node or bun can run the parity gate; `skip` leaves that gate out (and says so). `parse_cache` keeps parsed pages between runs (the self-test)."""
        self.an, self.p = an, an.p
        self.site = Path(site_dir) if site_dir else an.p.site
        self.js = js
        self.problems: list[str] = []
        self.notes: list[str] = []
        self.W = an.W
        self.c = an.corpus
        self.rwd = None
        self.raw = {f.stem: f.read_text() for f in sorted(self.site.glob("*.html"))}
        cache = {} if parse_cache is None else parse_cache
        self.T = {}
        for n, h in self.raw.items():
            key = hashlib.md5(h.encode()).digest()
            if key not in cache:
                cache[key] = parse(h)
            self.T[n] = cache[key]
        self.title = self.p.site_title
        self.nav = nav_for(self.p)
        self.KINDS = {k: v[0] for k, v in st.KINDS.items()}
        self.share = self.W["job"]["pain_share"]
        self.rweight = {int(k): v for k, v in self.W["job"]["r_weight"].items()}

    def bad(self, cat: str, page: str, msg: str) -> None:
        self.problems.append(f"[{cat}] {page}: {msg}")

    # ------------------------------------------------------------------ 1. structure, links, images, accessibility, hygiene
    def structure(self) -> None:
        if set(self.raw) != set(self.nav):
            self.bad(
                "structure",
                "site",
                f"pages are {sorted(self.raw)}, expected {sorted(self.nav)}",
            )
        # pages built by others (`[[link]]` with a `tab`) carry their own copy of the tab bar; a new tab makes it stale
        labels = [t for _, _, t in tabs(self.p, self.nav)]
        for x in self.p.cfg.get("link", []):
            f = self.p.site / x["href"]
            if x.get("tab") and f.is_file():
                bar = re.search(r'<nav class="tabs".*?</nav>', f.read_text(), re.DOTALL)
                got = re.findall(r">([^<]+)</a>", bar[0]) if bar else []
                if [unescape(g) for g in got] != labels:
                    self.bad(
                        "structure", x["tab"], f"tab bar is {got}: rebuild that page"
                    )
        ids_by_page = {}
        for name, tree in self.T.items():
            if len(list(tree.find("h1"))) != 1:
                self.bad("structure", name, "needs exactly one h1")
            if not any(
                n.tag == "title" and txt(n).endswith(f"| {self.title}")
                for n in tree.walk()
            ):
                self.bad(
                    "structure", name, "title is missing or not in the site pattern"
                )
            links = [
                (a.a.get("href"), a.a.get("aria-current"))
                for t in tree.find("nav", cls="tabs")
                for a in t.find("a")
            ]
            if [h for h, _ in links] != [h for _, h, _ in tabs(self.p, self.nav)]:
                self.bad(
                    "structure", name, f"tab bar links are {[h for h, _ in links]}"
                )
            cur = [h for h, c in links if c == "page"]
            if cur != [f"{name}.html"]:
                self.bad("structure", name, f"current tab is {cur}")
            ids = [n.a["id"] for n in tree.walk() if "id" in n.a]
            for i, c in Counter(ids).items():
                if c > 1:
                    self.bad("structure", name, f"id {i} repeats {c} times")
            ids_by_page[name] = set(ids)
            for n in tree.walk():
                if (n.tag == "script" and "src" in n.a) or (
                    n.tag == "link" and n.a.get("rel") == "stylesheet"
                ):
                    self.bad(
                        "structure",
                        name,
                        "external script or stylesheet (the site must work offline)",
                    )
                if n.tag == "img":
                    if not (self.site / n.a.get("src", "<none>")).is_file():
                        self.bad(
                            "anchor",
                            name,
                            f"picture {n.a.get('src')} is not in the site folder",
                        )
                    if (
                        "alt" not in n.a
                        or not n.a.get("width")
                        or not n.a.get("height")
                        or n.a.get("loading") != "lazy"
                    ):
                        self.bad(
                            "anchor",
                            name,
                            f"picture {n.a.get('src')} lacks alt, size or lazy loading",
                        )
                    if n.a.get("src", "").startswith("http"):
                        self.bad("structure", name, "external picture")
                if n.tag == "button" and not txt(n):
                    self.bad("a11y", name, "a button has no text")
                if (
                    n.tag in ("select", "input")
                    and not n.a.get("aria-label")
                    and not (
                        n.a.get("id")
                        and [
                            lb
                            for lb in tree.walk()
                            if lb.tag == "label" and lb.a.get("for") == n.a.get("id")
                        ]
                    )
                ):
                    self.bad("a11y", name, f"a {n.tag} has no aria-label or label")
                if "crop" in n.classes and (
                    n.a.get("role") != "img" or not n.a.get("aria-label")
                ):
                    self.bad(
                        "a11y", name, "a picture frame has no role=img and aria-label"
                    )
        for name, tree in self.T.items():
            for a in tree.find("a", href=True):
                h = a.a["href"]
                if h.startswith("http"):
                    if a.a.get("rel") != "noopener" or a.a.get("target") != "_blank":
                        self.bad(
                            "anchor",
                            name,
                            f"external link {h[:60]} lacks target=_blank rel=noopener",
                        )
                    continue
                path, _, frag = h.partition("#")
                # a `[[link]]` page built by others sits outside the site folder: it must exist, seen from the configured one
                if "/" in path and (self.p.site / path).is_file():
                    continue
                page = (
                    path[:-5]
                    if path.endswith(".html")
                    else (name if not path else None)
                )
                if page not in ids_by_page:
                    self.bad(
                        "anchor", name, f"link {h} goes to a page that does not exist"
                    )
                elif frag and frag not in ids_by_page[page]:
                    self.bad(
                        "anchor", name, f"link {h} goes to an id that does not exist"
                    )
        for name, tree in self.T.items():
            prose: list[str] = []
            for n in tree.walk():
                if n.tag in ("script", "style", "q", "title", "option") or any(
                    u.tag in ("script", "style", "q") for u in n.up()
                ):
                    continue
                if "src" in n.classes or any("src" in u.classes for u in n.up()):
                    continue
                prose += n.text
            body = " ".join(prose)
            if m := BANNED.search(body):
                self.bad("hygiene", name, f"banned word '{m.group(0)}'")
            if m := RENDER_ACCIDENT.search(body):
                self.bad("hygiene", name, f"'{m.group(0)}' in the page text")

    # ------------------------------------------------------------------ 2. stamps and evidence rows
    def stamps(self) -> None:
        for name, tree in self.T.items():
            for s in tree.find("span", cls="stamp"):
                k = s.a.get("data-kind")
                if (
                    k not in self.KINDS
                    or txt(s) != self.KINDS[k]
                    or f"s-{k}" not in s.classes
                ):
                    self.bad(
                        "stamp",
                        name,
                        f"stamp '{txt(s)}' kind {k} is not one of the four",
                    )
            for c in tree.find("span", cls="crop"):
                k = c.a.get("data-stamp")
                inside = [s.a.get("data-kind") for s in c.find("span", cls="stamp")]
                if k not in self.KINDS or inside != [k]:
                    self.bad(
                        "stamp",
                        name,
                        f"picture frame {c.a.get('data-shot', c.a.get('aria-label'))} carries stamps {inside}, expected [{k}]",
                    )
            for li in tree.find("li", cls="ev"):
                k = li.a.get("data-stamp")
                inside = [s.a.get("data-kind") for s in li.find("span", cls="stamp")]
                if k not in self.KINDS or inside != [k]:
                    self.bad(
                        "stamp",
                        name,
                        f"evidence row {li.a.get('data-r')} carries stamps {inside}, expected [{k}]",
                    )

    def ev_check(self, name: str, li: Node) -> None:
        k, p, r, st_ = (
            li.a.get("data-k"),
            li.a.get("data-p"),
            li.a.get("data-r"),
            li.a.get("data-stamp"),
        )
        q = txt(next(li.find("q"))) if list(li.find("q")) else ""
        full = q.endswith("…")
        q0 = q[:-1].rstrip() if full else q
        match = (
            (lambda t: norm(t).startswith(q0)) if full else (lambda t: norm(t) == q0)
        )
        c = self.c
        try:
            if k == "claim":
                cl = c.claims(p)[r]
                if not match(cl["quote"]):
                    self.bad("evidence", name, f"claim {p}:{r} is quoted inexactly")
                if st_ != ("tp" if cl["origin"] == "tp" else "stated"):
                    self.bad(
                        "stamp",
                        name,
                        f"claim {p}:{r} is {cl['origin']} but stamped {st_}",
                    )
                a = next(li.find("a"), None)
                if a is None or a.a.get("href") != cl["url"]:
                    self.bad(
                        "evidence", name, f"claim {p}:{r} does not link its source URL"
                    )
            elif k == "review":
                if not match(norm(c.reviews(p)[r].get("text"))):
                    self.bad("evidence", name, f"review {p}:{r} is quoted inexactly")
                if st_ != "tp":
                    self.bad("stamp", name, f"review {p}:{r} must be THIRD-PARTY")
            elif k in ("decision", "pattern"):
                row = (self.DEC if k == "decision" else self.PAT)[p][r]
                if not match(row["title"]):
                    self.bad("evidence", name, f"{k} {p}:{r} title differs")
                if k == "decision" and st_ != c.decision_stamp(row):
                    self.bad(
                        "stamp",
                        name,
                        f"decision {p}:{r} is stamped {st_}, its picture says {c.decision_stamp(row)}",
                    )
            elif k == "gap":
                f, _, ln = r.rpartition(":")
                if c.quote_in(p, f, q0.rstrip("…")) != int(ln):
                    self.bad("evidence", name, f"gap quote not at {p}/{f}:{ln}")
                if st_ != "read":
                    self.bad("stamp", name, f"gap {p}:{r} must be OUR READ")
            elif k == "theme":
                if st_ != "read":
                    self.bad("stamp", name, f"theme {p}:{r} must be OUR READ")
            elif k == "measure":
                if q != self.an.refs.measure_text(r):
                    self.bad(
                        "evidence",
                        name,
                        f"count {r} reads '{q}', recomputed '{self.an.refs.measure_text(r)}'",
                    )
            else:
                self.bad("evidence", name, f"unknown evidence kind {k}")
        except KeyError:
            self.bad("evidence", name, f"{k} {p}:{r} is not in the subject's files")

    # ------------------------------------------------------------------ 3. jobs
    def jobs(self) -> dict[str, float]:
        t = self.T["jobs"]
        rows = list(t.find("tr", data_row=True))
        jm = {j["id"]: j for j in self.an.jobs}
        if len(rows) != len(jm):
            self.bad("count", "jobs", f"{len(rows)} job rows, the data holds {len(jm)}")
        stored_ev = {j["id"]: j["ev"] for j in self.an.model()["jobs"]}
        jscore = {}
        for r in rows:
            did = r.a["data-open"]
            jid = did[4:]
            f, p, rr, J, E = (
                num(r.a[k]) for k in ("data-f", "data-p", "data-r", "data-j", "data-e")
            )
            j = jm.get(jid)
            if not j or (j["f"], j["p"], j["r"]) != (f, p, rr):
                self.bad("score", "jobs", f"{jid} f, p, r differ from jobs.toml")
            if R2(((1 - self.share) * f + self.share * p) * self.rweight[int(rr)]) != J:
                self.bad(
                    "score",
                    "jobs",
                    f"{jid} J {J} is not ((1 - pain_share) f + pain_share p) x weight",
                )
            jscore[jid] = J
            det = next(t.find("section", id=did), None)
            if det is None:
                self.bad("anchor", "jobs", f"{jid} has no detail section")
                continue
            evs = list(det.find("li", cls="ev"))
            prods = {e.a["data-p"] for e in evs}
            parts = {"any": 1, "two_products": int(len(prods) >= 2), "three_products": int(len(prods) >= 3),
                     "third_party": int(any(e.a["data-stamp"] == "tp" or e.a["data-k"] == "theme" for e in evs)), "built_for": int(any(e.a["data-k"] in ("decision", "pattern") for e in evs))}  # fmt: skip
            shown = [
                int(x.alltext()[1])
                for x in det.find("span", cls="tag")
                if re.match(r"\+[01] ", x.alltext())
            ]
            if shown != list(parts.values()) or sum(parts.values()) != E:
                self.bad(
                    "score",
                    "jobs",
                    f"{jid} E parts {shown} (E {E}) cannot be recomputed from its evidence rows {list(parts.values())}",
                )
            stored = [
                (e["k"], e["p"], str(e["r"] or "")) for e in stored_ev.get(jid, [])
            ]
            if [(e.a["data-k"], e.a["data-p"], e.a["data-r"]) for e in evs] != stored:
                self.bad(
                    "evidence",
                    "jobs",
                    f"{jid} evidence rows differ from the stored list",
                )
            for e in evs:
                self.ev_check("jobs", e)
        ranks = [int(r.a["data-order"]) for r in rows]
        order = sorted(
            rows,
            key=lambda r: (-num(r.a["data-j"]), -num(r.a["data-e"]), r.a["data-open"]),
        )
        if [r.a["data-open"] for r in order] != [
            r.a["data-open"] for r in sorted(rows, key=lambda r: int(r.a["data-order"]))
        ] or ranks != list(range(1, len(rows) + 1)):
            self.bad(
                "score",
                "jobs",
                "rank order is not J descending, then E descending, then id",
            )
        return jscore

    # ------------------------------------------------------------------ shared maths
    def item_J(self, job_ids, jscore) -> float:
        v = sorted((jscore[j] for j in job_ids), reverse=True)
        if not v:  # a parked type that serves no job scores 0, as in analysis.py
            return 0.0
        return R2(
            v[0]
            + min(
                self.W["item"]["breadth_cap"],
                self.W["item"]["breadth_bonus"] * (len(v) - 1),
            )
        )

    def conv_label(self, opts_by_product: dict) -> tuple[str, int]:
        cv = self.W["convergence_label"]
        cnt = Counter(o for s in opts_by_product.values() for o in set(s))
        seen = len(opts_by_product)
        if not seen:
            return "none", 0
        k = max(cnt.values())
        n2 = sum(1 for n in cnt.values() if n >= 2)
        return (
            "single"
            if seen == 1
            else "converged"
            if k >= cv["converged_k"] and k / seen >= cv["converged_share"]
            else "split"
            if n2 >= 2
            else "mixed"
        ), k

    # ------------------------------------------------------------------ 4. grid
    def grid(self, jscore) -> dict:
        t, c, order = self.T["grid"], self.c, self.p.order
        types = {x["id"]: x for x in self.an.grid}
        rows = list(t.find("tr", data_row=True))
        if len(rows) != len(types):
            self.bad(
                "count", "grid", f"{len(rows)} type rows, grid.toml holds {len(types)}"
            )
        seen_dec: Counter = Counter()
        values = {}
        for r in rows:
            tid = r.a["data-open"][4:]
            ty = types.get(tid)
            if not ty:
                self.bad("grid", "grid", f"row {tid} is not in grid.toml")
                continue
            lab2key = {o["label"]: o["key"] for o in ty["options"]}
            opts_by_p = {}
            shown_products = set()
            for cell in r.find("div", cls="cell"):
                s = cell.a["data-p"]
                shown_products.add(s)
                ids = cell.a["data-dec"].split()
                missing = [i for i in ids if i not in self.DEC.get(s, {})]
                for i in ids:
                    seen_dec[(s, i)] += 1
                for i in missing:
                    self.bad(
                        "grid",
                        "grid",
                        f"{tid} cell {s} cites decision {i} that does not exist",
                    )
                if ids != list(ty.get("cell", {}).get(s, {}).get("ids", [])):
                    self.bad(
                        "grid",
                        "grid",
                        f"{tid} {s} decision ids {ids} differ from grid.toml",
                    )
                if missing:
                    continue
                opts = [lab2key.get(txt(o)) for o in cell.find("span", cls="tag")]
                if None in opts:
                    self.bad(
                        "grid",
                        "grid",
                        f"{tid} {s} shows an option label that is not in its type",
                    )
                opts_by_p[s] = opts
                d0 = self.DEC[s][ids[0]]
                crop = next(cell.find("span", cls="crop"), None)
                want = c.decision_stamp(d0)
                if cell.a["data-stamp"] != want or (
                    crop is not None and crop.a.get("data-stamp") != want
                ):
                    self.bad(
                        "stamp",
                        "grid",
                        f"{tid} {s} cell stamp is {cell.a['data-stamp']}, the picture says {want}",
                    )
                if d0["seen"] == "screen":
                    if crop is None or crop.a.get("data-shot") != f"{s}/{d0['screen']}":
                        self.bad(
                            "picture",
                            "grid",
                            f"{tid} {s} crop is not {s}/{d0['screen']}",
                        )
                    elif not (self.p.subject(s).path / d0["screen"]).is_file():
                        self.bad(
                            "picture",
                            "grid",
                            f"{tid} {s} picture {d0['screen']} is not on disk",
                        )
                    else:
                        box = ",".join(
                            f"{v:g}" for v in (d0["box"] or (0, 0, 100, 100))
                        )
                        if crop.a.get("data-box") != box:
                            self.bad(
                                "picture",
                                "grid",
                                f"{tid} {s} crop box {crop.a.get('data-box')} differs from the decision's {box}",
                            )
                elif crop is not None and "data-shot" in crop.a:
                    self.bad(
                        "picture",
                        "grid",
                        f"{tid} {s} shows a picture for a UI-text decision",
                    )
            for s in order:
                if s not in shown_products and not list(r.find("span", cls="ns")):
                    self.bad("grid", "grid", f"{tid} {s} is blank without 'not seen'")
            label, k = self.conv_label(opts_by_p)
            cvc = next(r.find("td", cls="cv-col"))
            shown, small = (
                txt(next(cvc.find("span", cls="cv"))),
                txt(next(cvc.find("small"))),
            )
            if (
                shown != label
                or small != f"{k} of {len(opts_by_p)}"
                or r.a["data-conv"] != label
            ):
                self.bad(
                    "grid",
                    "grid",
                    f"{tid} convergence shows '{shown}, {small}', recomputed from the cells: {label}, {k} of {len(opts_by_p)}",
                )
            det = next(t.find("section", id=f"det-{tid}"), None)
            if det is None:
                self.bad("anchor", "grid", f"{tid} has no detail section")
                continue
            m_ = re.fullmatch(
                r"value = J x E x C = ([\d.]+) x (\d) x ([\d.]+) = ([\d.]+) \(rank (\d+) of (\d+)\)",
                txt(next(det.find("p", cls="formula"))),
            )
            if not m_:
                self.bad(
                    "score",
                    "grid",
                    f"{tid} formula line unreadable: {txt(next(det.find('p', cls='formula')))}",
                )
                continue
            J, E, C, V = float(m_[1]), int(m_[2]), float(m_[3]), float(m_[4])
            e_shown = [
                int(x.alltext()[1])
                for x in det.find("span", cls="tag")
                if re.match(r"\+[01] ", x.alltext())
            ]
            dec_all = [
                (s, i)
                for s in order
                for i in ty.get("cell", {}).get(s, {}).get("ids", [])
            ]
            tp = any(
                c.decision_stamp(self.DEC[s][i]) == "tp" for s, i in dec_all
            ) or any(
                c.claims(s).get(x, {}).get("origin") == "tp"
                for s, i in dec_all
                for x in self.DEC[s][i]["claims"]
            )
            obs = any(
                self.DEC[s][i]["seen"] == "screen"
                and c.decision_stamp(self.DEC[s][i]) in ("stated", "tp")
                for s, i in dec_all
            )
            parts = [
                1 if dec_all else 0,
                int(len(dec_all) >= 3),
                int(tp),
                int(len(opts_by_p) >= 2),
                int(obs),
            ]
            if e_shown != parts or sum(parts) != E:
                self.bad(
                    "score",
                    "grid",
                    f"{tid} E parts {e_shown} (E {E}) cannot be recomputed ({parts})",
                )
            if J != self.item_J(ty["jobs"], jscore):
                self.bad(
                    "score",
                    "grid",
                    f"{tid} J {J} is not the highest job score plus the breadth bonus ({self.item_J(ty['jobs'], jscore)})",
                )
            step = self.W["item"]["convergence_step"]
            if C != R2(1 + step * (max(k, 1) - 1)):
                self.bad(
                    "score",
                    "grid",
                    f"{tid} C {C} is not 1 + {step:g} x (k - 1) with k {k}",
                )
            want_v = R2(J * E ** self.W["item"]["e_exponent"] * C)
            if V != want_v or num(r.a["data-value"]) != V:
                self.bad(
                    "score", "grid", f"{tid} value {V} is not J x E x C = {want_v}"
                )
            values[tid] = (V, int(m_[5]))
        cover = {(s, i) for s in order for i in self.DEC[s]}
        if set(seen_dec) != cover or any(n != 1 for n in seen_dec.values()):
            missing, dup = (
                cover - set(seen_dec),
                [k for k, n in seen_dec.items() if n > 1],
            )
            self.bad(
                "grid",
                "grid",
                f"decisions in no cell: {sorted(missing)[:6]}; in two cells: {dup[:6]}",
            )
        for pos, tid in enumerate(sorted(values, key=lambda i: (-values[i][0], i)), 1):
            if values[tid][1] != pos:
                self.bad(
                    "score",
                    "grid",
                    f"{tid} says rank {values[tid][1]}, value order gives {pos}",
                )
        return values

    # ------------------------------------------------------------------ 5. backlog
    def prio(self, fit: dict, V: float, eff: str) -> int:
        pr, total = self.W["priority"], sum(fit.values())
        if total < pr["min_fit_p2"] or any(
            fit[k] < int(pr["fit_min"].get(k, 0)) for k in self.an.fit_keys
        ):
            return 3
        if (
            V >= pr["p1_value"]
            and total >= pr["min_fit_p1"]
            and not (self.W["item"]["effort_mode"] == "as-is" and eff == "L")
        ):
            return 1
        return 2 if V >= pr["p2_value"] else 3

    def backlog(self, jscore) -> dict:
        t, c, order, W = self.T["backlog"], self.c, self.p.order, self.W
        ev = W["priority"]["effort_value"]
        inv = {v: k for k, v in ev.items()}
        rows = list(t.find("tr", data_row=True))
        raw_rows = self.an.backlog_raw
        if len(rows) != len(raw_rows):
            self.bad(
                "count",
                "backlog",
                f"{len(rows)} rows, backlog.toml holds {len(raw_rows)}",
            )
        by_id = {b["id"]: b for b in raw_rows}
        used: Counter = Counter()
        out = {}
        for r in rows:
            bid = r.a["data-open"][4:]
            b = by_id.get(bid)
            det = next(t.find("section", id=f"det-{bid}"), None)
            if b is None or det is None:
                self.bad(
                    "backlog",
                    "backlog",
                    f"{bid} is not in backlog.toml or has no detail",
                )
                continue
            pats = [li for li in det.find("li") if "data-pat" in li.a]
            products: list[str] = []
            for li in pats:
                s, _, pid = li.a["data-pat"].partition(":")
                used[(s, pid)] += 1
                if pid not in self.PAT.get(s, {}):
                    self.bad(
                        "backlog",
                        "backlog",
                        f"{bid} cites pattern {s}:{pid} that does not exist",
                    )
                    continue
                if s not in products:
                    products.append(s)
                ids = li.a.get("data-claims", "").split()
                if ids != self.PAT[s][pid]["claims"]:
                    self.bad(
                        "backlog",
                        "backlog",
                        f"{bid} {s}:{pid} claim ids differ from the pattern's",
                    )
                for x in ids:
                    if x not in c.claims(s):
                        self.bad(
                            "backlog",
                            "backlog",
                            f"{bid} {s}:{pid} cites claim {x} that does not exist",
                        )
                if self.PAT[s][pid]["derived"] and "derived from the briefs" not in txt(
                    li
                ):
                    self.bad(
                        "backlog",
                        "backlog",
                        f"{bid} {s}:{pid} is derived from the briefs but not marked",
                    )
                if not self.PAT[s][pid]["derived"] and "derived from the briefs" in txt(
                    li
                ):
                    self.bad(
                        "backlog",
                        "backlog",
                        f"{bid} {s}:{pid} is marked derived but is not",
                    )
            if {
                s: [
                    li.a["data-pat"].split(":", 1)[1]
                    for li in pats
                    if li.a["data-pat"].startswith(s + ":")
                ]
                for s in products
            } != {s: v for s, v in b["sources"].items() if v}:
                self.bad(
                    "backlog", "backlog", f"{bid} sources differ from backlog.toml"
                )
            if r.a["data-products"].split() != products:
                self.bad(
                    "backlog",
                    "backlog",
                    f"{bid} product list {r.a['data-products']} differs from its sources {products}",
                )
            shots = list(det.find("span", cls="crop"))
            for sh in shots:
                s, _, rel = sh.a["data-shot"].partition("/")
                if not (self.p.subject(s).path / rel).is_file():
                    self.bad(
                        "picture",
                        "backlog",
                        f"{bid} picture {sh.a['data-shot']} is not on disk",
                    )
                elif sh.a["data-stamp"] != c.picture_origin(s, rel):
                    self.bad(
                        "stamp",
                        "backlog",
                        f"{bid} picture {sh.a['data-shot']} is stamped {sh.a['data-stamp']}, its origin says {c.picture_origin(s, rel)}",
                    )
            f_ = txt(next(det.find("p", cls="formula")))
            m_ = re.fullmatch(
                r"value = J x E x C = ([\d.]+) x (\d) x ([\d.]+) = ([\d.]+)", f_
            )
            if not m_:
                self.bad("score", "backlog", f"{bid} formula unreadable: {f_}")
                continue
            J, E, C, benefit = float(m_[1]), int(m_[2]), float(m_[3]), float(m_[4])
            V = num(r.a["data-value"])
            k = len(products)
            claims = {
                (s, x)
                for s in products
                for li in pats
                if li.a["data-pat"].startswith(s + ":")
                for x in li.a["data-claims"].split()
            }
            tp = any(
                c.claims(s)[x]["origin"] == "tp" for s, x in claims if x in c.claims(s)
            )
            allpics = [
                (s, sc)
                for s in products
                if s in b["sources"]
                for pid in b["sources"][s]
                for sc in self.PAT[s][pid]["screens"]
                if (self.p.subject(s).path / sc).is_file()
            ]
            origins = [c.picture_origin(s, sc) for s, sc in allpics]
            parts = [
                1,
                int(len(claims) >= 3),
                int(tp or "tp" in origins),
                int(k >= 2),
                int(any(o in ("stated", "tp") for o in origins)),
            ]
            e_shown = [
                int(x.alltext()[1])
                for x in det.find("span", cls="tag")
                if re.match(r"\+[01] ", x.alltext())
            ]
            if e_shown != parts or sum(parts) != E:
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} E parts {e_shown} (E {E}) cannot be recomputed ({parts})",
                )
            if J != self.item_J(b["jobs"], jscore):
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} J {J} is not the highest job score plus the breadth bonus ({self.item_J(b['jobs'], jscore)})",
                )
            if r.a["data-jobs"].split() != b["jobs"]:
                self.bad("backlog", "backlog", f"{bid} jobs differ from backlog.toml")
            step = W["item"]["convergence_step"]
            if C != R2(1 + step * (k - 1)):
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} C {C} is not 1 + {step:g} x (k - 1) with k {k}",
                )
            want_benefit = R2(J * E ** W["item"]["e_exponent"] * C)
            if benefit != want_benefit:
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} value {benefit} is not J x E x C = {want_benefit}",
                )
            eff = r.a["data-effort"]
            fit = {x: int(b["fit"][x]) for x in self.an.fit_keys}
            if self.an.fit_keys and int(r.a["data-fit"]) != sum(fit.values()):
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} fit {r.a['data-fit']} differs from its parts {sum(fit.values())}",
                )
            star = "*" in txt(next(r.find("td", data_label="Effort")))
            if not star:
                vals = [
                    ev[self.PAT[s][pid]["effort"]]
                    for s in products
                    for pid in b["sources"][s]
                    if self.PAT[s][pid]["effort"]
                ]
                want = inv[math.ceil(statistics.median(vals))] if vals else None
                if want != eff:
                    self.bad(
                        "score",
                        "backlog",
                        f"{bid} effort {eff} is not the median of its sources' efforts ({want})",
                    )
            final = (
                R2(benefit * ev["M"] / ev[eff])
                if W["item"]["effort_mode"] == "divide"
                else benefit
            )
            if V != final:
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} row value {V} is not {final} (value after the effort rule {W['item']['effort_mode']})",
                )
            prio = self.prio(fit, V, eff)
            if int(r.a["data-pri"]) != prio:
                self.bad(
                    "score",
                    "backlog",
                    f"{bid} priority P{r.a['data-pri']}, recomputed P{prio}",
                )
            out[bid] = {
                "value": V,
                "J": J,
                "priority": prio,
                "effort": eff,
                "rank": int(r.a["data-order"]),
            }
        cover = {(s, x) for s in order for x in self.PAT[s]}
        if set(used) != cover or any(n != 1 for n in used.values()):
            self.bad(
                "backlog",
                "backlog",
                f"source patterns in no row: {sorted(cover - set(used))[:6]}; in two rows: {[k for k, n in used.items() if n > 1][:6]}",
            )
        ignore = W["item"]["effort_mode"] == "ignore"
        ranked = sorted(
            out,
            key=lambda i: (
                out[i]["priority"] if W["view"]["order_by"] == "priority" else 0,
                -out[i]["value"],
                -out[i]["J"],
                0 if ignore else ev[out[i]["effort"]],
                i,
            ),
        )
        if [out[i]["rank"] for i in ranked] != list(range(1, len(ranked) + 1)):
            self.bad(
                "score",
                "backlog",
                "rank order is not value descending, then J, then lower effort, then id",
            )
        return out

    # ------------------------------------------------------------------ 6. whitespace
    def whitespace(self) -> None:
        t = self.T["whitespace"]
        stored = {w["id"]: w for w in self.an.model()["whitespace"]}
        cards = list(t.find("article", cls="wcard"))
        if {c.a["id"] for c in cards} != set(stored):
            self.bad(
                "count",
                "whitespace",
                f"cards {sorted(c.a['id'] for c in cards)} differ from whitespace.toml",
            )
        for card in cards:
            w = stored.get(card.a["id"])
            if not w:
                continue
            if not [
                s for s in card.find("span", cls="stamp") if s.a["data-kind"] == "read"
            ]:
                self.bad("stamp", "whitespace", f"{w['id']} lacks its OUR READ stamp")
            evs = list(card.find("li", cls="ev"))
            if [(e.a["data-k"], e.a["data-p"], e.a["data-r"]) for e in evs] != [
                (e["k"], e["p"] or "all", str(e["r"] or "")) for e in w["ev"]
            ]:
                self.bad(
                    "evidence",
                    "whitespace",
                    f"{w['id']} evidence rows differ from the stored list",
                )
            for e in evs:
                self.ev_check("whitespace", e)
            if not evs:
                self.bad("evidence", "whitespace", f"{w['id']} has no evidence")

    # ------------------------------------------------------------------ 7. the Re-weight page
    def cases(self) -> list[dict]:
        """Weight sets the engine and the scorer must rank the same: the default, a job override, effort divided, a source rule, hidden rows, the pain mix, the order, every preset."""
        an, ids = self.an, [j["id"] for j in self.an.jobs]
        ov = {
            j: v
            for j, v in zip(
                [ids[0], ids[len(ids) // 2], ids[-1]], (4.5, 0, 1.0), strict=False
            )
        }
        cases = [("default", {}), ("job override", {"job_override": ov}), ("effort divide", {"item": {"effort_mode": "divide"}}),
                 ("effort ignored", {"item": {"effort_mode": "ignore"}}), ("only third party", {"filter": {"only_third_party": True}}),
                 ("the first product left out", {"filter": {"products": self.p.order[1:]}}),
                 ("pain mix and exponent", {"job": {"pain_share": 0.8}, "item": {"e_exponent": 1.5, "convergence_step": 0.25}}), ("ordered by priority", {"view": {"order_by": "priority"}})]  # fmt: skip
        if any(x["derived"] for s in self.p.order for x in self.c.patterns(s)):
            cases.insert(3, ("exclude derived", {"filter": {"exclude_derived": True}}))
        out = [{"name": n, "weights": w} for n, w in cases]
        for pid in an.presets:
            if pid != "default":
                w = an.load_weights(preset=pid)
                out.append(
                    {
                        "name": f"preset:{pid}",
                        "weights": {k: v for k, v in w.items() if k != "job_override"}
                        | {"job_override": w["job_override"]},
                    }
                )
        return out

    def weights_page(self) -> None:
        an, t = self.an, self.T.get("weights")
        if t is None:
            self.bad("structure", "weights", "weights.html is missing")
            return
        scripts = re.findall(r"<script>([\s\S]*?)</script>", self.raw["weights"])
        data = next(
            (
                json.loads(s[len("window.RWDATA=") :].rstrip(";"))
                for s in scripts
                if s.startswith("window.RWDATA=")
            ),
            None,
        )
        if data is None:
            self.bad("weights", "weights", "the page does not inline window.RWDATA")
            return
        want = rw.page_data(an)
        if json.dumps(data, sort_keys=True) != json.dumps(want, sort_keys=True):
            self.bad(
                "weights",
                "weights",
                "the inlined page data differs from the scorer's (run `cross site`)",
            )
        eng = next(
            (s for s in scripts if s.startswith("/* The Re-weight engine:")), None
        )
        if eng is None:
            self.bad("weights", "weights", "the engine script is not inlined")
        elif eng.strip() != (ASSETS / "engine.js").read_text().strip():
            self.bad(
                "weights",
                "weights",
                "the inlined engine differs from site_assets/cross/engine.js",
            )
        for c in want["controls"]:
            if c["kind"] in ("products", "effort", "lens"):
                continue  # checkboxes and a select of their own
            els = [n for n in t.walk() if n.a.get("data-ctl") == c["path"]]
            if not els:
                self.bad("weights", "weights", f"control {c['path']} is missing")
                continue
            d = cs.Site.wpath(want["defaults"], c["path"])
            for n in els:
                v = n.a.get("value")
                if n.tag == "select":
                    sel = [o for o in n.find("option") if "selected" in o.a]
                    v = sel[0].a.get("value") if sel else None
                elif n.tag == "input" and n.a.get("type") == "checkbox":
                    v = "1" if "checked" in n.a else "0"
                if str(v) != str(d) and not (
                    isinstance(d, bool) and v in ("1", "0", None)
                ):
                    if (
                        isinstance(d, (int, float))
                        and not isinstance(d, bool)
                        and v is not None
                        and abs(float(v) - float(d)) < 1e-9
                    ):
                        continue
                    self.bad(
                        "weights",
                        "weights",
                        f"control {c['path']} shows {v}, its default is {d}",
                    )
        for j in want["jobs"]:
            row = next(
                (x for x in t.find("div", cls="job") if x.a.get("data-job") == j["id"]),
                None,
            )
            if row is None:
                self.bad(
                    "weights", "weights", f"job {j['id']} has no importance control"
                )
            elif (
                not list(row.find("input", cls="js"))
                or not list(row.find("input", cls="jn"))
                or not list(row.find("input", type="checkbox"))
            ):
                self.bad(
                    "weights",
                    "weights",
                    f"job {j['id']} lacks its slider, number box or mute toggle",
                )
        for p in want["presets"]:
            if not [n for n in t.walk() if n.a.get("data-preset") == p["id"]]:
                self.bad("weights", "weights", f"preset {p['id']} is missing")
        m = an.model()
        want_rows = [
            (b["id"], str(b["rank"]), f"{b['value']:g}", str(b["priority"]))
            for b in m["backlog"]
        ]
        got = [
            (
                r.a.get("data-id"),
                r.a.get("data-order"),
                f"{float(r.a.get('data-value')):g}",
                r.a.get("data-pr"),
            )
            for r in t.find("tr", data_row=True)
        ]
        if got != want_rows:
            first = next(
                (
                    i
                    for i, (a, b) in enumerate(zip(got, want_rows, strict=False))
                    if a != b
                ),
                min(len(got), len(want_rows)),
            )
            self.bad(
                "weights",
                "weights",
                f"the default table differs from the backlog at row {first + 1}: {got[first] if first < len(got) else None} vs {want_rows[first] if first < len(want_rows) else None}",
            )
        if mt := self.T.get("method"):
            for pid, p in an.presets.items():
                if pid == "default":
                    continue
                want3 = " ".join(
                    f"{r['rank']}. {r['id']} ({R2(r['value']):g})"
                    for r in an.ranking(an.load_weights(preset=pid), top=3)
                )
                row = next(
                    (r for r in mt.find("tr") if txt(r).startswith(p["name"])), None
                )
                if row is None or want3 not in txt(row):
                    self.bad(
                        "count",
                        "method",
                        f"the {p['name']} preset row does not show '{want3}'",
                    )
        self.parity()

    def parity(self) -> None:
        """The engine as the page ships it, run headless, against the scorer: the default exactly, the other weight sets, and the exported file read back."""
        an = self.an
        if self.js == "skip":
            self.notes.append(
                "parity gate SKIPPED (--skip-parity): the engine was not run"
            )
            return
        runtime = js_runtime()
        if runtime is None:
            self.bad(
                "weights",
                "weights",
                "no node or bun on PATH: the engine cannot be run, so the parity gate has not run (install one, or pass --skip-parity)",
            )
            return
        cases = self.cases()
        with tempfile.TemporaryDirectory() as tmp:
            cp, op = Path(tmp) / "cases.json", Path(tmp) / "out.json"
            cp.write_text(json.dumps(cases))
            r = subprocess.run(
                [
                    runtime,
                    str(RW_RUN),
                    str(self.site / "weights.html"),
                    str(cp),
                    str(op),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if r.returncode != 0:
                self.bad(
                    "weights",
                    "weights",
                    f"the engine did not run under {Path(runtime).name}: {(r.stderr or r.stdout).strip()[:200]}",
                )
                return
            res = json.loads(op.read_text())
            base = {b["id"]: b for b in an.model()["backlog"]}
            for i, (c, out) in enumerate(zip(cases, res, strict=True)):
                w = (
                    an.load_weights()
                    if not c["weights"]
                    else an.check_weights(
                        wt.deep_merge(an.load_weights(), c["weights"])
                    )
                )
                py, pt = an.ranking(w), an.ranking(w, types=True)
                js = [
                    (x["rank"], x["id"], x["value"], x["priority"]) for x in out["rows"]
                ]
                pyk = [(x["rank"], x["id"], x["value"], x["priority"]) for x in py]
                if js != pyk:
                    first = next(
                        (
                            j
                            for j, (a, b) in enumerate(zip(js, pyk, strict=False))
                            if a != b
                        ),
                        min(len(js), len(pyk)),
                    )
                    self.bad(
                        "weights",
                        "weights",
                        f"engine and scorer differ under '{c['name']}' at row {first + 1}: {js[first] if first < len(js) else None} vs {pyk[first] if first < len(pyk) else None}",
                    )
                if [
                    (x["rank"], x["id"], x["value"], x["label"]) for x in out["types"]
                ] != [(x["rank"], x["id"], x["value"], x["convergence"]) for x in pt]:
                    self.bad(
                        "weights",
                        "weights",
                        f"engine and scorer differ on the types under '{c['name']}'",
                    )
                wf = Path(tmp) / f"w{i}.toml"
                wf.write_text(out["toml"])
                try:
                    if an.ranking(an.load_weights(wf)) != py:
                        self.bad(
                            "weights",
                            "weights",
                            f"the exported weights file does not reproduce '{c['name']}' through the scorer",
                        )
                except ValueError as e:
                    self.bad(
                        "weights",
                        "weights",
                        f"the exported weights file for '{c['name']}' is refused by the scorer: {e}",
                    )
            d0 = res[0]["rows"]
            if [(x["rank"], x["value"], x["priority"]) for x in d0] != [
                (
                    base[x["id"]]["rank"],
                    base[x["id"]]["value"],
                    base[x["id"]]["priority"],
                )
                for x in d0
            ] or len(d0) != len(base):
                self.bad(
                    "weights",
                    "weights",
                    "the engine's default ranking is not the backlog",
                )
            want_t = {
                x["id"]: (x["rank"], x["value"]) for x in an.ranking(an.W, types=True)
            }
            if [(x["rank"], x["value"]) for x in res[0]["types"]] != [
                want_t[x["id"]] for x in res[0]["types"]
            ]:
                self.bad(
                    "weights",
                    "weights",
                    "the engine's default type ranking is not the grid's",
                )
            # one real CLI run, so the documented command is proven
            wf = Path(tmp) / "cli.toml"
            wf.write_text(res[1]["toml"])
            r = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "teardown_kit.cli",
                    "cross",
                    "score",
                    "--portfolio",
                    str(self.p.root),
                    "--weights",
                    str(wf),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            try:
                cli = json.loads(r.stdout)
                if [(x["rank"], x["id"], x["value"]) for x in cli] != [
                    (x["rank"], x["id"], x["value"]) for x in res[1]["rows"]
                ]:
                    self.bad(
                        "weights",
                        "weights",
                        "`cross score --weights` on the downloaded file does not give the engine's ranking",
                    )
            except json.JSONDecodeError:
                self.bad(
                    "weights",
                    "weights",
                    f"`cross score --weights` failed: {(r.stderr or r.stdout).strip()[:200]}",
                )

    # ------------------------------------------------------------------ 8. overview and method numbers
    @staticmethod
    def rowtext(tr: Node) -> str:
        return " ".join(txt(c) for c in tr.kids if c.tag in ("td", "th"))

    def counts(self, jvals, gvals, bvals) -> None:
        t, m = self.T["index"], self.an.model()
        text = txt(t)
        c = Counter(b["priority"] for b in bvals.values())
        cv = Counter(
            next(self.T["grid"].find("tr", data_open=f"det-{tid}")).a["data-conv"]
            for tid in gvals
        )
        n_top = min(4, len(jvals))
        top = [j for j, _ in sorted(jvals.items(), key=lambda kv: (-kv[1], kv[0]))][
            :n_top
        ]
        p1_top = sum(
            1
            for tr in self.T["backlog"].find("tr", data_row=True)
            if tr.a["data-pri"] == "1"
            and any(j in top for j in tr.a["data-jobs"].split())
        )
        for phrase in (
            cs.phrase_priority(c, len(bvals)),
            cs.phrase_converged(
                cv, len(gvals), self.W["convergence_label"]["converged_k"]
            ),
            cs.phrase_top_jobs(p1_top, c[1], n_top),
        ):
            if phrase not in text:
                self.bad("count", "index", f"overview does not say '{phrase}'")
        n_ws = len(list(self.T["whitespace"].find("article", cls="wcard")))
        nums = {
            "Jobs": len(jvals),
            "Decision types (decisions)": f"{len(gvals)} ({sum(len(self.DEC[s]) for s in self.p.order)})",
            "Backlog rows (source patterns)": f"{len(bvals)} ({sum(len(self.PAT[s]) for s in self.p.order)})",
            "Whitespace items": n_ws,
        }
        got = {}
        for d in t.find("div"):
            sp, b = list(d.find("span")), list(d.find("b"))
            if len(sp) == 1 and len(b) == 1 and d.parent and "nums" in d.parent.classes:
                got[txt(sp[0])] = txt(b[0])
        for k, v in nums.items():
            if got.get(k) != str(v):
                self.bad("count", "index", f"'{k}' shows {got.get(k)}, recomputed {v}")
        for s in self.p.order:
            line = got.get(self.p.name[s], "")
            want = (
                f"{len(self.c.claims(s)):,} claims, {len(self.PAT[s])} patterns"
                + (
                    " (derived)"
                    if any(x["derived"] for x in self.PAT[s].values())
                    else ""
                )
                + f", {len(self.DEC[s])} decisions"
            )
            if line != want:
                self.bad(
                    "count",
                    "index",
                    f"{self.p.name[s]} line is '{line}', recomputed '{want}'",
                )
        ranked = sorted(bvals, key=lambda i: bvals[i]["rank"])[:10]
        top_rows = [txt(s) for s in t.find("span", cls="id")]
        if top_rows != ranked:
            self.bad(
                "count", "index", f"top ten are {top_rows}, value order gives {ranked}"
            )
        conv = [
            a.a["href"].split("#det-")[1]
            for a in t.find("a", cls="rowlink")
            if a.a.get("href", "").startswith("grid.html#det-")
        ]
        want_conv = sorted(
            (
                tid
                for tid in gvals
                if next(self.T["grid"].find("tr", data_open=f"det-{tid}")).a[
                    "data-conv"
                ]
                == "converged"
            ),
            key=lambda i: (-gvals[i][0], i),
        )
        if conv != want_conv:
            self.bad(
                "count", "index", f"converged list is {conv}, the grid says {want_conv}"
            )
        if (
            self.p.headline_measure
            and self.an.refs.measure_text(self.p.headline_measure) not in text
        ):
            self.bad("count", "index", "the headline count is not the recomputed one")
        n_find = len(m["findings"])
        if f"What the inputs got wrong ({n_find})" not in txt(self.T["method"]):
            self.bad("count", "method", f"findings count is not {n_find}")
        for s in m["subjects"]:
            row = next(
                (
                    r
                    for r in self.T["method"].find("tr")
                    if self.rowtext(r).startswith(self.p.name[s["key"]])
                ),
                None,
            )
            want = f"{self.p.name[s['key']]} {len(self.c.claims(s['key'])):,} {s['reviews']:,} ({s['review_texts']:,}) {len(self.PAT[s['key']])}"
            if row is None or not self.rowtext(row).startswith(want):
                self.bad(
                    "count",
                    "method",
                    f"{self.p.name[s['key']]} row is '{self.rowtext(row) if row else None}', expected to start '{want}'",
                )
        nav = {
            txt(next(a.find("b"))): txt(next(a.find("span", cls="n")))
            for a in t.find("a", cls="card")
        }
        for key, want in (
            ("Jobs", len(jvals)),
            ("Decision grid", len(gvals)),
            ("Backlog", len(bvals)),
            ("Whitespace", n_ws),
            ("Method", n_find),
        ):
            if nav.get(key) != str(want):
                self.bad(
                    "count",
                    "index",
                    f"nav card {key} shows {nav.get(key)}, expected {want}",
                )

    # ------------------------------------------------------------------ 9. out/ is what the pack writes now; out/ agrees with the pages
    def pack(self, gvals, bvals) -> None:
        for f, text in Pack(self.an).files().items():
            rel = f.relative_to(self.p.root) if f.is_relative_to(self.p.root) else f
            if not f.is_file() or f.read_text() != text:
                self.bad(
                    "pack",
                    str(rel),
                    "is not what `teardown-kit cross pack` writes now (run it)",
                )
        out = self.p.out
        if (f := out / "backlog.jsonl").is_file():
            for line in f.read_text().splitlines():
                r = json.loads(line)
                b = bvals.get(r["id"])
                if not b or (b["value"], b["priority"], b["rank"]) != (
                    r["value"],
                    r["priority"],
                    r["rank"],
                ):
                    self.bad(
                        "score",
                        "out/backlog.jsonl",
                        f"{r['id']} differs from the page: {b} vs value {r['value']} P{r['priority']} rank {r['rank']}",
                    )
        if (f := out / "decision-grid.jsonl").is_file():
            for line in f.read_text().splitlines():
                r = json.loads(line)
                g = gvals.get(r["id"])
                if not g or (g[0], g[1]) != (r["scores"]["value"], r["scores"]["rank"]):
                    self.bad(
                        "score",
                        "out/decision-grid.jsonl",
                        f"{r['id']} differs from the page: {g} vs {r['scores']['value']} rank {r['scores']['rank']}",
                    )

    # ------------------------------------------------------------------ 10. money pages are what the money files make them
    def money(self) -> None:
        try:
            pages, _ = moneypages.build(self.p)
        except moneypages.MoneyError as e:
            for x in e.problems:
                self.bad("money", "money files", x)
            return
        for k, h in pages.items():
            if self.raw.get(k) != h:
                self.bad(
                    "money", k, "is not what `teardown-kit money build` writes now"
                )

    # ------------------------------------------------------------------ run
    def run(self) -> list[str]:
        c = self.c
        self.DEC = {s: {d["id"]: d for d in c.decisions(s)} for s in self.p.order}
        self.PAT = {s: {x["id"]: x for x in c.patterns(s)} for s in self.p.order}
        if not self.raw:
            return [f"no pages in {self.site}: run `teardown-kit cross site` first"]
        self.structure()
        self.stamps()
        self.money()
        try:
            jscore = self.jobs()
            gvals = self.grid(jscore)
            bvals = self.backlog(jscore)
            self.whitespace()
            self.counts(jscore, gvals, bvals)
            self.weights_page()
            self.pack(gvals, bvals)
        except (
            KeyError,
            IndexError,
            StopIteration,
            AttributeError,
            ValueError,
        ) as e:  # a page shaped so badly the check cannot read it is a failure, not a crash
            self.bad(
                "structure",
                "site",
                f"the check could not read the pages: {type(e).__name__} {e}",
            )
        return self.problems


def check(
    an: Analysis, site_dir: Path | None = None, js: str = "require"
) -> tuple[list[str], list[str]]:
    """(problems, notes) for the built site."""
    ck = Checker(an, site_dir, js)
    return ck.run(), ck.notes

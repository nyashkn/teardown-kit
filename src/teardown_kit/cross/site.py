"""The cross-portfolio HTML site: overview, jobs, decision grid, backlog, re-weight, whitespace, method.

Built from the model (`Analysis.model()`); every number on a page comes from it and every line that is not a source's own sentence carries or sits
under an OUR READ stamp. The stamps, the page-shell helpers and the picture shrinker are the ones of the subject site (`teardown_kit.site`);
`cross check` reads the pages back against the evidence, the weights and the scorer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections import Counter
from pathlib import Path

from teardown_kit.cross import rw
from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.corpus import norm
from teardown_kit.cross.portfolio import numword
from teardown_kit.site import stamp as st
from teardown_kit.site.base import THEME, esc, img_size, minify_css, pl, shrink

ASSETS = Path(__file__).resolve().parent.parent / "site_assets" / "cross"
NAV = {
    "index": "Overview",
    "jobs": "Jobs",
    "grid": "Decision grid",
    "backlog": "Backlog",
    "weights": "Re-weight",
    "whitespace": "Whitespace",
    "method": "Method",
}
PAGES = tuple(NAV)
KIND_WORD = {
    "claim": "claim",
    "review": "review",
    "theme": "review theme",
    "decision": "decision",
    "pattern": "pattern",
    "gap": "gap",
    "measure": "count",
}
JOB_E = {
    "any": "any evidence row",
    "two_products": "rows from two products",
    "three_products": "rows from three products",
    "third_party": "a third-party row",
    "built_for": "a screen or pattern built for it",
}
ITEM_E = {
    "any": "any source",
    "three_claims": "3 or more claims",
    "three_decisions": "3 or more decisions",
    "third_party": "a third-party claim or picture",
    "two_products": "2 or more products",
    "observed_ui": "observed product UI",
}
AR = 250 / 84  # the aspect of a grid crop; thumbnails use their own


def num(v) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def clip(t, n=240) -> str:
    t = norm(t)
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def slug(s) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# the sentences the overview states and the check recomputes: one definition for both
def phrase_priority(c: Counter, n: int) -> str:
    return f"{c[1]} of {n} backlog rows are priority 1 ({c[2]} next, {c[3]} later)"


def phrase_converged(cv: Counter, n: int, k: int) -> str:
    return f"{cv['converged']} of {n} decision types are converged ({numword(k)} or more products make the same choice), {cv['split']} split, {cv['mixed']} mixed, {cv['single']} seen in one product only"


def phrase_top_jobs(p1_top: int, c1: int, n_top: int) -> str:
    return f"{p1_top} of the {c1} serve at least one of the {numword(n_top)} highest-priority jobs"


class Site:
    def __init__(self, an: Analysis, out: Path | None = None):
        self.an, self.p, self.m = an, an.p, an.model()
        self.out = Path(out) if out else self.p.site
        self.img = self.out / "img"
        self.figs: dict[
            str, dict
        ] = {}  # shrunk picture path -> {w, h, src} for every picture the site shows
        self.missing: list[str] = []
        self.P = self.p.product
        self.title = self.p.site_title
        self.job = {j["id"]: j for j in self.m["jobs"]}
        self.dec = self.m["decisions"]
        self.pat = {
            s: {x["id"]: x for x in an.corpus.patterns(s)} for s in self.p.order
        }
        self._rw: dict | None = None

    @property
    def rw_data(self) -> dict:
        if self._rw is None:
            self._rw = rw.page_data(self.an)
        return self._rw

    @property
    def derived_names(self) -> list[str]:
        return [x["name"] for x in self.m["subjects"] if x["patterns_derived"]]

    # ------------------------------------------------------------------ the shell
    def palette(self) -> str:
        out = ""
        for scheme in ("light", "dark"):
            rows = self.p.cfg.get("palette", {}).get(scheme, {})
            if rows:
                out += (
                    (":root" if scheme == "light" else ':root[data-theme="dark"]')
                    + "{"
                    + "".join(f"--{k}:{v};" for k, v in rows.items())
                    + "}\n"
                )
        return out

    def shell(
        self,
        key: str,
        title: str,
        main: str,
        desc: str = "",
        scripts=(),
        body: str = "",
        data=None,
    ) -> str:
        css = minify_css((ASSETS / "page.css").read_text() + "\n" + self.palette())
        js = (ASSETS / "page.js").read_text()
        extra = "".join(
            f"<script>{(ASSETS / name).read_text()}</script>" for name in scripts
        )
        tabs = "".join(
            f'<a href="{k}.html"{" aria-current=page" if k == key else ""}>{esc(t)}</a>'
            for k, t in NAV.items()
        )
        sk = {"stamps": {k: list(v) for k, v in st.KINDS.items()}}
        mark = self.p.cfg.get("portfolio", {}).get("mark", "X")
        drawer = (
            ""
            if key == "weights"
            else '<aside id="side" aria-hidden="true" aria-label="Detail"><header><h2 id="st"></h2><button class="btn" id="sclose" type="button">Close</button></header><div id="sbody"></div></aside><div id="scrim"></div>'
        )
        blob = (
            f"<script>window.RWDATA={json.dumps(data, ensure_ascii=False).replace('</', '<\\/')};</script>"
            if data is not None
            else ""
        )
        return (
            f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | {esc(self.title)}</title>'
            f'<meta name="description" content="{esc(desc)[:200]}"><meta name="color-scheme" content="light dark"><script>{THEME}</script><style>{css}</style></head>'
            f'<body data-page="{key}"><a class="skip" href="#main">Skip to content</a>'
            f'<header class="top"><a class="brand" href="index.html"><i aria-hidden="true">{esc(mark)}</i>Cross-product teardown</a><nav class="tabs" aria-label="Pages">{tabs}</nav>'
            f'<div class="tools"><button class="btn" id="theme" type="button" aria-pressed="false">Dark</button></div></header>'
            f'<main id="main" class="page">{main}</main>{body}{drawer}'
            f"<script>window.SK={json.dumps(sk, ensure_ascii=False)};</script>{blob}<script>{js}</script>{extra}</body></html>"
        )

    # ------------------------------------------------------------------ pictures
    def thumb(self, subject: str, rel: str, maxdim: int = 900) -> tuple[str, int, int]:
        """Shrink a subject's picture into the site's img/ (once; the original stays untouched) and return (site-relative path, width, height)."""
        src = self.p.subject(subject).path / rel
        stem = (
            f"{subject[:2]}-{hashlib.sha1(f'{rel}|{maxdim}'.encode()).hexdigest()[:12]}"
        )
        got = shrink(src, self.img, stem, maxdim, 68)
        if got.parent != self.img:  # no sips: the original, copied under the same stem
            self.img.mkdir(parents=True, exist_ok=True)
            got = self.img / f"{stem}{src.suffix}"
            if not got.exists():
                shutil.copyfile(src, got)
        w, h = img_size(got)
        self.figs[f"img/{got.name}"] = {"w": w, "h": h, "src": f"{subject}/{rel}"}
        return f"img/{got.name}", w, h

    def crop(
        self, subject, rel, box, kind, label, ar=AR, pad=True, cls="", maxdim=900
    ) -> str:
        """A fluid frame showing `box` (percent x, y, w, h of the picture; none = all of it) of a subject's picture. The shrunk image sits inside it by percentages, so
        the frame can be any width of the same aspect. pad widens a thin box to the frame's aspect and at least a third of the picture; the box itself is outlined."""
        src, w, h = self.thumb(subject, rel, maxdim)
        bx, by, bw, bh = box if box else (0, 0, 100, 100)
        cw, ch, cx, cy = (
            bw / 100 * w,
            bh / 100 * h,
            (bx + bw / 2) / 100 * w,
            (by + bh / 2) / 100 * h,
        )
        if pad:
            if cw / ch < ar:
                cw = ch * ar
            else:
                ch = cw / ar
            if cw < 0.34 * w:
                cw, ch = 0.34 * w, 0.34 * w / ar
            if cw > w:
                cw, ch = w, w / ar
            if ch > h:
                ch, cw = h, h * ar
        x0, y0 = min(max(cx - cw / 2, 0), w - cw), min(max(cy - ch / 2, 0), h - ch)
        fh = 100 / ar
        s = min(100 / cw, fh / ch)
        ox, oy = -x0 * s + (100 - cw * s) / 2, -y0 * s + (fh - ch * s) / 2
        pc = lambda v, tot: f"{v / tot * 100:.2f}%"
        img = f'<img src="{src}" alt="" width="{w}" height="{h}" loading="lazy" decoding="async" style="width:{w * s:.2f}%;left:{pc(ox, 100)};top:{pc(oy, fh)}">'
        outline = ""
        if box and (bw < 99 or bh < 99):
            ow, oh = max(bw / 100 * w * s, 3.0), max(bh / 100 * h * s, 3.0)
            outline = f'<i class="bx" style="left:{pc(bx / 100 * w * s + ox, 100)};top:{pc(by / 100 * h * s + oy, fh)};width:{pc(ow, 100)};height:{pc(oh, fh)}"></i>'
        bx_attr = ",".join(f"{v:g}" for v in (box or (0, 0, 100, 100)))
        return f'<span class="crop {cls}" role="img" aria-label="{esc(label)}" data-shot="{esc(subject)}/{esc(rel)}" data-box="{bx_attr}" data-stamp="{kind}" style="aspect-ratio:{ar:.3f}">{img}{outline}{st.stamp(kind)}</span>'

    @staticmethod
    def no_picture(kind, label="UI text only", cls="") -> str:
        return f'<span class="crop text {cls}" role="img" aria-label="{esc(label)}" data-stamp="{kind}">{esc(label)}{st.stamp(kind)}</span>'

    # ------------------------------------------------------------------ small parts
    def ptag(self, p) -> str:
        return f'<span class="pt" title="{esc(self.p.name.get(p, p))}">{self.p.short.get(p, p)}</span>'

    def prodset(self, ps) -> str:
        return (
            '<span class="ps">'
            + "".join(
                f'<b class="{"on" if s in ps else ""}" title="{esc(self.p.name[s])}{"" if s in ps else ": none"}">{self.p.short[s]}</b>'
                for s in self.p.order
            )
            + "</span>"
        )

    def jchip(self, j) -> str:
        return f'<a class="chip job" href="jobs.html#det-{j}" title="{esc(self.job[j]["name"])}">{j}</a>'

    @staticmethod
    def vbar(v, mx) -> str:
        return f'<span class="vb"><i style="--v:{v / mx * 56:.0f}"></i>{num(v)}</span>'

    @staticmethod
    def fb(key, val, label, on=False) -> str:
        return f'<button class="fb" type="button" data-fkey="{key}" data-fval="{val}" aria-pressed="{"true" if on else "false"}">{esc(label)}</button>'

    def fgroup(self, label, key, pairs) -> str:
        return (
            f'<span class="grp"><span class="glab">{label}</span>{self.fb(key, "all", "All", True)}'
            + "".join(self.fb(key, v, lab) for v, lab in pairs)
            + "</span>"
        )

    @staticmethod
    def head(title, lede, read=True) -> str:
        return f'<div class="head"><h1>{esc(title)}</h1><p>{st.stamp("read") + " " if read else ""}{lede}</p></div>'

    def ev_li(self, e) -> str:
        tp = " tp" if e["stamp"] == "tp" else ""
        link = (
            f'<a class="chip{tp}" href="{esc(e["url"])}" target="_blank" rel="noopener">{esc(e["label"])}</a>'
            if (e["url"] or "").startswith("http")
            else f'<span class="chip{tp}">{esc(e["label"])}</span>'
        )
        p = e["p"] or "all"
        return (f'<li class="ev" data-k="{e["k"]}" data-p="{esc(p)}" data-r="{esc(e["r"] or "")}" data-stamp="{e["stamp"]}"><div class="evh">{st.stamp(e["stamp"])} {self.ptag(p) if p in self.p.name else ""} '
                f'<span class="kind">{KIND_WORD[e["k"]]}</span> {link}</div><q>{esc(clip(e["text"], 300))}</q>' + (f'<span class="rnote">{esc(e["n"])}</span>' if e["n"] else "") + "</li>")  # fmt: skip

    def ev_list(self, rows) -> str:
        return '<ul class="evl">' + "".join(self.ev_li(e) for e in rows) + "</ul>"

    @staticmethod
    def e_tags(parts, labels) -> str:
        return " ".join(
            f'<span class="tag{"" if v else " off"}">+{v} {esc(labels[k])}</span>'
            for k, v in parts.items()
        )

    def claim_chip(self, s, cid) -> str:
        c = self.an.corpus.claims(s)[cid]
        return f'<span class="chip{" tp" if c["origin"] == "tp" else ""}" data-claim="{s}:{cid}" title="{esc(clip(c["quote"], 160))}">{cid}</span>'

    def th(self, k, label, cls="") -> str:
        return f'<th class="{cls}" data-skey="{k}"><button type="button">{label}</button></th>'

    def job_select(self) -> str:
        return (
            '<span class="grp"><span class="glab">Job</span><select data-fkey="jobs" aria-label="Filter by job"><option value="all">All jobs</option>'
            + "".join(
                f'<option value="{j["id"]}">{j["id"]} {esc(j["name"])}</option>'
                for j in sorted(self.m["jobs"], key=lambda j: j["id"])
            )
            + "</select></span>"
        )

    @property
    def step(self) -> float:
        return self.m["weights"]["item"]["convergence_step"]

    # ------------------------------------------------------------------ jobs
    def page_jobs(self) -> str:
        m, P = self.m, self.P
        jobs = m["jobs"]
        share = m["weights"]["job"]["pain_share"]
        actors = list(dict.fromkeys(j["actor"] for j in jobs))
        rows, dets = [], []
        for j in jobs:
            did = f"det-{j['id']}"
            rows.append(
                f'<tr data-row data-open="{did}" data-actor="{slug(j["actor"])}" data-order="{j["rank"]}" data-j="{j["J"]}" data-e="{j["E"]}" data-r="{j["r"]}" data-f="{j["f"]}" data-p="{j["p"]}">'
                f'<td class="n" data-label="Rank">{j["rank"]}</td><td data-label="Id"><span class="id">{j["id"]}</span></td><td data-label="Actor"><span class="tag">{esc(j["actor"])}</span></td>'
                f'<th scope="row"><a class="rowlink" href="#{did}" data-open="{did}">{esc(j["name"])}</a></th>'
                f'<td class="n hs" data-label="Frequency">{j["f"]}</td><td class="n hs" data-label="Pain">{j["p"]}</td><td class="n hs" data-label="{esc(P)} relevance">{j["r"]}</td>'
                f'<td data-label="J">{self.vbar(j["J"], 5.0)}</td><td class="n" data-label="E">{j["E"]}</td><td class="hs" data-label="Evidence from">{self.prodset(j["products"])}</td>'
                f'<td class="small hs" data-label="Served by">{pl(len(j["types"]), "type")}, {pl(len(j["backlog"]), "row")}</td></tr>'
            )
            w = m["weights"]["job"]["r_weight"][str(j["r"])]
            mix = (
                f"(({j['f']} + {j['p']}) / 2)"
                if share == 0.5
                else f"((1 - {share:g}) x {j['f']} + {share:g} x {j['p']})"
            )
            dets.append(
                f'<section class="det" id="{did}" data-title="{j["id"]} {esc(j["name"])}">'
                f'<p><span class="tag">{esc(j["actor"])}</span> rank {j["rank"]} of {len(jobs)} {st.stamp("read")}</p>'
                f"<h2>Situation</h2><p>{esc(j['situation'])}</p><h2>Outcome wanted</h2><p>{esc(j['outcome'])}</p>"
                f'<h2>Scores {st.stamp("read")}</h2><p class="formula">J = {mix} x {num(w)} = {num(j["J"])}</p>'
                f'<dl class="kv"><dt>Frequency {j["f"]}</dt><dd>{esc(j["f_why"])}</dd><dt>Pain {j["p"]}</dt><dd>{esc(j["p_why"])}</dd><dt>{esc(P)} relevance {j["r"]}</dt><dd>{esc(j["r_why"])}</dd>'
                f"<dt>Evidence strength E = {j['E']} of 5</dt><dd>{self.e_tags(j['e_parts'], JOB_E)}</dd></dl>"
                f"<h2>Evidence ({len(j['ev'])} rows)</h2>{self.ev_list(j['ev'])}"
                f'<h2>Served by {st.stamp("read")}</h2><p class="small">Decision types: {" ".join(f"<a class=chip href=grid.html#det-{t}>{t}</a>" for t in j["types"]) or "none"}<br>Backlog rows: {" ".join(f"<a class=chip href=backlog.html#det-{b}>{b}</a>" for b in j["backlog"]) or "none"}'
                + (
                    f"<br>Whitespace: {' '.join(f'<a class=chip href=whitespace.html#{x}>{x}</a>' for x in j['whitespace'])}"
                    if j["whitespace"]
                    else ""
                )
                + "</p></section>"
            )
        sel = '<span class="grp"><span class="glab">Sort</span><select data-sortfor="joblist" aria-label="Sort jobs"><option value="order:asc">Rank</option><option value="f:desc">Frequency</option><option value="p:desc">Pain</option><option value="e:desc">Evidence</option></select></span>'
        flt = f'<div class="filters" data-filterbar="joblist">{self.fgroup("Actor", "actor", [(slug(a), a) for a in actors])}{sel}<input type="search" placeholder="Search jobs" aria-label="Search jobs"><span class="small muted" data-fcount></span></div>'
        th = self.th
        table = (f'<div class="pane"><table class="t stack compact" id="joblist" data-sortable><thead><tr>{th("order", "#", "n")}<th>Id</th><th>Actor</th><th>Job</th>{th("f", "Freq", "n")}{th("p", "Pain", "n")}{th("r", "Rel", "n")}{th("j", "Priority J")}{th("e", "Evid", "n")}<th>Evidence from</th><th>Served by</th></tr></thead>'
                 f'<tbody>{"".join(rows)}</tbody></table></div>')  # fmt: skip
        lede = (f"{len(jobs)} jobs across the actors {esc(P)} serves, ranked by job priority J = ((frequency + pain) / 2) x {esc(P)} relevance. No demand data was used: frequency and pain are read from what the {self.p.count_word} teardowns show. "
                f"Open a row for the situation, the scores with their reasons and the evidence, each row stamped.")  # fmt: skip
        return self.shell(
            "jobs",
            "Jobs to be done",
            f'{self.head("Jobs to be done", lede)}{flt}{table}<div id="dets">{"".join(dets)}</div>',
            lede,
        )

    # ------------------------------------------------------------------ decision grid
    @staticmethod
    def option_tags(t, keys) -> str:
        lab = {o["key"]: o["label"] for o in t["options"]}
        return "".join(f'<span class="tag opt">{esc(lab[k])}</span>' for k in keys)

    def cell_pic(self, s, c, big=False) -> str:
        prim = self.dec[c["primary"]]
        cls = "big" if big else ""
        if prim["seen"] == "screen":
            return self.crop(
                s,
                prim["screen"],
                prim["box"],
                c["stamp"],
                f"{self.p.name[s]}: {clip(prim['title'], 90)}",
                cls=cls,
            )
        return self.no_picture(c["stamp"], "UI text only, no picture", cls)

    @staticmethod
    def conv_line(t) -> str:
        lab = {o["key"]: o["label"] for o in t["options"]}
        n = len(t["products"])
        if not n:
            return "not seen in any product"
        top = sorted(t["option_counts"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        return (
            f"{t['k']} of {n} product{'s' if n > 1 else ''} make the modal choice ({lab[t['modal']]}); "
            + ", ".join(f"{lab[k]} {v}" for k, v in top)
        )

    def page_grid(self) -> str:
        m, p, P, NAME, ORDER = self.m, self.p, self.P, self.p.name, self.p.order
        groups = self.an.groups
        types = sorted(m["types"], key=lambda t: (groups.index(t["group"]), t["id"]))
        mx = max(t["value"] for t in types)
        rows, dets = [], []
        for i, t in enumerate(types, 1):
            did = f"det-{t['id']}"
            cells = []
            for s in ORDER:
                c = t["cells"].get(s)
                if not c:
                    cells.append(
                        f'<td data-label="{NAME[s]}"><span class="ns">not seen</span></td>'
                    )
                    continue
                ids = " ".join(d["key"].split(":", 1)[1] for d in c["decisions"])
                cells.append(f'<td data-label="{NAME[s]}"><div class="cell" data-p="{s}" data-dec="{ids}" data-stamp="{c["stamp"]}">{self.cell_pic(s, c)}<p class="ct">{esc(c["text"])}</p><p class="co">{self.option_tags(t, c["opts"])}</p></div></td>')  # fmt: skip
            rows.append(
                f'<tr data-row data-open="{did}" data-group="{slug(t["group"])}" data-conv="{t["convergence"]}" data-jobs="{" ".join(t["jobs"])}" data-order="{i}" data-value="{t["value"]}">'
                f'<th class="type" scope="row"><span class="id">{t["id"]}</span> <a class="rowlink" href="#{did}" data-open="{did}">{esc(t["name"])}</a><br><small class="muted">{esc(t["group"])} · {" ".join(t["jobs"])}</small><br>{self.vbar(t["value"], mx)}</th>'
                + "".join(cells)
                + f'<td class="cv-col" data-label="Convergence"><span class="cv cv-{t["convergence"]}">{t["convergence"]}</span><br><small class="muted">{t["k"]} of {len(t["products"])}</small></td></tr>'
            )
            prods = []
            for s in ORDER:
                c = t["cells"].get(s)
                if not c:
                    prods.append(
                        f'<div class="prod" data-p="{s}"><h3>{NAME[s]}</h3><p class="ns">not seen</p></div>'
                    )
                    continue
                lis = []
                for d in c["decisions"]:
                    dv = self.dec[d["key"]]
                    lis.append(
                        f'<li><span class="id">{dv["id"]}</span> {esc(clip(dv["title"], 130))} {st.stamp(d["stamp"])}'
                        + "".join(
                            " " + self.claim_chip(s, cid) for cid in dv["claims"][:4]
                        )
                        + "</li>"
                    )
                prods.append(f'<div class="prod" data-p="{s}" data-stamp="{c["stamp"]}"><h3>{NAME[s]} {st.stamp(c["stamp"])}</h3>{self.cell_pic(s, c, True)}<p>{esc(c["text"])}</p><p class="co">{self.option_tags(t, c["opts"])}</p><ul>{"".join(lis)}</ul></div>')  # fmt: skip
            notes = "".join(
                f"<dt>{esc(n['label'])}</dt><dd>{esc(t[n['field']])}</dd>"
                for n in p.type_notes
            )
            dets.append(
                f'<section class="det" id="{did}" data-title="{t["id"]} {esc(t["name"])}">'
                f'<p><span class="tag">{esc(t["group"])}</span> {" ".join(self.jchip(j) for j in t["jobs"])}</p><p>{esc(t["definition"])}</p>'
                f"<h2>How each product does it</h2>{''.join(prods)}"
                f'<h2>Convergence {st.stamp("read")}</h2><p><span class="cv cv-{t["convergence"]}">{t["convergence"]}</span> {esc(self.conv_line(t))}.</p>'
                f'<h2>{esc(P)} version {st.stamp("read")}</h2><dl class="kv"><dt>Default to adopt</dt><dd>{esc(t["default"])}</dd><dt>Choice to test</dt><dd>{esc(t["test"])}</dd>{notes}</dl>'
                f'<h2>Value {st.stamp("read")}</h2><p class="formula">value = J x E x C = {num(t["J"])} x {t["E"]} x {num(t["C"])} = {num(t["value"])} (rank {t["rank"]} of {len(m["types"])})</p>'
                f'<p class="small">J = highest job score {num(t["j_max"])} + breadth {num(t["j_bonus"])}. E: {self.e_tags(t["e_parts"], ITEM_E)}. C = 1 + {self.step:g} x (k - 1), k = {t["k"]}.</p>'
                f'<p class="small muted">Lens terms in these decisions: <span class="src">{esc("; ".join(f"{x['name']} ({x['n']})" for x in t["lens"][:6]) or "none")}</span>.</p></section>'
            )
        sort = '<span class="grp"><span class="glab">Sort</span><select data-sortfor="gridlist" aria-label="Sort types"><option value="order:asc">Group, then id</option><option value="value:desc">Value, high first</option></select></span>'
        flt = (f'<div class="filters" data-filterbar="gridlist">{self.fgroup("Group", "group", [(slug(g), g) for g in groups])}{self.fgroup("Convergence", "conv", [(c, c) for c in ("converged", "split", "mixed", "single")])}{self.job_select()}{sort}'
               f'<input type="search" placeholder="Search types" aria-label="Search decision types"><span class="small muted" data-fcount></span></div>')  # fmt: skip
        th = (
            '<th class="type">Decision type</th>'
            + "".join(f"<th>{NAME[s]}</th>" for s in ORDER)
            + "<th>Convergence</th>"
        )
        table = f'<div class="pane tall"><table class="t grid stack" id="gridlist" data-sortable><thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        lede = (f"{m['counts']['decisions']} micro-decisions from the {p.count_word} products are normalised into {len(types)} decision types. A blank cell means <em>not seen</em>, never a guess. "
                f"Cell text, option tags, convergence and value are OUR READ; each picture carries the evidence stamp of what it shows. Open a row for every product side by side and the default {esc(P)} should adopt.")  # fmt: skip
        return self.shell(
            "grid",
            "Decision grid",
            f'{self.head("Decision grid", lede)}{flt}{table}<div id="dets">{"".join(dets)}</div>',
            lede,
        )

    # ------------------------------------------------------------------ backlog
    def prio_why(self, b) -> str:
        pr, f = self.m["weights"]["priority"], b["fit"]["total"]
        fit_on = bool(self.p.fit_parts)
        if fit_on and f < pr["min_fit_p2"]:
            return f"priority 3: fit total {f} is below {pr['min_fit_p2']}"
        checks = [(b["value"] >= pr["p1_value"], f"value is below {pr['p1_value']:g}")]
        if fit_on:
            checks.append(
                (f >= pr["min_fit_p1"], f"fit total {f} is below {pr['min_fit_p1']}")
            )
        checks.append((b["effort"] != "L", "effort is L"))
        miss = [t for ok, t in checks if not ok]
        if not miss:
            return (
                f"priority 1: value is at least {pr['p1_value']:g}, "
                + (f"fit total is at least {pr['min_fit_p1']} and " if fit_on else "")
                + "effort is not L"
            )
        if b["value"] >= pr["p2_value"]:
            return "priority 2: " + ", ".join(miss)
        return f"priority 3: value is below {pr['p2_value']:g}"

    def thumbs(self, b) -> str:
        figs, seen = [], set()
        for s in self.p.order:
            for pid in b["sources"].get(s, []):
                for sc in self.pat[s][pid]["screens"]:
                    if (s, sc) in seen or len(figs) >= 6:
                        continue
                    seen.add((s, sc))
                    if not (
                        self.p.subject(s).path / sc
                    ).is_file() or sc.lower().endswith(".svg"):
                        self.missing.append(f"{s}/{sc}")
                        continue
                    figs.append(
                        self.crop(
                            s,
                            sc,
                            None,
                            self.an.corpus.picture_origin(s, sc),
                            f"{self.p.name[s]} {pid}",
                            ar=134 / 80,
                            pad=False,
                            cls="thumb",
                            maxdim=360,
                        )
                    )
                    break
        return f'<div class="figs">{"".join(figs)}</div>' if figs else ""

    def src_block(self, b) -> str:
        out = []
        for s in self.p.order:
            ids = b["sources"].get(s)
            if not ids:
                continue
            lis = []
            for pid in ids:
                x = self.pat[s][pid]
                cl = x["claims"]
                more = (
                    f' <span class="small muted">+{len(cl) - 5} more</span>'
                    if len(cl) > 5
                    else ""
                )
                lis.append(f'<li data-pat="{s}:{pid}" data-claims="{" ".join(cl)}" data-screens="{len(x["screens"])}"><span class="id">{pid}</span> {esc(clip(x["title"], 120))}' + (' <span class="tag">derived from the briefs</span>' if x["derived"] else "") + f'<br>{"".join(self.claim_chip(s, c) + " " for c in cl[:5])}{more}</li>')  # fmt: skip
            out.append(
                f'<div class="prod" data-p="{s}"><h3>{self.p.name[s]}</h3><ul>{"".join(lis)}</ul></div>'
            )
        return "".join(out)

    def page_backlog(self) -> str:
        m, p, P = self.m, self.p, self.P
        fit_on, fmax = bool(p.fit_parts), p.fit_max
        rows_, dets = [], []
        mx = max(b["value"] for b in m["backlog"])
        EV = m["weights"]["priority"]["effort_value"]
        for b in m["backlog"]:
            did = f"det-{b['id']}"
            eff = b["effort"] + ("*" if b["effort_basis"] != "median" else "")
            fit_td = (
                f'<td class="n" data-label="Fit">{b["fit"]["total"]}/{fmax}</td>'
                if fit_on
                else ""
            )
            rows_.append(
                f'<tr data-row data-open="{did}" data-pri="{b["priority"]}" data-products="{" ".join(b["products"])}" data-effort="{b["effort"]}" data-jobs="{" ".join(b["jobs"])}" data-order="{b["rank"]}" data-value="{b["value"]}" data-fit="{b["fit"]["total"]}" data-eff="{EV[b["effort"]]}" data-pr="{b["priority"]}">'
                f'<td class="n" data-label="Rank">{b["rank"]}</td><td data-label="Id"><span class="id">{b["id"]}</span></td><th scope="row"><a class="rowlink" href="#{did}" data-open="{did}">{esc(b["title"])}</a></th>'
                f'<td data-label="Priority"><span class="pr pr{b["priority"]}">P{b["priority"]}</span></td><td data-label="Value">{self.vbar(b["value"], mx)}</td><td class="small hs" data-label="J x E x C">{num(b["J"])} x {b["E"]} x {num(b["C"])}</td>'
                f'<td data-label="Effort" title="{"estimate or override" if b["effort_basis"] != "median" else "median of the sources"}">{eff}</td>{fit_td}<td class="hs" data-label="Products">{self.prodset(b["products"])}</td>'
                f'<td class="hs" data-label="Jobs">{" ".join(self.jchip(j) for j in b["jobs"])}</td></tr>'
            )
            f = b["fit"]
            fit_line = (
                f"Fit: {', '.join(f'{x["label"]} {f[x["key"]]}' for x in p.fit_parts)}"
                + (f" ({esc(b['fit_note'])})" if b["fit_note"] else "")
                + ". "
                if fit_on
                else ""
            )
            fit_head = f" · fit {f['total']} of {fmax}" if fit_on else ""
            ev = m["weights"]["priority"]["effort_value"]
            divide = (
                f" Effort divides it: x {ev['M']} / {ev[b['effort']]} = {num(b['value'])}."
                if m["weights"]["item"]["effort_mode"] == "divide"
                else ""
            )
            dets.append(
                f'<section class="det" id="{did}" data-title="{b["id"]} {esc(b["title"])}">'
                f'<p><span class="pr pr{b["priority"]}">P{b["priority"]}</span> rank {b["rank"]} of {len(m["backlog"])} · effort {eff}{fit_head} · {" ".join(self.jchip(j) for j in b["jobs"])}</p>'
                f"<h2>What it is</h2><p>{esc(b['summary'])}</p><h2>{esc(P)} version {st.stamp('read')}</h2><p>{esc(b['version'])}</p>"
                f'<h2>Score {st.stamp("read")}</h2><p class="formula">value = J x E x C = {num(b["J"])} x {b["E"]} x {num(b["C"])} = {num(b["benefit"])}</p>'
                f'<p class="small">J = highest job score {num(b["j_max"])} + breadth {num(b["j_bonus"])} ({len(b["jobs"])} job{"s" if len(b["jobs"]) > 1 else ""}). E: {self.e_tags(b["e_parts"], ITEM_E)}. C = 1 + {self.step:g} x (k - 1), k = {b["k"]} product{"s" if b["k"] > 1 else ""} with a source pattern.{divide}<br>'
                f"{fit_line}Effort {b['effort']} ({b['effort_basis']}"
                + (f": {esc(b['effort_note'])}" if b["effort_note"] else "")
                + f"). {esc(self.prio_why(b))}.</p>"
                f"<h2>Sources</h2>{self.src_block(b)}{self.thumbs(b)}"
                f"<h2>Risks</h2><p>{esc(b['risks'])}</p><h2>Unknowns</h2><p>{esc(b['unknowns'] or 'none recorded')}</p></section>"
            )
        psel = (
            '<span class="grp"><span class="glab">Product</span><select data-fkey="products" aria-label="Filter by product"><option value="all">All products</option>'
            + "".join(f'<option value="{s}">{p.name[s]}</option>' for s in p.order)
            + "</select></span>"
        )
        sort = ('<span class="grp"><span class="glab">Sort</span><select data-sortfor="backlist" aria-label="Sort rows"><option value="order:asc">Rank</option><option value="value:desc">Value</option>'
                + (f'<option value="fit:desc">{esc(P)} fit</option>' if fit_on else "") + '<option value="eff:asc">Effort, small first</option></select></span>')  # fmt: skip
        flt = (f'<div class="filters" data-filterbar="backlist">{self.fgroup("Priority", "pri", [("1", "P1 copy first"), ("2", "P2 next"), ("3", "P3 later")])}{self.fgroup("Effort", "effort", [("S", "S"), ("M", "M"), ("L", "L")])}{psel}{self.job_select()}{sort}'
               f'<input type="search" placeholder="Search rows" aria-label="Search backlog rows"><span class="small muted" data-fcount></span></div>')  # fmt: skip
        th = self.th
        table = (f'<div class="pane tall"><table class="t stack compact" id="backlist" data-sortable><thead><tr>{th("order", "#", "n")}<th>Id</th><th>Row</th>{th("pr", "P")}{th("value", "Value")}<th>J x E x C</th>{th("eff", "Effort")}{th("fit", "Fit", "n") if fit_on else ""}<th>Products</th><th>Jobs</th></tr></thead>'
                 f'<tbody>{"".join(rows_)}</tbody></table></div>')  # fmt: skip
        c = Counter(b["priority"] for b in m["backlog"])
        n_src = sum(len(v) for b in m["backlog"] for v in b["sources"].values())
        derived = (
            f" {' and '.join(self.derived_names)} {'has' if len(self.derived_names) == 1 else 'have'} no pattern file: its sources are derived from the UX-choice lists of its briefs and counted once, like any product."
            if self.derived_names
            else ""
        )
        lede = (f"{n_src} source patterns folded into {len(m['backlog'])} rows ({c[1]} copy first, {c[2]} next, {c[3]} later); every source pattern sits in exactly one row. Ranked by value = J x E x C, recomputed by <code>teardown-kit cross score</code>; nothing is ordered by hand."
                f"{derived} * effort is an estimate, with its reason in the row.")  # fmt: skip
        return self.shell(
            "backlog",
            "Merged backlog",
            f'{self.head("Merged backlog", lede)}{flt}{table}<div id="dets">{"".join(dets)}</div>',
            lede,
        )

    # ------------------------------------------------------------------ whitespace
    def page_whitespace(self) -> str:
        m, P = self.m, self.P
        cards = []
        for w in m["whitespace"]:
            cards.append(
                f'<article class="card wcard" id="{w["id"]}" data-w="{w["id"]}"><header><h2>{esc(w["title"])}</h2><span class="hm"><span class="id">{w["id"]}</span><span class="tag">{esc(w["kind"])}</span>{st.stamp("read")}</span></header>'
                f'<p class="small muted">{esc(w["who"])} · {" ".join(self.jchip(j) for j in w["jobs"])}</p>'
                f'<dl class="kv kv2"><dt>Why it is open</dt><dd>{esc(w["open"])}</dd><dt>{esc(P)} angle</dt><dd>{esc(w["angle"])}</dd></dl>'
                f'<details class="more"><summary>Risk, what exists and the evidence ({len(w["ev"])} rows)</summary><p class="small"><b>Risk.</b> {esc(w["risk"])}</p><p class="small"><b>What exists.</b> {esc(w["served"])}</p>{self.ev_list(w["ev"])}</details></article>'
            )
        lede = (f"{len(m['whitespace'])} jobs and decisions that none of the {self.p.count_word} products serves well, read from each teardown's own gap list, from review themes and from counts that the <code>[[measure]]</code> entries re-run. "
                f"Open a card for the risk, what exists and the evidence. An absence in public evidence is not proof that a feature does not exist.")  # fmt: skip
        return self.shell(
            "whitespace",
            "Whitespace",
            f'{self.head("Whitespace", lede)}<div class="wgrid">{"".join(cards)}</div>',
            lede,
        )

    # ------------------------------------------------------------------ re-weight
    @staticmethod
    def nf(v) -> str:
        return f"{round(float(v) + 1e-9, 2):g}"

    @staticmethod
    def wpath(o, path):
        for k in path.split("."):
            o = o[int(k)] if isinstance(o, list) else o[k]
        return o

    def ctl_html(self, c) -> str:
        """One control of the Re-weight page: a label row with the default and a reset, then the input (a slider with a number box, a select or a checkbox)."""
        cur = d = self.wpath(self.rw_data["defaults"], c["path"])
        cid = f"c-{slug(c['path'])}"
        lab = f'<label for="{cid}">{esc(c["label"])}</label>'
        hint = f'<span class="hint">{esc(c["hint"])}</span>' if c.get("hint") else ""
        defv = "default " + (
            str(d).lower()
            if isinstance(d, bool)
            else self.nf(d)
            if isinstance(d, (int, float))
            else str(d)
        )
        if c["kind"] == "range":
            inp = (f'<input type="range" id="{cid}" data-ctl="{c["path"]}" min="{c["min"]}" max="{c["max"]}" step="{c["step"]}" value="{cur}" aria-label="{esc(c["label"])}">'
                   f'<input type="number" class="num" data-ctl="{c["path"]}" min="{c["min"]}" max="{c["max"]}" step="{c["step"]}" value="{cur}" aria-label="{esc(c["label"])} (number)">')  # fmt: skip
        elif c["kind"] == "select":
            inp = (
                f'<select id="{cid}" data-ctl="{c["path"]}" aria-label="{esc(c["label"])}">'
                + "".join(
                    f'<option value="{esc(o["value"])}"{" selected" if str(o["value"]) == str(cur) else ""}>{esc(o["label"])}</option>'
                    for o in c["options"]
                )
                + "</select>"
            )
        else:
            inp = f'<input type="checkbox" id="{cid}" data-ctl="{c["path"]}"{" checked" if cur else ""} aria-label="{esc(c["label"])}">'
        return (f'<div class="ctl k-{c["kind"]}" data-path="{c["path"]}"><div class="ctop">{lab}<span class="def">{esc(defv)}</span>'
                f'<button class="rst" type="button" data-rst="{c["path"]}" aria-label="Reset {esc(c["label"])}" disabled>reset</button></div>'
                f'<div class="cin">{inp}</div>{hint}</div>')  # fmt: skip

    def page_weights(self) -> str:
        m, RW, nf = self.m, self.rw_data, self.nf
        n_rows, n_jobs = len(m["backlog"]), len(RW["jobs"])
        ctl = {c["path"]: self.ctl_html(c) for c in RW["controls"]}
        group = lambda name, kinds=None: "".join(
            ctl[c["path"]]
            for c in RW["controls"]
            if c["group"] == name and (kinds is None or c["kind"] in kinds)
        )
        presets = "".join(
            f'<button class="preset" type="button" data-preset="{x["id"]}" aria-pressed="false" title="{esc(x["blurb"])}">{esc(x["name"])}</button>'
            for x in RW["presets"]
        )
        jobs = "".join(
            f'<div class="job" data-job="{j["id"]}" data-actor="{slug(j["actor"])}"><div class="jhead"><span class="jtitle"><span class="id">{j["id"]}</span> {esc(j["name"])}</span>'
            f'<span class="jnow"><b class="jval">{nf(j["J"])}</b><span class="jdef">default {nf(j["J"])}</span></span></div>'
            f'<div class="jrow"><input type="range" class="js" min="0" max="5" step="0.05" value="{nf(j["J"])}" aria-label="{j["id"]} importance">'
            f'<input type="number" class="num jn" min="0" max="5" step="0.05" value="{nf(j["J"])}" aria-label="{j["id"]} importance (number)">'
            f'<label class="mute"><input type="checkbox" aria-label="Mute {j["id"]}"> mute</label><button class="rst jrst" type="button" aria-label="Reset {j["id"]}" disabled>reset</button></div></div>'
            for j in RW["jobs"]
        )  # fmt: skip
        products = "".join(
            f'<label class="chk"><input type="checkbox" data-fp="{s}" aria-label="Count {esc(RW["names"][s])}" checked> {esc(RW["names"][s])}</label>'
            for s in RW["products"]
        )
        efforts = "".join(
            f'<label class="chk"><input type="checkbox" data-fe="{e}" aria-label="Show effort {e}" checked> {e}</label>'
            for e in ("S", "M", "L")
        )
        fams: dict[str, list] = {}
        for x in RW["lens"]:
            fams.setdefault(x["family"], []).append(x)
        lens_opts = '<option value="">Any lens term</option>' + "".join(
            f'<optgroup label="{esc(f)}">'
            + "".join(
                f'<option value="{esc(x["id"])}">{esc(x["name"])}</option>' for x in xs
            )
            + "</optgroup>"
            for f, xs in fams.items()
        )
        lens_hint = next(
            c["hint"] for c in RW["controls"] if c["path"] == "filter.lens"
        )
        controls = (
            f'<form class="controls" id="controls" aria-label="Re-weighting controls" onsubmit="return false">'
            f'<section class="cgrp"><h2>Presets</h2><div class="presets">{presets}</div><p class="small muted" id="presetnote">The default: computed job scores, evidence and agreement as on the Backlog page.</p></section>'
            f'<section class="cgrp"><h2>Jobs: importance 0 to 5</h2><p class="small muted">A slider replaces a job\'s computed score; mute takes the job out of every row (not even the breadth bonus counts it).</p>'
            f'<div class="jfilter"><input type="search" id="jsearch" placeholder="Filter jobs by actor or name" aria-label="Filter jobs"><span class="small muted" id="jcount">{n_jobs} of {n_jobs}</span></div>'
            f'<div class="joblist" id="joblist">{jobs}</div></section>'
            f'<section class="cgrp"><h2>Scoring weights</h2>{group("Scoring weights")}</section>'
            + (f'<section class="cgrp"><h2>Priority rules</h2>{group("Priority rules")}</section>')
            + f'<section class="cgrp"><h2>Filters</h2>{group("Filters", ("check",))}'
            f'<div class="ctl" data-ctl="filter.products"><span class="lab">Products counted</span><div class="chks">{products}</div><span class="hint">Unticking a product rescores the rows without it, not only hides them.</span></div>'
            f'<div class="ctl" data-ctl="filter.effort"><span class="lab">Effort shown</span><div class="chks">{efforts}</div><span class="hint">Hides rows after scoring.</span></div>'
            f'<div class="ctl" data-ctl="filter.lens"><label for="lens">Lens term</label><select id="lens" aria-label="Lens term">{lens_opts}</select><span class="hint">{esc(lens_hint)}</span></div>'
            f'{ctl["view.order_by"]}</section>'
            f'<section class="cgrp"><h2>Share</h2><div class="dl"><button class="btn" type="button" id="dl-toml">Download weights.toml</button><button class="btn" type="button" id="dl-json">Download ranking.json</button>'
            f'<button class="btn" type="button" id="copy">Copy link</button><button class="btn" type="button" id="reset">Reset all</button></div>'
            f'<p class="small muted">The link carries every control. The file is the schema of <code>weights.toml</code> plus <code>[job_override]</code>: <code>teardown-kit cross score --weights FILE --print</code> ranks the same order.</p></section>'
            f'<section class="cgrp"><h2>What changed</h2><div class="chips" id="changed"></div></section></form>'
        )  # fmt: skip
        lede = self.head(
            "Re-weight the backlog",
            "Every control here is a way of weighing the same public evidence. Move one and the backlog and the decision types re-rank live; the URL holds the state so a ranking can be shared. No external demand data was used; the sliders express the operator's priorities, and every score is OUR READ.",
            read=True,
        )
        toolbar = ('<div class="rwbar"><div class="modes" role="group" aria-label="Show"><button class="fb" type="button" data-mode="rows" aria-pressed="true">Backlog rows</button><button class="fb" type="button" data-mode="types" aria-pressed="false">Decision types</button></div>'
                   '<input type="search" id="search" placeholder="Search rows" aria-label="Search rows">'
                   '<button class="btn ctltoggle" type="button" id="ctlbtn" aria-expanded="false" aria-controls="controls">Controls</button></div>'
                   f'<p class="small rwstatus" id="status" role="status" aria-live="polite">{n_rows} rows, default order.</p>')  # fmt: skip
        strip = (
            '<section class="card stripcard"><h2>Top ten now</h2><ol class="strip" id="strip">'
            + "".join(
                f'<li><span class="n">{i}</span> <a class="id" href="#x-{b["id"]}">{b["id"]}</a></li>'
                for i, b in enumerate(m["backlog"][:10], 1)
            )
            + "</ol></section>"
        )
        th = "".join(
            f'<th class="{c}">{lab}</th>'
            for c, lab in (
                ("n", "#"),
                ("n was", "was"),
                ("mv", "move"),
                ("", "id"),
                ("", "name"),
                ("n", "value"),
                ("", "priority"),
                ("", "jobs"),
                ("n", "effort / E"),
            )
        )
        rows = "".join(
            f'<tr id="x-{b["id"]}" data-row data-id="{b["id"]}" data-order="{b["rank"]}" data-value="{b["value"]}" data-pr="{b["priority"]}"><td class="n">{b["rank"]}</td><td class="n was">{b["rank"]}</td><td class="mv"><span class="same">=</span></td>'
            f'<td><span class="id">{b["id"]}</span></td><th scope="row"><a class="rowlink" href="#x-{b["id"]}">{esc(b["title"])}</a></th>'
            f'<td class="n"><button class="val" type="button" data-x="{b["id"]}" aria-label="Breakdown of {b["id"]}">{nf(b["value"])}</button></td><td><span class="pr pr{b["priority"]}">P{b["priority"]}</span></td>'
            f'<td class="jobs">{" ".join(b["jobs"])}</td><td class="n eff">{b["effort"]}</td></tr>'
            for b in m["backlog"]
        )  # fmt: skip
        table = (f'<div class="card tablecard"><div class="pane rwpane"><table class="t rwtable" id="rwtable"><caption class="visually-hidden">The backlog re-ranked under the current controls; the default order until a control moves.</caption>'
                 f'<thead><tr>{th}</tr></thead><tbody id="tbody">{rows}</tbody></table></div></div>')  # fmt: skip
        body = '<div class="xpop" id="x" role="dialog" aria-label="Score breakdown" hidden><button class="btn xclose" type="button" id="xclose" aria-label="Close">Close</button><div id="xbody"></div></div><div class="ctlscrim" id="ctlscrim"></div>'
        main = f'{lede}<div class="rw"><div class="rwctlcol">{controls}</div><div class="rwout">{toolbar}{strip}{table}</div></div>'
        return self.shell(
            "weights",
            "Re-weight",
            main,
            "Re-weight the backlog and the decision types live: job importance, weights, priority rules and filters, with the state in the URL.",
            scripts=("engine.js", "weights.js"),
            data=RW,
            body=body,
        )

    # ------------------------------------------------------------------ overview
    def page_index(self) -> str:
        m, p, P, NAME = self.m, self.p, self.P, self.p.name
        bl, types, ws = m["backlog"], m["types"], m["whitespace"]
        c = Counter(b["priority"] for b in bl)
        cv = Counter(t["convergence"] for t in types)
        mx = max(b["value"] for b in bl)
        fit_on = bool(p.fit_parts)
        top = "".join(
            f'<tr><td class="n">{b["rank"]}</td><td class="hs"><span class="id">{b["id"]}</span></td><th scope="row"><a class="rowlink" href="backlog.html#det-{b["id"]}">{esc(b["title"])}</a></th><td><span class="pr pr{b["priority"]}">P{b["priority"]}</span></td>'
            f'<td>{self.vbar(b["value"], mx)}</td><td class="hs">{b["effort"]}{"*" if b["effort_basis"] != "median" else ""}</td>' + (f'<td class="n hs">{b["fit"]["total"]}/{p.fit_max}</td>' if fit_on else "") + f'<td class="hs">{self.prodset(b["products"])}</td></tr>'
            for b in bl[:10]
        )  # fmt: skip
        conv = "".join(
            f'<li><a class="rowlink" href="grid.html#det-{t["id"]}">{t["id"]} {esc(t["name"])}</a>: {t["k"]} of {len(t["products"])} choose <em>{esc(next(o["label"] for o in t["options"] if o["key"] == t["modal"]))}</em></li>'
            for t in sorted(types, key=lambda t: (-t["value"], t["id"])) if t["convergence"] == "converged"
        )  # fmt: skip
        sub = "".join(
            f"<div><span>{NAME[s['key']]}</span><b>{s['claims']:,} claims, {s['patterns']} patterns{' (derived)' if s['patterns_derived'] else ''}, {s['decisions']} decisions</b></div>"
            for s in m["subjects"]
        )
        nums = (f'<div><span>Jobs</span><b>{m["counts"]["jobs"]}</b></div><div><span>Decision types (decisions)</span><b>{m["counts"]["types"]} ({m["counts"]["decisions"]})</b></div><div><span>Backlog rows (source patterns)</span><b>{m["counts"]["backlog"]} ({m["counts"]["patterns"]})</b></div>'
                f'<div><span>Whitespace items</span><b>{m["counts"]["whitespace"]}</b></div><div><span>Evidence rows under jobs and whitespace</span><b>{m["counts"]["evidence_rows"]}</b></div>')  # fmt: skip
        n_top = min(4, len(m["jobs"]))
        top_ids = [j["id"] for j in m["jobs"][:n_top]]
        p1_top = sum(
            1 for b in bl if b["priority"] == 1 and any(j in top_ids for j in b["jobs"])
        )
        k = m["weights"]["convergence_label"]["converged_k"]
        aud = f" {esc(p.audience)}" if p.audience else ""
        hm = (
            f"<p><b>Where nobody helps.</b> {len(ws)} whitespace items."
            + (
                f" First: {esc(self.an.refs.measure_text(p.headline_measure))}."
                if p.headline_measure
                else ""
            )
            + "</p>"
        )
        derived = (
            f" {' and '.join(self.derived_names)} {'has' if len(self.derived_names) == 1 else 'have'} no pattern file, so its rows are derived from its briefs and counted once."
            if self.derived_names
            else ""
        )
        verdict = (f'<p>{numword(len(p.order)).capitalize()} finished teardowns ({", ".join(esc(NAME[s]) for s in p.order)}) read side by side against what {esc(P)} must do{aud}.</p>'
                   f'<p><b>Copy first.</b> {phrase_priority(c, len(bl))}; {phrase_top_jobs(p1_top, c[1], n_top)} ({", ".join(top_ids)}). The ten with the highest value are below.</p>'
                   f'<p><b>Where products agree.</b> {phrase_converged(cv, len(types), k)}.</p>{hm}'
                   f'<p class="small muted">Public evidence only: no external demand data. Every score is OUR READ and shows its rubric on the Method page.{esc(derived)}</p>')  # fmt: skip
        legend = "".join(
            f"<li>{st.stamp(k_)} <span>{esc(d)}</span></li>"
            for k_, (_, d) in st.KINDS.items()
        )
        doors = [("jobs", "Jobs", len(m["jobs"]), "Who needs what, ranked, with evidence"), ("grid", "Decision grid", len(types), "How each product decides, side by side"), ("backlog", "Backlog", len(bl), "What to copy, in order of value"),
                 ("weights", "Re-weight", len(self.rw_data["presets"]) - 1, "Change what matters; watch the ranking move"), ("whitespace", "Whitespace", len(ws), "What none of them serves"), ("method", "Method", len(m["findings"]), "Findings about the inputs, scores, stamps, limits")]  # fmt: skip
        nav = "".join(
            f'<a class="card" href="{k_}.html"><span class="n">{n}</span><b>{esc(t)}</b><br><span class="small muted">{esc(d)}</span></a>'
            for k_, t, n, d in doors
        )
        fit_th = '<th class="n hs">Fit</th>' if fit_on else ""
        main = (f'{self.head(p.title, p.deck, read=False)}'
                f'<div class="cols"><section class="card verdict c12"><h2>Reading {st.stamp("read")}</h2>{verdict}</section>'
                f'<section class="card c8"><h2>The ten rows with the highest value {st.stamp("read")}</h2><div class="pane"><table class="t compact"><thead><tr><th class="n">#</th><th class="hs">Id</th><th>Row</th><th>P</th><th>Value</th><th class="hs">Effort</th>{fit_th}<th class="hs">Products</th></tr></thead><tbody>{top}</tbody></table></div>'
                f'<p class="small muted legend-foot">Value = job priority J x evidence strength E x convergence C. * effort is an estimate. <a href="backlog.html">All {len(bl)} rows</a>.</p></section>'
                f'<div class="c4 stackcol"><section class="card"><h2>In numbers</h2><div class="nums" style="grid-template-columns:1fr">{nums}{sub}</div></section>'
                f'<section class="card"><h2>Converged choices {st.stamp("read")}</h2><ul class="small">{conv}</ul></section></div>'
                f'<section class="card c12 nav3" style="border:0;background:none;padding:0">{nav}</section>'
                f'<section class="card c12"><h2>Stamps</h2><ul class="stamplegend">{legend}</ul></section></div>')  # fmt: skip
        return self.shell(
            "index",
            "Overview",
            main,
            f"{self.title}: jobs, decision grid, merged backlog and whitespace from {', '.join(NAME.values())}.",
        )

    # ------------------------------------------------------------------ method
    def reweight_card(self) -> str:
        an, P = self.an, self.P
        rows = "".join(
            f'<tr><th scope="row">{esc(x["name"])}</th><td>{esc(x["blurb"])}</td><td class="small">{" ".join(f"{r['rank']}. {r['id']} ({self.nf(r['value'])})" for r in an.ranking(an.load_weights(preset=x["id"]), top=3))}</td></tr>'
            for x in an.presets.values() if x["id"] != "default"
        )  # fmt: skip
        table = (
            f'<h3>Presets</h3><table class="t small-table"><thead><tr><th>Preset</th><th>What it says</th><th>Top three it puts first</th></tr></thead><tbody>{rows}</tbody></table>'
            if rows
            else ""
        )
        derived = (
            " Unticking a product, or ignoring sources derived from briefs, rescores the rows on the sources that remain (agreement and evidence); the other filters only hide rows."
            if self.derived_names
            else " Unticking a product rescores the rows on the sources that remain (agreement and evidence); the other filters only hide rows."
        )
        return (f'<section class="card"><h2>How re-weighting works {st.stamp("read")}</h2>'
                f'<p class="small">The <a href="weights.html">Re-weight page</a> runs the same formulas as <code>teardown-kit cross score</code> in the browser, over the same data the Backlog page shows. '
                f'<b>Jobs.</b> Each job\'s slider replaces its computed score (0 to 5); a job set to 0 is muted and counts for nothing, not even the breadth bonus. <b>Scoring weights.</b> Pain against frequency mixes the two scores (0.5 is the even mix the Backlog page uses); the relevance weights scale the jobs of each {esc(P)} relevance level; evidence strength is an exponent on E (1 counts it as it is, 2 squares it, 0 switches it off); the agreement bonus is what each further agreeing product adds; effort as today, divided (value x M / effort) or ignored. '
                f'<b>Priority rules.</b> A row is priority 3 when its fit total or a fit part is below its minimum; otherwise P1 from a value and a fit total, P2 from a lower value. <b>Filters.</b>{derived} <b>Order</b> ranks by value (the Backlog page) or lists P1 rows first. '
                f'The URL holds every control, <code>Download weights.toml</code> writes the file <code>teardown-kit cross score --weights FILE --print</code> reads, and <code>Download ranking.json</code> holds both rankings.</p>'
                f'{table}</section>')  # fmt: skip

    def page_method(self) -> str:
        m, p, P, NAME = self.m, self.p, self.P, self.p.name
        w = m["weights"]
        jw, iw, pr, cvl = w["job"], w["item"], w["priority"], w["convergence_label"]
        prod_rows = "".join(
            f'<tr><th scope="row">{NAME[s["key"]]}</th><td class="n">{s["claims"]:,}</td><td class="n">{s["reviews"]:,} ({s["review_texts"]:,})</td><td class="n">{s["patterns"]}{" (derived)" if s["patterns_derived"] else ""}</td><td class="n">{s["decisions"]}</td></tr>'
            for s in m["subjects"]
        )
        rub = "".join(
            f'<tr><td class="n">{k}</td><td>{esc(jw["f_rubric"][str(k)])}</td><td>{esc(jw["p_rubric"][str(k)])}</td></tr>'
            for k in (5, 4, 3, 2, 1)
        )
        rel = "".join(
            f"<li><b>{k}</b>: {esc(v)}</li>"
            for k, v in sorted(jw["r_rubric"].items(), reverse=True)
        )
        finds = "".join(
            f'<li><b>{esc(f["id"])}</b> <span class="muted">{esc(f["where"])}</span><br>{esc(f["what"])} <em>{esc(f["handling"])}</em></li>'
            for f in m["findings"]
        )
        fit_on = bool(p.fit_parts)
        share = jw["pain_share"]
        mix = (
            "((frequency + pain) / 2)"
            if share == 0.5
            else f"((1 - {share:g}) x frequency + {share:g} x pain)"
        )
        prio = (f"3 if fit total is below {pr['min_fit_p2']}; 1 if value is at least {pr['p1_value']:g}, fit total at least {pr['min_fit_p1']} and effort is not L; 2 if value is at least {pr['p2_value']:g}; else 3. " if fit_on
                else f"1 if value is at least {pr['p1_value']:g} and effort is not L; 2 if value is at least {pr['p2_value']:g}; else 3. ")  # fmt: skip
        left = (f'<section class="card"><h2>How the scores work {st.stamp("read")}</h2><p>Nothing is ranked by hand. <code>teardown-kit cross score</code> reads <code>weights.toml</code> and the subjects\' files and writes the order; the site check recomputes it.</p>'
                f'<p class="formula">J = {mix} x relevance weight ({", ".join(f"{k}: {v}" for k, v in jw["r_weight"].items())})<br>value = J x E x C<br>C = 1 + {iw["convergence_step"]} x (k - 1)<br>row J = largest job J + {iw["breadth_bonus"]} per further job, at most {iw["breadth_cap"]}</p>'
                f'<p class="small">Priority, first rule that matches: {prio}The value thresholds are <code>p1_value</code> and <code>p2_value</code> of weights.toml and are written here so anyone can move them. '
                f"Effort is the median of the sources' efforts (S 1, M 2, L 3); rows whose sources carry no effort have an estimate with its reason. Convergence: <em>converged</em> when the modal option is used by at least {cvl['converged_k']} products and {int(cvl['converged_share'] * 100)}% of those that show the type; <em>split</em> when two or more options are each used by two products; <em>mixed</em> otherwise; <em>single</em> for one product.</p>"
                f'<h3>Frequency and pain, scored 1 to 5 {st.stamp("read")}</h3><table class="t small-table"><thead><tr><th class="n">score</th><th>Frequency f</th><th>Pain p</th></tr></thead><tbody>{rub}</tbody></table>'
                f'<h3>{esc(P)} relevance r {st.stamp("read")}</h3><ul class="small">{rel}</ul>'
                f'<h3>Evidence strength E, 1 to 5 {st.stamp("read")}</h3><p class="small">Jobs: {"; ".join(esc(x) for x in jw["e_rubric"])}.<br>Rows and types: {"; ".join(esc(x) for x in iw["e_rubric"])}.</p></section>')  # fmt: skip
        limits = [esc("No demand data. No survey, usage figure, market size or interview; frequency and pain are our reading, and a job's score says how much we would bet on it, not how many people want it."),
                  esc(f"{numword(len(p.order)).capitalize()} products is a small sample. Convergence among {numword(cvl['converged_k'])} products is a hint that a choice is safe, not that it suits {P}'s users."),
                  "Public evidence only; a blank cell means <em>not seen</em>, never <em>absent</em>.",
                  esc("Mock-ups are a vendor's picture of its product, not a live session; the stamp says which.")]  # fmt: skip
        limits += [
            esc(
                f"{x['name']} patterns are derived from its briefs ({x['patterns']} items), counted once per product, never more than the briefs show."
            )
            for x in m["subjects"]
            if x["patterns_derived"]
        ]
        right = (f'<section class="card"><h2>Stamps</h2><ul class="stamplegend" style="grid-template-columns:1fr">{"".join(f"<li>{st.stamp(k)} <span>{esc(d)}</span></li>" for k, (_, d) in st.KINDS.items())}</ul>'
                 f'<p class="small muted">A decision row that carries its own stamp keeps it; the other products\' pictures are stamped from where the picture came from.</p></section>'
                 f'<section class="card"><h2>What each product contributes</h2><div class="pane"><table class="t small-table"><thead><tr><th>Product</th><th class="n">Claims</th><th class="n">Review rows (distinct texts)</th><th class="n">Patterns</th><th class="n">Decisions</th></tr></thead><tbody>{prod_rows}</tbody></table></div>'
                 f'<p class="small muted">Claims are the quotes each teardown holds; review rows are third-party comments and store ratings, in files that overlap.</p></section>'
                 f'<section class="card"><h2>Limits {st.stamp("read")}</h2><ul class="small">{"".join(f"<li>{x}</li>" for x in limits)}</ul></section>'
                 f'<section class="card"><h2>What the inputs got wrong ({len(m["findings"])})</h2><ul class="small">{finds}</ul><p class="small muted">The same list is <code>{esc(os.path.relpath(p.findings, p.root))}</code>.</p></section>'
                 f'{self.reweight_card()}'
                 f'<section class="card"><h2>Re-run</h2><p class="small"><code>teardown-kit cross pack</code> rewrites the pack, <code>cross site</code> this site; <code>cross check</code> checks the pages against the evidence and recomputes the scores; <code>cross selftest</code> breaks copies of the pages and checks the check notices.</p></section>')  # fmt: skip
        return self.shell(
            "method",
            "Method",
            f'{self.head("Method and limits", "How the numbers were made, what they cannot tell you and what the inputs got wrong.", read=False)}<div class="two"><div class="stackcol">{left}</div><div class="stackcol">{right}</div></div>',
            "How the cross-product scores are computed.",
        )

    # ------------------------------------------------------------------ build
    def pages(self) -> dict[str, str]:
        return {
            "index": self.page_index(),
            "jobs": self.page_jobs(),
            "grid": self.page_grid(),
            "backlog": self.page_backlog(),
            "weights": self.page_weights(),
            "whitespace": self.page_whitespace(),
            "method": self.page_method(),
        }

    def write(self) -> dict[str, str]:
        self.out.mkdir(parents=True, exist_ok=True)
        for f in self.out.glob("*.html"):
            f.unlink()
        pages = self.pages()
        for k, h in pages.items():
            (self.out / f"{k}.html").write_text(h)
        used = {Path(v).name for v in self.figs}
        for f in self.img.glob("*") if self.img.is_dir() else []:
            if f.name not in used:
                f.unlink()
        return pages

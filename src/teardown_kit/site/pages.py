"""Page builders for every page except the map and the decisions page (mapview.py, decview.py). Each returns the main-column
HTML; build.py wraps and writes it. Numbers come from `artifact/data.json` (numbers.build); texts come from the subject's
content.toml and out/replicate/patterns.jsonl, so the site and the pack cannot disagree.
"""

from __future__ import annotations

import collections

from . import decisions as dc
from . import evidence as ev
from .base import esc, fmt
from .evidence import ORIGINS
from .numbers import build as _build
from .render import (
    BNAME,
    BNUM,
    CLAIMS,
    CONTENT,
    FIG_KEYS,
    PICS,
    USED,
    chip,
    chip_row,
    fig,
    md_inline,
    origin_stack,
    read_group,
)
from .stamp import CLAIM_KIND, KINDS, WHERE, stamp

D = _build()
SITE = CONTENT["site"]
FLOWS = ev.flows()
FLOW = {f["key"]: f for f in FLOWS}
GAPS = {g["id"]: g for g in CONTENT.get("gap", [])}
DEC = dc.rows()
HO = ev.handoffs()
HOS = {h["n"]: h for h in HO["handoff"]}
PATS = {p["id"]: p for p in ev.patterns()}
TOTAL = D["totals"]
ST = ev.step_index()
DEC_BY_PIC = collections.defaultdict(list)
for _r in DEC:
    DEC_BY_PIC[_r["pic_key"]].append(_r["id"])
LENS_NAME = dc.lenses()
OFF = ev.CFG.toml.get("stages", {}).get("offaxis", "offaxis")
ENABLED = set(ev.CFG.pages)
INDEX = CONTENT.get("index", {})
STAGES = CONTENT.get("stages", {})
WHO = CONTENT.get("who", {})
GAP_KIND = CONTENT.get("gap_kind", {})
METHOD = CONTENT.get("method", {})
DIST = CONTENT.get("distribution", {})


# ---------------------------------------------------------------- small pieces shared by pages
def stage_tag(sid: str) -> str:
    if "stages" not in ENABLED:
        return f'<span class="tag">{BNUM.get(sid, "")} {esc(BNAME.get(sid, STAGES.get("offaxis_name", "off the axis")))}</span>'
    if sid == OFF:
        return f'<a class="tag" href="stages.html#st-offaxis">{esc(STAGES.get("offaxis_name", "off the axis"))}</a>'
    return f'<a class="tag" href="stages.html#st-{sid}"><b>{BNUM[sid]}</b> {esc(BNAME[sid])}</a>'


def dec_links(ids, cap: int = 6) -> str:
    ids = sorted(dict.fromkeys(ids))
    if "decisions" not in ENABLED:
        return (
            f'<span class="dlinks"><span class="small muted">Decisions</span>{" ".join(ids)}</span>'
            if ids
            else ""
        )
    shown = "".join(
        f'<a class="did" href="decisions.html#{i}">{i}</a>' for i in ids[:cap]
    )
    return (
        f'<span class="dlinks"><span class="small muted">Decisions</span>{shown}{f"<span class=small>+{len(ids) - cap}</span>" if len(ids) > cap else ""}</span>'
        if ids
        else ""
    )


def gap_line(gid: str, lead: str = "not visible") -> str:
    g = GAPS[gid]
    if "gaps" not in ENABLED:
        return f'<span class="gaprow"><span class="tag nv">{esc(lead)}</span> {esc(g["title"])} {stamp("read")}</span>'
    return f'<span class="gaprow"><span class="tag nv">{esc(lead)}</span> {esc(g["title"])} <a href="gaps.html#gap-{gid}">gap</a> {stamp("read")}</span>'


def ho_links(ns) -> str:
    if "map" not in ENABLED:
        return " ".join(str(n) for n in ns)
    return "".join(
        f'<a class="horef" href="map.html#ho-{n}" title="{esc(HOS[n]["title"])}">{n}</a>'
        for n in ns
    )


def pat_links(ps) -> str:
    if "patterns" not in ENABLED:
        return " ".join(str(p) for p in ps if p in PATS)
    return "".join(
        f'<a class="pid" href="patterns.html#{p}" title="{esc(PATS[p]["title"])}">{p}</a>'
        for p in ps
        if p in PATS
    )


def head(title: str, sub: str = "") -> str:
    return (
        f'<div class="head"><h1>{esc(title)}</h1>{f"<p>{sub}</p>" if sub else ""}</div>'
    )


def stamp_legend() -> str:
    items = "".join(
        f"<li>{stamp(k)}<span>{esc(KINDS[k][1])}</span></li>" for k in KINDS
    )
    return f'<ul class="stamplegend">{items}</ul>'


def kv(*pairs) -> str:
    return (
        "<dl class=kv>"
        + "".join(f"<dt>{esc(k)}</dt><dd>{v}</dd>" for k, v in pairs if v)
        + "</dl>"
    )


def _rows(title: str, rows: list[dict], cols: list[tuple[str, str]]) -> str:
    """A small table: columns are (field, heading); the first field is the row header and a row's claims become a chip row."""
    if not rows:
        return ""
    f0 = cols[0][0]
    body = "".join(
        f'<tr><th scope="row">{esc(r.get(f0, ""))}</th>{"".join(f"<td>{md_inline(str(r.get(f, '')))}</td>" for f, _ in cols[1:])}<td>{chip_row(r.get("claims", []))}</td></tr>'
        for r in rows
    )
    head_ = "".join(f"<th>{esc(h)}</th>" for _, h in cols) + "<th>Evidence</th>"
    return f'<section class="card"><h2>{esc(title)}</h2><div class="pane"><table class="t"><thead><tr>{head_}</tr></thead><tbody>{body}</tbody></table></div></section>'


# ---------------------------------------------------------------- index
def page_index() -> str:
    v = CONTENT.get("verdict", {})
    cl = TOTAL["claims"]
    loops = ""
    for i, r in enumerate(CONTENT.get("loop", []), 1):
        decs = [d["id"] for d in DEC if set(d["handoffs"]) & set(r.get("handoffs", []))]
        loops += (
            f'<div class="card" id="loop-{r["id"]}"><h3><span class="no">{i}</span>{esc(r["title"])}</h3><p>{md_inline(r["text"])}</p>{chip_row(r.get("claims", []))}'
            f'<p class="dlinks"><span class="small muted">Map</span>{ho_links(r.get("handoffs", []))}<span class="small muted">Patterns</span>{pat_links(r.get("patterns", []))}</p>{dec_links(decs, 4)}</div>'
        )
    lens = "".join(
        f'<tr><th scope="row">{esc(f["lens"])}</th><td>{md_inline(f["answer"])}{chip_row(f.get("claims", []))}</td><td>{md_inline(f.get("gap", ""))} {stamp("read")}</td><td><a href="{esc(f.get("page", ""))}">Open</a></td></tr>'
        for f in CONTENT.get("finding", [])
    )
    numbers = [
        (fmt(TOTAL["claims_all"]), "claims, each with a verbatim quote"),
        (
            f"{TOTAL['pages']['read']} + {TOTAL['pages']['third_party']}",
            "vendor and third-party pages read",
        ),
        (
            f"{TOTAL['videos']['video']} + {TOTAL['videos']['tp']}",
            "vendor and third-party videos",
        ),
    ]
    if TOTAL["tours"]["demos"]:
        numbers.append(
            (
                f"{TOTAL['tours']['demos']} tours",
                f"{TOTAL['tours']['steps']} steps, {TOTAL['tours']['clicks']} clicks",
            )
        )
    numbers += [
        (str(TOTAL["patterns"]), "patterns for the reader's product"),
        (str(TOTAL["decisions"]), "design decisions read off screens"),
        (f"{TOTAL['handoffs']}", f"map hand-offs ({TOTAL['dashed']} not visible)"),
        (str(TOTAL["gaps"]), "visible gaps"),
    ]
    nums = "".join(
        f"<div><span>{esc(b)}</span><b>{esc(a)}</b></div>" for a, b in numbers
    )
    flows = "".join(
        f'<a class="card" href="{esc(f.get("page", f["key"] + ".html"))}"><h3>{esc(f["label"])}</h3><p class="small muted">{esc(f.get("who", ""))}</p>'
        f'<p class="small">{D["flows"][f["key"]]["steps"]} steps, {D["flows"][f["key"]]["screens"]} screens. <b>Biggest gap:</b> {esc(GAPS.get(f.get("gap", ""), {}).get("title", "none recorded"))}</p></a>'
        for f in FLOWS
    )
    return (
        head(SITE["title"], esc(SITE.get("sub", "")))
        + f'<section class="card verdict" id="top"><p class="eyebrow">{esc(INDEX.get("verdict_label", "Answer first"))}</p><p>{md_inline(v.get("lead", ""))}</p><p class="sec">{md_inline(v.get("second", ""))} {stamp("read")}</p>'
        f"<p><b>{md_inline(v.get('bottom', ''))}</b></p></section>"
        f'<div class="cols" style="margin-top:10px"><section class="c8"><h2>{esc(INDEX.get("loops_title", "The findings, as mechanics"))}</h2><div class="loop">{loops}</div></section>'
        f'<section class="c4 card"><h2>What is here</h2><div class="nums">{nums}</div><p class="small muted" style="margin-top:6px">Claims by origin</p>'
        f'{origin_stack(cl, "Claims by origin")}<p class="small" style="margin-top:4px">{fmt(TOTAL["claims_all"])} claims in all; every one resolves to a quote and a source on the Evidence page.</p></section></div>'
        f'<section class="card" style="margin-top:10px"><h2>{esc(INDEX.get("lens_title", "The answer by lens"))}</h2><div class="pane"><table class="t"><thead><tr><th>Lens</th><th>What we found</th><th>What is missing</th><th></th></tr></thead><tbody>{lens}</tbody></table></div></section>'
        f'<h2 style="margin-top:10px">{esc(INDEX.get("flows_title", "Journeys, by who walks them"))}</h2><div class="flowcards">{flows}</div>'
        f'<section class="card legend-foot" id="stamps"><h2>{esc(INDEX.get("stamps_title", "Four evidence stamps"))}</h2>{stamp_legend()}'
        f'<p class="small muted" style="margin-top:4px">Every picture, claim group and judgement on every page carries one stamp. {esc(INDEX.get("stamps_note", ""))}</p></section>'
    )


# ---------------------------------------------------------------- journeys
def step_row(s: dict) -> str:
    key = s["flow"]
    figs = "".join(fig(k, None, "mini", key) for k in s.get("screens", []))
    decs = [d for k in s.get("screens", []) for d in DEC_BY_PIC.get(k, [])]
    shots = (
        f'<div class="thumbs">{figs}</div>{dec_links(decs, 4)}'
        if figs
        else '<span class="tag nv">no screen</span>'
    )
    gap = gap_line(s["gap"]) if s.get("gap") else ""
    links = f"{stage_tag(s['stage'])}{pat_links(s.get('patterns', []))}{ho_links(s.get('handoffs', []))}"
    return (
        f'<article class="card step" id="step-{s["n"]}" data-flow="{key}" data-stage="{s["stage"]}"><div class="sn">{s["n"]}</div>'
        f'<div class="sb"><div class="ttl">{esc(s["title"])}</div><p style="margin:2px 0 0">{md_inline(s["lead"])}</p>{chip_row(s.get("claims", []))}{gap}</div>'
        f'<div class="ss">{shots}</div><div class="sl dlinks">{links}</div></article>'
    )


def page_flow(key: str) -> str:
    f = FLOW[key]
    steps = [s for s in CONTENT.get("step", []) if s["flow"] == key]
    st = D["flows"][key]
    body = "".join(step_row(s) for s in steps)
    pill = "".join(
        f'<span class="tag">{esc(ev.LABEL[o])} {n}</span> '
        for o, n in st["claims"].items()
        if n
    )
    gap = (
        f"<br><b>Biggest gap:</b> {esc(GAPS[f['gap']]['title'])} "
        + (f'<a href="gaps.html#gap-{f["gap"]}">gap</a> ' if "gaps" in ENABLED else "")
        + f"{stamp('read')} "
        if f.get("gap") in GAPS
        else ""
    )
    return (
        head(f["label"], esc(f.get("who", "")))
        + f'<div class="card" style="margin-bottom:8px"><p style="margin:0"><b>{st["steps"]} steps</b>, {st["screens"]} screens, {st["no_screen"]} steps with no screen. Claims cited: {pill}'
        f'{gap}<span class="small muted">{md_inline(CONTENT.get("journey_note", "Which screen sits on which step is our placement [OUR READ]; pictures carry the stamp of their origin."))}</span></p></div>'
        f'<div class="stepgrid" data-zoomset>{body}</div>'
    )


# ---------------------------------------------------------------- stages
def page_stages() -> str:
    rows = ""
    cross = collections.Counter(
        (s["flow"], s["stage"]) for s in CONTENT.get("step", [])
    )
    for b in D["blocks"]:
        c = b["claims"]
        ex = "".join(
            f'<span class="small muted">{esc(ev.LABEL[o][:7])}</span> {chip(i)} '
            for o, i in b["examples"].items()
        )
        rows += (
            f'<tr id="st-{b["id"]}" data-block="{b["id"]}" data-claim-count="{c.get(ev.ORIGINS[0], 0)}" data-claims-tour="{c.get("tour", 0)}" data-claims-video="{c.get("video", 0)}">'
            f'<td class="n"><b>{BNUM[b["id"]]}</b></td><th scope="row">{esc(b["name"])}<br><span class="small muted" style="font-weight:400">{esc(b.get("definition", ""))}</span></th>'
            f'<td class="n">{fmt(c.get(ev.ORIGINS[0], 0))}</td><td class="n">{c.get("tour", 0)}</td><td class="n">{fmt(c.get("video", 0))}</td><td class="n"><b>{fmt(sum(c.values()))}</b></td>'
            f'<td class="n">{b["steps"]}</td><td class="n">{b["decisions"]}</td><td class="n">{b["handoffs"]}</td><td>{ex}</td></tr>'
        )
    u = D["unmapped"]
    rows += (
        f'<tr class="off" id="st-offaxis" data-off-site="{u.get(ev.ORIGINS[0], 0)}" data-off-tour="{u.get("tour", 0)}" data-off-video="{u.get("video", 0)}"><td class="n">--</td><th scope="row">{esc(STAGES.get("offaxis_name", "Off the axis"))}<br>'
        f'<span class="small muted" style="font-weight:400">{esc(STAGES.get("offaxis_note", "Claims that are not a step of the workflow the teardown describes."))}</span></th>'
        f'<td class="n">{fmt(u.get(ev.ORIGINS[0], 0))}</td><td class="n">{u.get("tour", 0)}</td><td class="n">{fmt(u.get("video", 0))}</td><td class="n"><b>{fmt(sum(u.values()))}</b></td>'
        f'<td class="n">{D["steps_offaxis"]}</td><td class="n">{D["decisions_offaxis"]}</td><td class="n">{D["handoffs_offaxis"]}</td><td></td></tr>'
    )
    tp_origin = next((o for o in ev.ORIGINS if ev.CFG.claim_kind[o] == "tp"), None)
    tp = D["unstaged"] if tp_origin else {}
    if tp:
        rows += (
            f'<tr data-origin="tp"><td class="n">--</td><th scope="row">{esc(ev.LABEL[tp_origin])} claims {stamp("tp")}<br><span class="small muted" style="font-weight:400">Never put on the axis: pages, papers and recordings on other people\'s sites or channels.</span></th>'
            f'<td class="n" colspan="4"><b>{fmt(sum(tp.values()))}</b> claims, not staged</td><td colspan="4"></td></tr>'
        )
    heat = ""
    for f in FLOWS:
        cells = "".join(
            f'<td class="hc heat" data-flow="{f["key"]}" data-stage="{b["id"]}" data-n="{cross.get((f["key"], b["id"]), 0)}" style="--h:{min(cross.get((f["key"], b["id"]), 0) * 25, 90)}">{cross.get((f["key"], b["id"]), 0) or ""}</td>'
            for b in D["blocks"]
        )
        off = cross.get((f["key"], OFF), 0)
        heat += f'<tr><th scope="row"><a href="{esc(f.get("page", f["key"] + ".html"))}">{esc(f["label"])}</a></th>{cells}<td class="hc heat" data-flow="{f["key"]}" data-stage="{OFF}" data-n="{off}" style="--h:{min(off * 25, 90)}">{off or ""}</td></tr>'
    hh = "".join(
        f'<th class="n" title="{esc(b["name"])}"><a href="#st-{b["id"]}">{BNUM[b["id"]]}</a></th>'
        for b in D["blocks"]
    )
    g = D["gates"].get("mece", {})
    return (
        head(STAGES.get("title", "Stages: the steps of the workflow"), esc(D["axis"]))
        + f'<div class="cols"><section class="c12"><div class="pane"><table class="t"><thead><tr><th class="n">No.</th><th>Stage</th><th class="n">Site</th><th class="n">Tour</th><th class="n">Video</th><th class="n">On axis</th>'
        f'<th class="n" title="Journey steps on this stage">Steps</th><th class="n" title="Design decisions">Decis.</th><th class="n" title="Map hand-offs">Hand-offs</th><th>Highest-confidence claim per origin</th></tr></thead><tbody>{rows}</tbody></table></div></section>'
        f'<section class="c8 card"><h2>{esc(STAGES.get("heat_title", "Which journey stands on which stage (steps)"))}</h2><div class="pane"><table class="t small-table"><thead><tr><th>Journey</th>{hh}<th class="n">Off</th></tr></thead><tbody>{heat}</tbody></table></div></section>'
        f'<section class="c4 card"><h2>{esc(STAGES.get("derive_title", "How the axis was derived"))}</h2><p class="small">{esc(STAGES.get("derive_note", "Derived from the open codes of the claims, not chosen from pages."))} '
        f"MECE gate: <b>{'pass' if g.get('ok') else 'fail' if g else 'not run'}</b> over {g.get('blocks', len(D['blocks']))} blocks; the largest holds {g.get('max_share', 0):.1%} of the {fmt(g.get('on_axis', 0))} on-axis site claims, the smallest {g.get('min_count', 0)}. "
        f"{fmt(g.get('off_axis', 0))} site claims are off the axis. {stamp('read')}</p></section></div>"
    )


# ---------------------------------------------------------------- patterns
def pattern_detail(p: dict) -> str:
    pid = p["id"]
    figs = "".join(fig(k, None, "mini") for k in p["keys"])
    decs = [d["id"] for d in DEC if pid in d["patterns"]]
    hos = [h["n"] for h in HO["handoff"] if pid in h.get("patterns", [])]
    steps = [
        f'<a class="stepref" href="{esc(FLOW[s["flow"]].get("page", s["flow"] + ".html"))}#step-{s["n"]}">{esc(FLOW[s["flow"]]["label"])} {s["n"]}</a>'
        for s in CONTENT.get("step", [])
        if pid in s.get("patterns", [])
    ]
    vid = p.get("video")
    watch = (
        f'<a href="{esc(vid["url"])}" target="_blank" rel="noopener">Watch at {vid["t"] // 60}:{vid["t"] % 60:02d}</a> ({"vendor video" if vid.get("origin", "vendor") == "vendor" else "third-party video"})'
        if vid
        else ""
    )
    return (
        f'<article class="det card" id="{pid}"><h2>{pid} {esc(p["title"])}</h2><p>{esc(p["what_it_does"])}</p>'
        + kv(
            ("Why it works", chip_row(p["why_it_works"])),
            (
                f"{SITE.get('owner', 'Our')} version",
                esc(p.get("kuze_version", "")) + f" {stamp('read')}"
                if p.get("kuze_version")
                else "",
            ),
            (
                "Where a correction goes",
                esc(p["correction_path"]) + f" {stamp('read')}"
                if p.get("correction_path")
                else "",
            ),
            (
                "Lens",
                f'<span class="tag">{esc(LENS_NAME.get(p["lens"], p["lens"]))}</span> <span class="tag">priority {p.get("priority", "-")}</span> <span class="tag">effort {p.get("effort", "-")}</span>',
            ),
            ("Journey steps", " ".join(steps)),
            ("Map hand-offs", ho_links(hos)),
            ("Decisions", dec_links(decs, 99)),
            ("Video", watch),
        )
        + f'<div class="figs" style="--w:140px;margin-top:6px" data-zoomset>{figs}</div></article>'
    )


def page_patterns() -> str:
    ps = ev.patterns()
    lenses = sorted({p["lens"] for p in ps})
    btn = lambda key, val, text, on=False: (
        f'<button class="fb" type="button" data-fkey="{key}" data-fval="{val}" aria-pressed="{str(on).lower()}">{esc(text)}</button>'
    )
    bar = (
        f'<div class="filters" data-filterbar="plist"><span class="glab">Lens</span><span class="grp">{btn("lens", "all", "All", True)}{"".join(btn("lens", x, LENS_NAME.get(x, x)) for x in lenses)}</span>'
        f'<span class="glab">Priority</span><span class="grp">{btn("prio", "all", "All", True)}{"".join(btn("prio", str(n), str(n)) for n in (1, 2, 3))}</span>'
        f'<input type="search" placeholder="Search patterns" aria-label="Search patterns"><span class="small muted" data-fcount></span></div>'
    )
    rows = "".join(
        f'<a class="row" id="r-{p["id"]}" href="#{p["id"]}" data-row data-lens="{p["lens"]}" data-prio="{p.get("priority", "")}"><span class="id">{p["id"]}</span><span class="body"><span class="ttl">{esc(p["title"])}</span>'
        f'<span class="meta"><span class="tag">{esc(LENS_NAME.get(p["lens"], p["lens"]))}</span><span class="tag">P{p.get("priority", "-")}</span><span class="tag">{esc(str(p.get("effort", "-")))}</span></span></span></a>'
        for p in ps
    )
    dets = "".join(pattern_detail(p) for p in ps)
    return (
        head(
            f"Patterns: {len(ps)} things to copy",
            CONTENT.get(
                "patterns_lead",
                "Each is tied to screens, claims, a version for the reader's product and where a correction goes.",
            ),
        )
        + bar
        + f'<div class="md" data-md><div class="pane tall"><div id="plist" class="list">{rows}</div></div><div class="detail">{dets}</div></div>'
    )


# ---------------------------------------------------------------- collisions
def _want(p: dict) -> str:
    ids = p.get("claims", [])
    note = read_group(p.get("read_note", "")) if p.get("read") else ""
    return f'<li data-read="{int(bool(p.get("read")))}"><p><span class="who">{esc(WHO.get(p["who"], p["who"]))}</span></p><p>{esc(p["text"])}</p>{chip_row(ids, tail=note)}</li>'


def collision_card(n: int, c: dict) -> str:
    inv = "".join(f"<li>{esc(WHO.get(w, w))}</li>" for w in c["involved"])
    pics = "".join(fig(k, None, "mini", "collisions") for k in c["pictures"])
    lv = c["lever"]
    gap_text = lv.get("gap", "")
    gap_text = gap_text.removeprefix("Not visible: ")
    gap = (
        f'<p class="gap"><span class="tag nv">not visible</span> {esc(gap_text)} <a href="gaps.html#gap-{lv["gap_ref"]}">gap</a> {stamp("read")}</p>'
        if lv.get("gap")
        else ""
    )
    lever = (
        f'<div class="lever" data-read="{int(bool(lv.get("read")))}"><p class="lk">Lever</p><p>{esc(lv["text"])}</p>'
        f"{chip_row(lv.get('claims', []), tail=read_group(lv.get('read_note', '')) if lv.get('read') else '')}{gap}</div>"
    )
    q = c["quote"]
    i = q["claim"]
    quote = f'<blockquote class="cq" data-claim="{i}"><p>\u201c{esc(q["text"])}\u201d</p><footer>{stamp(CLAIM_KIND[CLAIMS[i]["origin"]])} {chip(i)}</footer></blockquote>'
    parts = c["left"] + c["right"] + [c["lever"]]
    ids = list(
        dict.fromkeys(
            [x for p in parts for x in p.get("claims", [])]
            + c.get("object_claims", [])
            + [i]
        )
    )
    cnt = collections.Counter(CLAIMS[x]["origin"] for x in ids)
    tp_keys = [o for o in ev.ORIGINS if ev.CFG.claim_kind[o] == "tp"]
    v, t = (
        sum(cnt[o] for o in ev.ORIGINS if o not in tp_keys),
        sum(cnt[o] for o in tp_keys),
    )
    k = sum(1 for p in parts if p.get("read"))
    mix = (
        f'<footer class="cmix" data-vendor="{v}" data-tp="{t}"><span>Rests on</span>{origin_stack({o: cnt[o] for o in ORIGINS}, "Claims by origin", False)}'
        f"<span><b>{v}</b> vendor, <b>{t}</b> third-party claims</span><span>{stamp('read')} the collision itself{f' and {k} part{"s" if k != 1 else ""} marked above' if k else ''}</span></footer>"
    )
    return (
        f'<article class="card collision det" id="coll-{c["id"]}" data-card="{c["id"]}"><header><span class="cid">C{n}</span><h2>{esc(c["title"])}</h2>{stamp("read")}'
        f'<ul class="involved" aria-label="Involved">{inv}</ul><div class="kpics" data-zoomset>{pics}</div></header>'
        f'<p class="klab objl">Where they meet: <b>{esc(c["object"])}</b></p><div class="tug"><div class="camp l"><p class="clab">{esc(c["left_label"])}</p><ul class="wants">{"".join(_want(p) for p in c["left"])}</ul></div>'
        f'<div class="camp r"><p class="clab">{esc(c["right_label"])}</p><ul class="wants">{"".join(_want(p) for p in c["right"])}</ul></div></div>'
        f'<div class="under">{lever}{quote}</div>{mix}</article>'
    )


def page_collisions() -> str:
    d = ev.collisions()
    n = len(d.get("card", []))
    body = "".join(collision_card(i, c) for i, c in enumerate(d.get("card", []), 1))
    rows = "".join(
        f'<a class="row" href="#coll-{c["id"]}" data-row><span class="id">C{i}</span><span class="body"><span class="ttl">{esc(c["title"])}</span>'
        f'<span class="meta">{"".join(f"<span class=tag>{esc(WHO.get(w, w))}</span>" for w in c["involved"])}</span></span></a>'
        for i, c in enumerate(d.get("card", []), 1)
    )
    intro = d.get(
        "intro", "{n} cards where two stakeholders pull on one design object."
    ).replace("{n}", str(n))
    return (
        head(
            CONTENT.get(
                "collisions_title",
                "Collisions: where two wants pull on one design object",
            ),
            esc(intro),
        )
        + f'<div class="md wide" data-md><div class="pane"><div class="list">{rows}</div></div><div class="detail">{body}</div></div>'
    )


# ---------------------------------------------------------------- distribution
def page_distribution() -> str:
    fields = {
        "timeline": [("when", "When"), ("step", "Step")],
        "channel": [("name", "Channel"), ("what", "What it is")],
        "price": [("segment", "Segment"), ("price", "Price")],
        "proof": [("title", "Proof"), ("text", "What it says")],
    }
    sections = "".join(
        _rows(
            CONTENT.get("distribution_sections", {}).get(k, k.title()),
            CONTENT.get(k, []),
            fields[k],
        )
        for k in ("timeline", "channel", "price", "proof")
        if CONTENT.get(k)
    )
    kz = "".join(
        f"<li>{md_inline(t)}</li>" for t in CONTENT.get("kuze_note", {}).get("text", [])
    )
    return (
        head(
            DIST.get("title", "Distribution: channels, partners, pilots, prices"),
            esc(DIST.get("lead", "")),
        )
        + f'<div class="grid2">{sections}</div>'
        + (
            f'<section class="card" style="margin-top:10px"><h2>{esc(DIST.get("kuze_title", "What this means for the reader's product"))} {stamp("read")}</h2><ul>{kz}</ul></section>'
            if kz
            else ""
        )
    )


# ---------------------------------------------------------------- gaps
def bites(gid: str) -> str:
    out = [
        f'<a class="stepref" href="{esc(FLOW[s["flow"]].get("page", s["flow"] + ".html"))}#step-{s["n"]}">{esc(FLOW[s["flow"]]["label"])} {s["n"]}</a>'
        for s in CONTENT.get("step", [])
        if s.get("gap") == gid
    ]
    out += [
        f'<a class="horef" href="map.html#ho-{h["n"]}">{h["n"]}</a>'
        for h in HO["handoff"]
        if h.get("gap") == gid
    ]
    if "collisions" in ENABLED:
        out += [
            f'<a class="pid" href="collisions.html#coll-{c["id"]}">{esc(c["title"][:24])}</a>'
            for c in ev.collisions().get("card", [])
            if c["lever"].get("gap_ref") == gid
        ]
    return " ".join(out)


def page_gaps() -> str:
    kinds = GAP_KIND or {
        "credentials": "Needs credentials or vendor contact",
        "evidence": "Evidence we do not have",
        "tool": "Tool or budget limit",
        "hypothesis": "Hypothesis (grade C)",
    }
    body = ""
    for kind, label in kinds.items():
        cards = ""
        for g in [x for x in CONTENT.get("gap", []) if x["kind"] == kind]:
            pics = "".join(fig(k, None, "mini", "gaps") for k in g.get("pictures", []))
            cards += (
                f'<article class="card gapcard" id="gap-{g["id"]}"><div><b>{esc(g["title"])}</b><p style="margin:2px 0 0">{esc(g["why"])}</p>{chip_row(g.get("claims", []))}'
                f'<p style="margin:3px 0 0"><b>Would unlock it:</b> {esc(g["unlock"])}</p><div class="dlinks">{stage_tag(g.get("stage", OFF))}{bites(g["id"])}</div></div>'
                f'<div class="thumbs" data-zoomset>{pics}</div></article>'
            )
        body += f'<section style="margin-bottom:8px"><h2>{esc(label)} {stamp("read")}</h2><div class="gapgrid">{cards}</div></section>'
    return (
        head(
            CONTENT.get("gaps_title", "Gaps: what we could not get, and why"),
            esc(
                CONTENT.get(
                    "gaps_lead",
                    "Nothing here is filled with a guess. Each links to the steps, hand-offs and collision cards it limits.",
                )
            ),
        )
        + f'<div id="top">{body}</div>'
    )


# ---------------------------------------------------------------- evidence (last: lists exactly the claims every page cited)
def page_evidence(cited_by: dict) -> str:
    ids = sorted(USED, key=lambda i: (ORIGINS.index(CLAIMS[i]["origin"]), i))
    items = ""
    for i in ids:
        c = CLAIMS[i]
        o = c["origin"]
        pages = " ".join(
            f'<a href="{p}">{p[:-5]}</a>' for p in sorted(cited_by.get(i, []))
        )
        code = f"<span>{esc(c['open_code'])}</span>" if c.get("open_code") else ""
        items += (
            f'<li id="ev-{i}" class="ev {o}" data-origin="{o}"><div class="evh">{stamp(CLAIM_KIND[o])}{chip(i)}<span class="small muted">{esc(ev.LABEL[o])} \u00b7 {esc(str(c["stage"]))}</span>{code}</div>'
            f'<blockquote>\u201c{esc(" ".join(c["quote"].split()))}\u201d</blockquote><div class="by"><a href="{esc(c["source_url"])}" target="_blank" rel="noopener">{esc(c["source_url"])}</a> \u00b7 cited on {pages}</div></li>'
        )
    cnt = collections.Counter(CLAIMS[i]["origin"] for i in ids)
    ob = "".join(
        f'<button class="fb" type="button" data-ev-origin="{o}" aria-pressed="false">{esc(ev.LABEL[o])} {cnt[o]}</button>'
        for o in ORIGINS
        if cnt[o]
    )
    return (
        head(
            CONTENT.get("evidence_title", "Evidence: every claim the pages cite"),
            f"{fmt(len(ids))} of {fmt(TOTAL['claims_all'])} claims, each with its verbatim quote and source.",
        )
        + f'<div class="filters"><input type="search" id="evq" placeholder="Search quotes" aria-label="Search quotes"><span class="grp"><button class="fb" type="button" data-ev-origin="all" aria-pressed="true">All</button>{ob}</span><span class="small muted" id="evcount"></span></div>'
        f'<div class="pane tall"><ol class="evl" id="evlist">{items}</ol></div>'
    )


# ---------------------------------------------------------------- gallery (after the others: every picture they drew, every tour page and every pick)
def page_gallery() -> str:
    groups = collections.OrderedDict()
    demos = ev.tour_demos()
    picks = [p["key"] for p in ev.picks()]
    keys = set(FIG_KEYS) | {
        k
        for k, p in PICS.items()
        if p["origin"] in ("tour", "web", "page") or k in picks
    }
    for k in sorted(keys, key=lambda k: (PICS[k]["origin"], k)):
        p = PICS[k]
        if k in picks:
            g = "Picked moments from the videos"
        elif p["origin"] == "tour":
            g = f"Tour: {demos.get(p.get('demo', ''), {}).get('title', p.get('demo', 'tour'))}"
        elif p["origin"] == "web":
            g = "Pictures on the vendor's website (drawings, not live sessions)"
        elif p["origin"] in ("page", "tp") and k.startswith("onb-"):
            g = "Pages of the first-run path"
        else:
            g = "Frames used on the pages"
        groups.setdefault(g, []).append(k)
    order = sorted(groups, key=lambda g: (not g.startswith("Picked"), g))
    body = ""
    for g in order:
        body += f'<details open><summary>{esc(g)} <span class="small muted">({len(groups[g])})</span></summary><div class="figs" data-zoomset>{"".join(fig(k, None, "mini", "gallery") for k in groups[g])}</div></details>'
    fb = lambda key, val, text, on=False: (
        f'<button class="fb" type="button" data-gkey="{key}" data-g="{val}" aria-pressed="{str(on).lower()}">{esc(text)}</button>'
    )
    flt = (
        f'<div class="filters"><span class="glab">Stamp</span><span class="grp">{fb("origin", "all", "All", True)}'
        + "".join(
            fb("origin", o, f"{KINDS[ev.CFG.picture_kind[o]][0]}: {o}")
            for o in ev.CFG.picture_kind
        )
        + f'</span><span class="grp">{fb("pick", "all", "Everything", True)}{fb("pick", "yes", "Picked moments only")}</span><span class="small muted" id="gcount"></span></div>'
    )
    return (
        head(
            CONTENT.get("gallery_title", "Gallery: every picture the pages draw"),
            "Click a picture to enlarge it with its source. A picked moment shows what a model judged the frame to be, its deep link and its caveats.",
        )
        + flt
        + f'<div class="pane tall gal" id="gallery">{body}</div>'
    )


# ---------------------------------------------------------------- method
def page_method() -> str:
    t, g, mo = TOTAL, D.get("gates", {}), D["moments"]
    pipeline = METHOD.get("pipeline") or [
        (
            "Pages read",
            f"{t['pages']['read']} vendor pages, {t['pages']['third_party']} third-party pages",
        ),
        (
            "Videos transcribed",
            f"{t['videos']['video']} vendor, {t['videos']['tp']} third-party",
        ),
        ("Claims", f"{fmt(t['claims_all'])} in all, by origin on the Evidence page"),
        ("Patterns", f"{t['patterns']} in out/replicate/patterns.jsonl"),
        ("Design decisions", f"{t['decisions']}, each checked against its picture"),
    ]
    rows_ = [
        (r["what"], r["value"]) if isinstance(r, dict) else tuple(r) for r in pipeline
    ]
    ctx = {
        "claims_all": fmt(t["claims_all"]),
        "claims_site": fmt(t["claims"].get("site", 0)),
        "claims_tour": fmt(t["claims"].get("tour", 0)),
        "claims_video": fmt(t["claims"].get("video", 0)),
        "claims_tp": fmt(
            sum(
                t["claims"].get(o, 0)
                for o in ev.ORIGINS
                if ev.CFG.claim_kind[o] == "tp"
            )
        ),
        "pages_read": t["pages"]["read"],
        "pages_tp": t["pages"]["third_party"],
        "videos_video": t["videos"]["video"],
        "videos_tp": t["videos"]["tp"],
        "tours": t["tours"]["demos"],
        "tour_steps": t["tours"]["steps"],
        "tour_clicks": t["tours"]["clicks"],
        "blocks": len(D["blocks"]),
        "on_axis": fmt(sum(t["on_axis"].values())),
        "patterns": t["patterns"],
        "decisions": t["decisions"],
    }
    steps = "".join(
        f"<tr><th scope=row>{esc(a)}</th><td>{esc(str(b).format(**ctx)) if '{' in str(b) else esc(b)}</td></tr>"
        for a, b in rows_
    )
    funnel = [
        ("videos", mo["videos"], "videos cut into clips"),
        ("clips", mo["clips"], "clips, each judged against the moments bank"),
        ("picks", mo["picks"], "best clips by step"),
        ("frames", mo["frames_judged"], "frames, judged inside the picked clips"),
        ("best", mo["picks"], "best frames shown as picked moments"),
    ]
    fl = "".join(
        f'<li data-stage="{s}" data-n="{n}"><b>{fmt(n)}</b> {esc(txt)}</li>'
        for s, n, txt in funnel
    )
    calls = {
        "clips": D["moments_cost"]["clips"]["calls"],
        "frames": D["moments_cost"]["frames"]["calls"]
        + D["moments_cost"]["frames_3p"]["calls"],
        "images": D["moments_cost"]["images"]["calls"]
        + D["moments_cost"]["screens"]["calls"],
    }
    cost_rows = "".join(
        f'<tr data-stage="{k}" data-calls="{v}"><th scope=row>{esc(n)}</th><td class="n">{fmt(v)}</td></tr>'
        for k, n, v in (
            ("clips", "Clip pass", calls["clips"]),
            ("frames", "Frame passes", calls["frames"]),
            ("images", "Image and screen classification", calls["images"]),
        )
    )
    total = sum(v["cost"] for v in D["moments_cost"].values())
    usage = "".join(
        f'<tr><td>{esc(u["stage"])}</td><td class="mono">{esc(u["provider"])}</td><td class="n">{u["calls"]}</td><td class="n">${u["cost"]:.2f}</td></tr>'
        for u in D["usage"]
    )
    q = D["quotes"]
    tn = "".join(
        f'<li id="tp-{r["id"]}"><b>{esc(r["title"])}</b> {stamp("tp")}<br>{esc(r["text"])}{chip_row(r.get("claims", []))}</li>'
        for r in CONTENT.get("tp_note", [])
    )
    mece = g.get("mece", {})
    grounded = g.get("grounded_quotes", {})
    lineage = g.get("lineage_grounded", {})
    return (
        head(
            METHOD.get("title", "Method: how this site was built"),
            esc(
                METHOD.get(
                    "lead",
                    "Built from public pages, public demos, recorded videos and third-party documents.",
                )
            ),
        )
        + f'<div class="grid2"><section class="card"><h2>{esc(METHOD.get("stamps_title", "The four stamps, defined once"))}</h2>{stamp_legend()}<h3 style="margin-top:8px">Where each is used</h3><ul class="small">{"".join(f"<li>{stamp(k)} {esc(WHERE[k])}</li>" for k in KINDS)}</ul>'
        + (
            f'<p class="small muted">{esc(METHOD["stamp_note"])}</p>'
            if METHOD.get("stamp_note")
            else ""
        )
        + "</section>"
        f'<section class="card"><h2>What was captured</h2><table class="t"><tbody>{steps}</tbody></table></section>'
        f'<section class="card"><h2>Gates</h2><ul class="small">'
        + (
            f"<li>MECE: <b>{'pass' if mece.get('ok') else 'fail'}</b>, largest block {mece.get('max_share', 0):.1%}, smallest {mece.get('min_count', 0)} claims, {fmt(mece.get('off_axis', 0))} site claims off the axis.</li>"
            if mece
            else "<li>MECE: not run for this build.</li>"
        )
        + (
            f"<li>Quotes grounded in their source files: {fmt(grounded.get('total_checked', 0) - grounded.get('total_ungrounded', 0))} of {fmt(grounded.get('total_checked', 0))} ({fmt(sum(v['checked'] for v in q.values()))} re-checked in this build, {sum(v['ungrounded'] for v in q.values())} ungrounded).</li>"
            if grounded
            else f"<li>Quotes re-checked against their source files in this build: {fmt(sum(v['checked'] for v in q.values()))}, {sum(v['ungrounded'] for v in q.values())} ungrounded.</li>"
        )
        + (
            f"<li>Lineage: {lineage.get('sources', 0)} sources, {lineage.get('edges', 0)} edges, {lineage.get('failures', 0)} failures.</li>"
            if lineage
            else ""
        )
        + f'</ul><h3>Site checks</h3><p class="small">{esc(METHOD.get("checks_note", "The check reads every page back: claim ids, a correct stamp on every figure, chip group, row and card, collision quotes verbatim, the map (numbers, panel entries, both ends), the decisions (screen, claim and lens-term ids), links, images and the counts on this page. The self-test breaks a copy of the site one way at a time and requires the check to fail each time."))}</p></section>'
        f'<section class="card"><h2>Moments funnel</h2><ul class="small" style="list-style:none;padding:0">{fl}</ul><p class="small muted">{esc(METHOD.get("moments_note", "Labels are a model's judgement, not the vendor's; every picked frame keeps its deep link and its caveats."))}</p>'
        f'<table class="t small-table"><thead><tr><th>Pass</th><th class="n">Calls</th></tr></thead><tbody>{cost_rows}</tbody></table><p class="small">Moments cost <b data-cost="{total:.4f}">${total:.2f}</b> in all.</p></section>'
        f'<section class="card"><h2>Spend by stage</h2><div class="pane tall" style="max-height:260px"><table class="t small-table"><thead><tr><th>Stage</th><th>Provider</th><th class="n">Calls</th><th class="n">Cost</th></tr></thead><tbody>{usage}</tbody></table></div>'
        f'<p class="small muted">{esc(METHOD.get("spend_note", "From evidence/*/usage.json."))}</p></section>'
        + (
            f'<section class="card"><h2>{esc(METHOD.get("tp_title", "The third-party material"))}</h2><ul class="small">{tn}</ul></section>'
            if tn
            else ""
        )
        + f'</div><section class="card" style="margin-top:10px"><h2>Caveats {stamp("read")}</h2><ul class="small">{"".join(f"<li>{esc(c)}</li>" for c in METHOD.get("caveats", []))}</ul></section>'
    )


# ---------------------------------------------------------------- mobile (optional: [[mobile.section]])
def page_mobile() -> str:
    secs = CONTENT.get("mobile", {}).get("section", [])
    body = ""
    for i, s in enumerate(secs):
        figs = "".join(fig(k, None, "mini", "mobile") for k in s.get("pictures", []))
        body += (
            f'<details class="card" id="m-{i}"{" open" if i == 0 else ""}><summary><b>{esc(s["title"])}</b> {chip_groups_note(s.get("claims", []))}</summary>'
            f'<div class="mbody"><p>{md_inline(s.get("text", ""))}</p>{chip_row(s.get("claims", []))}<div class="thumbs" data-zoomset>{figs}</div></div></details>'
        )
    lead = CONTENT.get("mobile", {}).get("lead", "")
    return (
        head(CONTENT.get("mobile", {}).get("title", "On phones"), esc(lead))
        + f'<div class="mob">{body}</div>'
    )


def chip_groups_note(ids: list[str]) -> str:
    return f'<span class="small muted">{len(ids)} claims</span>' if ids else ""

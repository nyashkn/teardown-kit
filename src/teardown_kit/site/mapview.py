"""The interaction map page: an SVG of who hands what to whom (people in columns, systems in one column), numbered hand-offs, and a panel entry per number.
The geometry is scripts/artifact_assets/map.toml; the entries are read from the same file, so the drawing and the panel cannot disagree (check_artifact.py checks it again from the HTML).
Borrowed from the dealer-system prototype's Map tab: zones, 190 x 62 nodes, rounded orthogonal legs, kind colours, dashed for not visible, dotted for who uses a system.
"""

import collections
from itertools import pairwise

from . import evidence as ev
from .base import esc
from .evidence import CL_RE
from .pages import (
    DEC,
    FLOW,
    dec_links,
    gap_line,
    head,
    pat_links,
    stage_tag,
)
from .render import chip_row, fig, md_inline, read_group
from .stamp import stamp

M = ev.handoffs()
NODES = {n["id"]: n for n in M["node"]}
KIND = M.get("kinds") or {
    "P": "Product",
    "M": "Money",
    "I": "Information",
    "T": "Trust or introduction",
    "X": "Competition or friction",
}
SCREEN = M.get("screens") or {
    "live": "on a screen",
    "drawing": "on a website drawing only",
    "text": "text only (no screen expected)",
    "none": "not visible",
}
W = {"person": 170, "system": 190}
H = {"person": 54, "system": 44}


def box(n):
    return n["x"], n["y"], n.get("w", W[n["kind"]]), n.get("h", H[n["kind"]])


def port(spec):
    nid, _, rest = spec.partition(".")
    side, _, frac = rest.partition("@")
    f = float(frac) if frac else 0.5
    x, y, w, h = box(NODES[nid])
    return {
        "l": (x, y + h * f),
        "r": (x + w, y + h * f),
        "t": (x + w * f, y),
        "b": (x + w * f, y + h),
    }[side], side


def route(leg):
    (ax, ay), sa = port(leg["a"])
    (bx, by), sb = port(leg["b"])
    pts = [(ax, ay)]
    via = leg.get("via")
    if leg.get("pts"):
        pts += [tuple(p) for p in leg["pts"]]
    elif sa in "lr" and sb in "lr":
        if sa == sb:
            vx = (
                via
                if via is not None
                else (max(ax, bx) + 16 if sa == "r" else min(ax, bx) - 16)
            )
            pts += [(vx, ay), (vx, by)]
        elif abs(ay - by) > 0.5:
            vx = via if via is not None else (ax + bx) / 2
            pts += [(vx, ay), (vx, by)]
    elif sa in "tb" and sb in "tb":
        if sa == sb:
            vy = (
                via
                if via is not None
                else (max(ay, by) + 16 if sa == "b" else min(ay, by) - 16)
            )
            pts += [(ax, vy), (bx, vy)]
        elif abs(ax - bx) > 0.5:
            vy = via if via is not None else (ay + by) / 2
            pts += [(ax, vy), (bx, vy)]
    else:
        pts += [(bx, ay)] if sa in "lr" else [(ax, by)]
    pts.append((bx, by))
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - out[-1][0]) > 0.01 or abs(p[1] - out[-1][1]) > 0.01:
            out.append(p)
    return out


def d_of(pts, r=7.0):
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1, l2 = (
            max(abs(x1 - x0) + abs(y1 - y0), 0.01),
            max(abs(x2 - x1) + abs(y2 - y1), 0.01),
        )
        rr = min(r, l1 / 2, l2 / 2)
        sx, sy = x1 - (x1 - x0) / l1 * rr, y1 - (y1 - y0) / l1 * rr
        ex, ey = x1 + (x2 - x1) / l2 * rr, y1 + (y2 - y1) / l2 * rr
        d += f" L{sx:.1f} {sy:.1f} Q{x1:.1f} {y1:.1f} {ex:.1f} {ey:.1f}"
    return d + f" L{pts[-1][0]:.1f} {pts[-1][1]:.1f}"


def badge_at(pts, h):
    if h.get("badge"):
        return tuple(h["badge"])
    segs = sorted(
        ((abs(b[0] - a[0]) + abs(b[1] - a[1]), a, b) for a, b in pairwise(pts)),
        key=lambda s: -s[0],
    )
    _, a, b = segs[0]
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def svg():
    w = max(z["x"] + z["w"] for z in M["zone"]) + 2
    h = max(z["y"] + z["h"] for z in M["zone"]) + 8
    out = [
        f'<svg class="map-svg" id="mapsvg" viewBox="0 0 {w} {h}" role="group" aria-label="Map of the people and systems with the {len(M["handoff"])} numbered hand-offs between them"><defs>'
    ]
    for k in KIND:
        out.append(
            f'<marker id="map-a-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="9" orient="auto"><path class="map-mk k{k}" d="M0 0L10 5L0 10z"/></marker>'
        )
    out.append("</defs>")
    for z in M["zone"]:
        out.append(
            f'<g class="map-z {z["id"]}"><rect x="{z["x"]}" y="{z["y"]}" width="{z["w"]}" height="{z["h"]}"/><text class="map-zl" x="{z["x"] + 10}" y="{z["y"] + 15}">{esc(z["label"])}</text></g>'
        )
    for n in M["node"]:
        for u in n.get("users", []):
            (ax, ay), _ = port(f"{n['id']}.l@0.5")
            ux, uy, uw, uh = box(NODES[u])
            out.append(
                f'<path class="map-cn" d="M{ax:.1f} {ay + 6:.1f}L{ux + uw:.1f} {uy + uh * 0.6:.1f}" data-user="{u}" data-sys="{n["id"]}"/>'
            )
    legs = []
    for hd in M["handoff"]:
        for i, lg in enumerate(hd["legs"]):
            legs.append((hd, lg, route(lg), i))
    for hd, lg, pts, i in legs:
        out.append(f'<path class="map-hit" data-e="{hd["n"]}" d="{d_of(pts)}"/>')
    for hd, lg, pts, i in legs:
        dash = hd["screen"] == "none"
        out.append(
            f'<path class="map-ln k{hd["kind"]}{" dsh" if dash else ""}" data-e="{hd["n"]}" d="{d_of(pts)}" marker-end="url(#map-a-{hd["kind"]})"/>'
        )
    for n in M["node"]:
        x, y, w_, h_ = box(n)
        if n["kind"] == "system":
            out.append(
                f'<g class="map-sy" data-node="{n["id"]}"><title>{esc(n["name"])}: {esc(n["sub"])}</title><rect class="map-nb" x="{x}" y="{y}" width="{w_}" height="{h_}"/>'
                f'<text class="map-nn" x="{x + 8}" y="{y + 18}">{esc(n["name"])}</text><text class="map-nr" x="{x + 8}" y="{y + 33}">{esc(n["sub"])}</text></g>'
            )
        else:
            out.append(
                f'<g class="map-nd" data-node="{n["id"]}"><rect class="map-nb" x="{x}" y="{y}" width="{w_}" height="{h_}"/><rect class="map-mg {n["side"]}" x="{x + 8}" y="{y + 12}" width="30" height="30"/>'
                f'<text class="map-mt" x="{x + 23}" y="{y + 31}">{esc(n["mark"])}</text><text class="map-nn" x="{x + 46}" y="{y + 24}">{esc(n["name"])}</text><text class="map-nr" x="{x + 46}" y="{y + 40}">{esc(n["sub"])}</text></g>'
            )
    seen = set()
    for hd, lg, pts, i in legs:
        n = hd["n"]
        if n in seen:
            continue
        seen.add(n)
        bx, by = badge_at(pts, hd)
        k = hd["kind"]
        name = f"Hand-off {n}: {hd['title']} ({KIND[k]}, {SCREEN[hd['screen']]})"
        out.append(
            f'<a class="map-bg k{k}" data-e="{n}" data-dash="{int(hd["screen"] == "none")}" href="#ho-{n}" role="button" aria-label="{esc(name)}" aria-pressed="false"><title>{esc(name)}</title>'
            f'<circle class="map-ring" cx="{bx:.1f}" cy="{by:.1f}" r="14"/><circle class="map-bd" cx="{bx:.1f}" cy="{by:.1f}" r="10.5"/><text class="map-bn" x="{bx:.1f}" y="{by + 4:.1f}">{n}</text>'
            f'<circle class="map-kb" cx="{bx + 9:.1f}" cy="{by - 9:.1f}" r="5.2"/><text class="map-bk" x="{bx + 9:.1f}" y="{by - 6.4:.1f}">{k}</text></a>'
        )
    out.append("</svg>")
    return "".join(out)


def legend():
    line = lambda cls: f'<span class="lk-line {cls}"></span>'
    kinds = "".join(
        f'<span class="k{k}">{line("k" + k)}<b>{k}</b> {esc(v)}</span>'
        for k, v in KIND.items()
    )
    return (
        f'<div class="maplegend" role="group" aria-label="Legend">{kinds}<span class="kI">{line("kI dsh")}Dashed: a product hand-off no screen shows</span>'
        f"<span>{line('dot')}Dotted: who uses that system</span><span>Numbered circle: a hand-off (open its panel); letter = kind; hollow = not visible</span></div>"
    )


def entry(h):
    n, k = h["n"], h["kind"]
    a, b = NODES[h["from"]], NODES[h["to"]]
    claims = list(
        dict.fromkeys(
            CL_RE.findall(" ".join(h[x] for x in ("passes", "travels", "hurts")))
            + h.get("claims", [])
        )
    )
    steps = " ".join(
        f'<a class="stepref" href="{s.split(":")[0]}.html#step-{s.split(":")[1]}">{FLOW[s.split(":")[0]]["label"]} {s.split(":")[1]}</a>'
        for s in h.get("steps", [])
    )
    decs = [d["id"] for d in DEC if n in d["handoffs"]]
    figs = "".join(fig(p, None, "mini", "map") for p in h.get("screens", []))
    where = SCREEN[h["screen"]]
    nv = ""
    if h["screen"] == "none":
        nv = f'<p class="gap">{gap_line(h["gap"], "not visible")}</p>'
    elif h.get("read"):
        nv = f'<p class="gap">{gap_line(h["gap"], "gap")}</p>'
    read = (
        f'<p class="holine">{read_group(h["read_note"])}</p>' if h.get("read") else ""
    )
    stages = " ".join(stage_tag(s) for s in h.get("stages", []))
    dec_html = (
        dec_links(decs, 12).replace('<span class="small muted">Decisions</span>', "")
        if decs
        else ""
    )
    return (
        f'<article class="ho card k{k}" id="ho-{n}" data-kind="{k}" data-screen="{h["screen"]}" data-read="{int(bool(h.get("read")))}"><h2><span class="nb{" dsh" if h["screen"] == "none" else ""}">{n}</span>{esc(h["title"])}</h2>'
        f'<p class="holine"><span class="tag">{k} {esc(KIND[k])}</span> <span class="tag{" nv" if h["screen"] == "none" else ""}">{esc(where)}</span> <b>{esc(a["name"])}</b> \u2192 <b>{esc(b["name"])}</b></p>{read}'
        f'<dl class="kv"><dt>What passes</dt><dd>{md_inline(h["passes"])}</dd><dt>How it travels today</dt><dd>{md_inline(h["travels"])}</dd><dt>What hurts</dt><dd>{md_inline(h["hurts"])}</dd></dl>{nv}'
        f'<dl class="kv"><dt>Stage</dt><dd>{stages}</dd><dt>Journeys</dt><dd>{steps}</dd><dt>Patterns</dt><dd>{pat_links(h.get("patterns", []))}</dd><dt>Decisions</dt><dd>{dec_html}</dd><dt>Evidence</dt><dd>{chip_row(claims)}</dd></dl>'
        f'<div class="figs" style="--w:150px" data-zoomset>{figs}</div></article>'
    )


def page_map():
    hos = M["handoff"]
    cnt = collections.Counter(h["screen"] for h in hos)
    n_read = sum(1 for h in hos if h.get("read"))
    people = sum(1 for n in M["node"] if n["kind"] == "person")
    systems = sum(1 for n in M["node"] if n["kind"] == "system")
    strip = "".join(
        f'<a href="#ho-{h["n"]}" data-e="{h["n"]}" class="k{h["kind"]}{" dsh" if h["screen"] == "none" else ""}" aria-label="Hand-off {h["n"]}: {esc(h["title"])}">{h["n"]}</a>'
        for h in hos
    )
    entries = "".join(entry(h) for h in hos)
    sub = (
        f"{len(hos)} hand-offs between {people} people and {systems} systems: {cnt['live']} shown on a screen, {cnt['drawing']} on a website drawing only, {cnt['text']} text only, "
        f"{cnt['none']} not visible (dashed); {n_read} rest partly on our reading ({stamp('read')}). Pick a number."
    )
    return (
        head(M.get("title", "Interaction map: who hands what to whom"), sub)
        + f'<div class="mapwrap"><div>{legend()}<div class="mapscroll">{svg()}</div></div><aside class="hopanel card" id="hopanel" aria-label="Hand-off detail"><div class="hostrip" role="group" aria-label="Choose a hand-off">{strip}</div>{entries}</aside></div>'
    )

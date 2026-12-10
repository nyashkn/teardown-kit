"""The Design decisions page: a filterable list of the micro-level choices on the screens, and for the selected one the screen with its marked
region (a CSS box over the picture), the region zoomed, what it communicates, why it likely works, the lens term it matches, the actor, patterns,
stage and map hand-offs, and a version for the reader's product. Rows come from `<site>/decisions.toml`; a crop is CSS only (the same shrunk
picture as a background), so no crop files exist to drift.
"""

from . import decisions as dc
from . import evidence as ev
from .base import esc, img_size
from .pages import head, ho_links, pat_links, stage_tag
from .render import (
    FIG_KEYS,
    PICS,
    SITE,
    chip_row,
    meta_caption,
    plain,
    read_group,
    src_label,
    thumb,
)
from .stamp import PICTURE_KIND, stamp

ROWS = dc.rows()
SUBJECT = ev.content()["site"]
FW, FH = 112, 62


def crop_style(rel, w, h, box):
    """Inline style that shows `box` (percent x, y, w, h of the picture) inside a FW x FH frame, the whole region visible."""
    bx, by, bw, bh = box
    cw, ch = bw / 100 * w, bh / 100 * h
    s = min(FW / cw, FH / ch)
    ox, oy = (
        -bx / 100 * w * s + (FW - cw * s) / 2,
        -by / 100 * h * s + (FH - ch * s) / 2,
    )
    return f"background-image:url({rel});background-size:{w * s:.1f}px {h * s:.1f}px;background-position:{ox:.1f}px {oy:.1f}px"


def zoom_style(rel, w, h, box):
    bx, by, bw, bh = box
    px = bx / (100 - bw) * 100 if bw < 100 else 0
    py = by / (100 - bh) * 100 if bh < 100 else 0
    return f"--arn:{(bw * w) / (bh * h):.3f};background-image:url({rel});background-size:{10000 / bw:.2f}% auto;background-position:{px:.2f}% {py:.2f}%"


def ctx_figure(r):
    key = r["pic_key"]
    pic = PICS[key]
    o = pic["origin"]
    rel = thumb(key)
    w, h = img_size(SITE / rel)
    FIG_KEYS.add(key)
    box = r["box"]
    bx = f' data-box="{box[0]},{box[1]},{box[2]},{box[3]}"' if box else ""
    ov = (
        f'<span class="bx" style="left:{box[0]}%;top:{box[1]}%;width:{box[2]}%;height:{box[3]}%"></span>'
        if box
        else ""
    )
    cap = meta_caption(pic)
    why = (
        ""
        if box
        else " This decision is seen only in UI text on the picture, so no region is marked."
    )
    return (
        f'<figure class="shot {o}" data-origin="{o}" data-file="{key}" data-src="{esc(pic["url"])}" data-srcl="{esc(src_label(pic))}" data-zcap="{r["id"]} {esc(r["title"])}" data-zwhy="{esc("The red box marks the region." if box else why.strip())}"{bx}>'
        f'{stamp(PICTURE_KIND[o])}<button class="ctx" type="button"><img src="{rel}" alt="{esc(plain(cap)[:100])}" width="{w}" height="{h}" loading="lazy" decoding="async">{ov}</button>'
        f'<figcaption><span class="cap">{esc(cap)}</span></figcaption></figure>'
    )


def row(r):
    key = r["pic_key"]
    rel = thumb(key)
    w, h = img_size(SITE / rel)
    cropbox = (
        f'<span class="crop" style="{crop_style(rel, w, h, r["box"])}" role="img" aria-label="Marked region of {esc(key)}"></span>'
        if r["box"]
        else '<span class="crop" style="display:grid;place-items:center;font:700 16px var(--serif)" aria-hidden="true">Aa</span>'
    )
    tags = (
        f'<span class="tag">{esc(dc.lenses().get(r["lens"], r["lens"]))}</span><span class="tag">{esc(dc.ACTORS[r["actor"]])}</span><span class="tag">{esc(dc.SCREENS[r["screen"]])}</span>'
        f'<span class="tag">{esc(dc.ELEMENTS[r["element"]])}</span>'
        + (
            '<span class="tag nv">UI text only</span>'
            if r["seen"] == "ui-string"
            else ""
        )
    )
    return (
        f'<a class="row" href="#{r["id"]}" data-row data-lens="{r["lens"]}" data-actor="{r["actor"]}" data-screen="{r["screen"]}" data-element="{r["element"]}">{cropbox}'
        f'<span class="body"><span class="ttl"><span class="id">{r["id"]}</span> {esc(r["title"])}</span><span class="meta">{tags}</span></span></a>'
    )


def detail(r):
    t = r["term"]
    term = (
        f"<code>{t['lens']}:{t['id']}</code> <b>{esc(t['name'])}</b>: {esc(t['definition'])}"
        if t
        else f'<span class="tag">new term</span> <b>{esc(r["term_new"]["name"])}</b>: {esc(r["term_new"]["definition"])}'
    )
    key = r["pic_key"]
    rel = thumb(key)
    w, h = img_size(SITE / rel)
    zoomed = (
        f'<p class="eyebrow">The marked region</p><div class="zoomed" style="{zoom_style(rel, w, h, r["box"])}" role="img" aria-label="Marked region zoomed"></div>'
        if r["box"]
        else '<p class="eyebrow">Seen in UI text only</p><p class="small">The choice is stated in the words of the picture or a claim, not drawn as a region, so nothing is marked.</p>'
    )
    why = esc(r["why"]) + (
        chip_row(r["why_claims"]) if r["why_claims"] else f" {read_group()}"
    )
    what = esc(r["what"]) + chip_row(r["claims"])
    dd = lambda k, v: f"<dt>{k}</dt><dd>{v}</dd>" if v else ""
    return (
        f'<article class="det card" id="{r["id"]}" data-lens="{r["lens"]}" data-actor="{r["actor"]}" data-screen="{r["screen"]}" data-seen="{r["seen"]}" data-term="{(t["lens"] + ":" + t["id"]) if t else "new"}">'
        f'<h2>{r["id"]} {esc(r["title"])}</h2><div class="twin" data-zoomset>{ctx_figure(r)}<div>{zoomed}</div></div>'
        f'<dl class="kv">{dd("Element", esc(dc.ELEMENTS[r["element"]]) + " " + "".join(f"<span class=tag>{esc(x)}</span> " for x in (dc.lenses().get(r["lens"], r["lens"]), dc.ACTORS[r["actor"]], dc.SCREENS[r["screen"]])))}'
        f'{dd("What it communicates", what)}<dt>Why it likely works</dt><dd data-basis="{r["why_basis"]}">{why}</dd>{dd("Lens term", term)}'
        f"{dd('Stage, patterns, hand-offs', stage_tag(r['stage']) + ' ' + pat_links(r['patterns']) + ' ' + ho_links(r['handoffs']))}"
        f"<dt>{SUBJECT.get('owner', 'Our')} version</dt><dd>{esc(r['kuze'])} {stamp('read')}</dd>{dd('Note', esc(r['note']))}</dl></article>"
    )


def page_decisions():
    n = len(ROWS)
    res = sum(1 for r in ROWS if r["screen"] in dc.RESULT_SCREENS)
    btn = lambda k, v, t, on=False: (
        f'<button class="fb" type="button" data-fkey="{k}" data-fval="{v}" aria-pressed="{str(on).lower()}">{esc(t)}</button>'
    )
    bar = (
        f'<div class="filters" data-filterbar="dlist"><span class="glab">Lens</span><span class="grp">{btn("lens", "all", "All", True)}{"".join(btn("lens", k, v) for k, v in dc.lenses().items())}</span>'
        f'<span class="glab">Actor</span><span class="grp">{btn("actor", "all", "All", True)}{"".join(btn("actor", k, v) for k, v in dc.ACTORS.items())}</span>'
        f'<span class="glab">Screen</span><span class="grp">{btn("screen", "all", "All", True)}{"".join(btn("screen", k, v) for k, v in dc.SCREENS.items())}</span>'
        f'<input type="search" placeholder="Search decisions" aria-label="Search decisions"><span class="small muted" data-fcount></span></div>'
    )
    sub = (
        f"{n} micro-decisions read off pictures the evidence already holds; {res} ({res / n:.0%}) are on feedback or result screens. Each names an element, marks its region, says what it communicates and why it likely works "
        f"({stamp('read')} unless a claim states the reason), the lens term it matches from the kit's lenses, and a version for the reader's product."
    )
    rows = "".join(row(r) for r in ROWS)
    dets = "".join(detail(r) for r in ROWS)
    return (
        head("Design decisions: the small choices on the screens", sub)
        + bar
        + f'<div class="md" data-md><div class="pane tall"><div id="dlist" class="list">{rows}</div></div><div class="detail">{dets}</div></div>'
    )

"""HTML helpers: inline markup for the content files, claim chips and chip groups, figures with shrunk images, small bars.

Every claim id is checked against the evidence when a chip is made; every picture and every chip group carries an evidence stamp.
Inline markup in content text: [c:<claim id>] a claim chip, [#N] a map hand-off, [P05] a pattern, [s:flow:N] a journey step,
[OUR READ] the stamp, **bold**, `code`.
"""

from __future__ import annotations

import html
import re
import shutil
import struct
import subprocess
from pathlib import Path

from . import evidence as ev
from .stamp import CLAIM_KIND, PICTURE_KIND, stamp

SITE = ev.SITE_OUT
IMG = SITE / "img"
THUMBS = SITE.parent / ".site-thumbs"
CODE = chr(96)
USED: set[str] = (
    set()
)  # claim ids cited on any page: the evidence page lists exactly these
USED_PICKS: dict[
    str, str
] = {}  # pick id -> its zoom text, for every pick drawn on a page
FIG_KEYS: set[str] = set()  # picture keys drawn by fig() or pick_fig() on any page
CLAIMS = ev.claims()
PICS = ev.pictures()
PICK = ev.pick_by_key()
BLOCKS = ev.blocks()
BNAME = {b["id"]: b["name"] for b in BLOCKS}
BNUM = {b["id"]: f"{i + 1:02d}" for i, b in enumerate(BLOCKS)}
CONTENT = ev.content()
ML = CONTENT["moment_label"]
ORIGIN_NOTE = {
    **{o: f"{o} picture" for o in ev.CFG.picture_kind},
    **ev.CFG.toml.get("stamp", {}).get("note", {}),
}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def fmt(n) -> str:
    return f"{n:,}"


def words(s: str) -> int:
    return len(re.sub(r"<[^>]+>", " ", s).split())


def pl(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# ---------------------------------------------------------------- claim chips
def short(i: str) -> str:
    head, _, n = i.rpartition("-")
    return head[:4] + "-" + n if head else i


def _chip_style(origin: str) -> tuple[str, str]:
    o = next(x for x in ev.CFG.origins if x.key == origin)
    pre = o.toml.get(
        "chip", {"tp": "3P ", "video": "vid ", "tour": "tour "}.get(origin, "")
    )
    cls = o.toml.get(
        "class",
        "tp"
        if ev.CFG.claim_kind[origin] == "tp"
        else {"video": "vid", "tour": "tour"}.get(origin, ""),
    )
    return pre, ("chip " + cls).strip()


def chip(i: str) -> str:
    assert i in CLAIMS, f"claim id not in the evidence: {i}"
    USED.add(i)
    pre, cls = _chip_style(CLAIMS[i]["origin"])
    return f'<a class="{cls}" href="evidence.html#ev-{i}" data-ev="{i}">{pre}{short(i)}</a>'


def chip_groups(ids: list[str]) -> str:
    """Claim chips grouped by the kind of their stamp: STATED for the vendor's own material, THIRD-PARTY for anything else."""
    groups: dict[str, list[str]] = {}
    for i in dict.fromkeys(ids):
        assert i in CLAIMS, f"claim id not in the evidence: {i}"
        groups.setdefault(CLAIM_KIND[CLAIMS[i]["origin"]], []).append(i)
    return "".join(
        f'<span class="cgroup" data-kind="{k}">{stamp(k)}{" ".join(chip(i) for i in v)}</span>'
        for k, v in sorted(groups.items(), key=lambda kv: kv[0] == "tp")
    )


def chip_row(ids: list[str], tail: str = "", cls: str = "chips") -> str:
    body = chip_groups(ids)
    return f'<p class="{cls}">{body}{tail}</p>' if body or tail else ""


def read_group(note: str = "") -> str:
    """An OUR READ group: the stamp and the reason a part rests on judgement, never a claim chip."""
    return f'<span class="cgroup" data-kind="read">{stamp("read")}{f"<span class=rnote>{note}</span>" if note else ""}</span>'


# ---------------------------------------------------------------- inline markup
def md_inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\[c:([\w-]+)\]", lambda m: chip(m.group(1)), s)
    s = re.sub(
        r"\[#(\d+)\]",
        lambda m: (
            f'<a class="horef" href="map.html#ho-{m.group(1)}" title="Hand-off {m.group(1)} on the map">{m.group(1)}</a>'
        ),
        s,
    )
    s = re.sub(
        r"\[(P\d\d)\]",
        lambda m: f'<a class="pid" href="patterns.html#{m.group(1)}">{m.group(1)}</a>',
        s,
    )
    s = re.sub(
        r"\[s:([a-z]+):(\d+)\]",
        lambda m: (
            f'<a class="stepref" href="{ev.flows_by_key()[m.group(1)]["page"]}#step-{m.group(2)}">{esc(ev.flows_by_key()[m.group(1)]["label"])} {m.group(2)}</a>'
        ),
        s,
    )
    s = s.replace("[OUR READ]", stamp("read"))
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(CODE + r"([^" + CODE + r"]+)" + CODE, r"<code>\1</code>", s)
    return re.sub(
        r'(?<!["=>])(https?://[^\s<)\]"]+)',
        lambda m: (
            f'<a href="{m.group(1)}" target="_blank" rel="noopener">{m.group(1).split("//")[1]}</a>'
        ),
        s,
    )


def plain(s: str) -> str:
    s = re.sub(r"\[c:[\w-]+\]|\[#\d+\]|\[P\d\d\]|\[OUR READ\]", "", s)
    s = re.sub(r"\[s:([a-z]+):(\d+)\]", "", s)
    s = re.sub(r"\*\*|" + CODE, "", s)
    return re.sub(r"\s+", " ", s).strip()


def more(rest_html: str, label: str = "more") -> str:
    return (
        f'<details class="more"><summary>{label}</summary><div>{rest_html}</div></details>'
        if rest_html
        else ""
    )


# ---------------------------------------------------------------- images
def thumb(key: str, maxdim: int = 1000) -> str:
    """A shrunk copy of a picture in the site's img/ (macOS sips, cached; the original when sips is missing)."""
    pic = PICS[key]
    src = Path(pic.get("frame") or pic["path"])
    dst = THUMBS / f"{key}-{maxdim}.jpg"
    if not dst.exists():
        THUMBS.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(
            [
                "sips",
                "-s",
                "format",
                "jpeg",
                "-s",
                "formatOptions",
                "60",
                "-Z",
                str(maxdim),
                str(src),
                "--out",
                str(dst),
            ],
            capture_output=True,
            check=False,
        )
        if r.returncode != 0 or not dst.exists():
            dst = src
    IMG.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", key)
    out = IMG / f"{safe}{dst.suffix}"
    shutil.copyfile(dst, out)
    return f"img/{out.name}"


def mmss(t) -> str:
    t = int(float(t or 0))
    return f"{t // 60}:{t % 60:02d}"


def img_size(path: Path) -> tuple[int, int]:
    """(width, height) of a JPEG or PNG file, read from its header."""
    b = Path(path).read_bytes()
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF or b[i + 1] == 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", b[i + 5 : i + 9])
            return w, h
        i += (
            2
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7
            else 2 + struct.unpack(">H", b[i + 2 : i + 4])[0]
        )
    raise ValueError(f"no size in {path}")


def step_label(sid: str) -> str:
    return ML["step"][sid]


def pick_caption(p: dict) -> str:
    """What the second pass says the frame shows: its screen answer and its state, in the plain words of content.toml."""
    scr = p["ans"]["screen"]["value"]
    st = (
        ""
        if scr == "slide_presenter_or_non_product"
        else ML["state"].get(p["ans"]["state"]["value"], p["ans"]["state"]["value"])
    )
    return ML["screen"].get(scr, scr) + (f", {st}" if st else "")


def pick_why(p: dict) -> str:
    out = []
    for f in p["fors"]:
        label = (
            ML["step"].get(f["value"], f["value"])
            if f["by"] == "step"
            else ML["screen"].get(f["value"], f["value"])
        )
        out.append(
            f"{'step' if f['by'] == 'step' else 'screen'} \u201c{label}\u201d, rank {f['rank']}"
        )
    return "; ".join(out)


CAVEAT = {
    "step": "step uncertain",
    "screen": "screen label uncertain",
    "state": "state uncertain",
    "legible": "text may be hard to read",
    "live_ui": "may not be live UI",
    "confidence_shown": "confidence display uncertain",
    "library_shown": "library display uncertain",
    "handwriting_shown": "handwriting uncertain",
}


def pick_caveats(p: dict) -> list[str]:
    out = []
    for f in p["flags"]:
        kind, _, rest = f.partition(":")
        if kind == "differs":
            q, _, v = rest.partition("=")
            out.append(
                f"the second pass puts it on {ML.get(q, {}).get(v, v).lower()} ({p['ans'][q]['confidence']:.2f})"
            )
        elif kind == "uncertain" and rest in CAVEAT:
            out.append(CAVEAT[rest])
    return out


def pick_prov(p: dict) -> str:
    """The full provenance of a pick, in words; the enlarged view and the hover text show it."""
    a, c = p["ans"], p["clip_ans"]
    flags = ", ".join(p["flags"]) or "none"
    return (
        f"Picked moment of {ev.video_title_of_url(p['video'])}. Frame time {mmss(p['t'])} comes from a second pass that judged frames inside the picked clip; "
        f"the clip window {mmss(p['clip'][0])} to {mmss(p['clip'][1])} is the first pass's, which judged the whole clip at once. "
        f"Picked for {pick_why(p)}. Second pass: live UI {a['live_ui']['value']:.2f}, legible text {a['legible']['value']:.2f}; first pass: live UI {c['live_ui']['value']:.2f}. "
        f"Screen: {pick_caption(p)}. Flags: {flags}. The labels are a model's judgement, not the vendor's."
    )


def meta_caption(pic: dict) -> str:
    if pic["origin"] in ("video", "tp") and pic.get("rec"):
        rec = pic["rec"]
        what = ML["screen"].get(rec["answers"]["screen"]["value"], "frame")
        return (
            f"{what} \u00b7 {ev.video_title_of_url(pic['video'])} at {mmss(pic['t'])}"
        )
    return pic["caption"] or pic["label"]


def src_label(pic: dict) -> str:
    if pic["origin"] in ("video", "tp") and pic.get("video"):
        return (
            "recording of the live app \u00b7 " if pic["origin"] == "tp" else ""
        ) + f"{ev.video_title_of_url(pic['video'])}, {mmss(pic['t'])}"
    return pic["label"]


def fig(key: str, caption: str | None = None, cls: str = "", flow: str = "") -> str:
    """One picture: image (click to enlarge), its stamp on the picture, a caption, its source. A picked moment is drawn by pick_fig."""
    if key in PICK:
        return pick_fig(PICK[key], cls, flow)
    pic = PICS[key]
    FIG_KEYS.add(key)
    o = pic["origin"]
    cap = (caption or meta_caption(pic))[:300]
    cap = cap[0].upper() + cap[1:] if cap else cap
    rel = thumb(key)
    w, h = img_size(SITE / rel)
    mini = "mini" in cls.split()
    src = (
        f'<a class="src" href="{esc(pic["url"])}" target="_blank" rel="noopener">{esc(src_label(pic))}</a>'
        if pic.get("url")
        else ""
    )
    flow_attr = f' data-flow="{esc(flow)}"' if flow else ""
    return (
        f'<figure class="shot {o} {cls}" data-origin="{o}" data-file="{esc(key)}"{flow_attr} data-src="{esc(pic.get("url", ""))}" data-srcl="{esc(src_label(pic))}">'
        f"{stamp(PICTURE_KIND[o])}"
        f'<button class="zoom" type="button"><img src="{rel}" alt="{esc(plain(cap)[:100])}" width="{w}" height="{h}" loading="lazy" decoding="async"></button>'
        f'<figcaption><span class="cap">{esc(cap)}</span>{"" if mini else src}</figcaption></figure>'
    )


def watch(p: dict) -> str:
    return f'<a class="watch" href="{esc(p["link"])}" target="_blank" rel="noopener">Watch at {mmss(p["t"])}</a>'


def when(p: dict) -> str:
    return f"Frame time from the second pass; clip window {mmss(p['clip'][0])} to {mmss(p['clip'][1])} from the first pass."


def pick_fig(p: dict, cls: str = "", flow: str = "", full: bool = False) -> str:
    """One picked frame: its picture with the stamp of its origin, what the second pass says it shows, a deep link to the video at the frame time, and both
    time claims in plain words. `full` (the gallery) adds a Pick tag, why it was picked and the caveats."""
    key = p["key"]
    pic = PICS.get(key) or {
        "origin": p["o"],
        "path": p["frame"],
        "url": p["link"],
        "video": p["video"],
        "t": p["t"],
        "label": "",
    }
    FIG_KEYS.add(key)
    o = pic["origin"]
    cap = pick_caption(p)
    rel = thumb(key)
    w, h = img_size(SITE / rel)
    USED_PICKS[p["id"]] = pick_prov(p)
    title = ev.video_title_of_url(p["video"])
    flow_attr = f' data-flow="{esc(flow)}"' if flow else ""
    tag = '<span class="ptag">Pick</span> ' if full else ""
    cv = pick_caveats(p)
    extra = (
        f'<span class="pfor">{stamp("read")} Picked for {esc(pick_why(p))}.</span>'
        if full
        else ""
    ) + (f'<span class="pwarn">Caveat: {esc("; ".join(cv))}.</span>' if cv else "")
    return (
        f'<figure class="shot pick {o} {cls}" data-origin="{o}" data-file="{esc(key)}" data-pick="{p["id"]}"{flow_attr} data-src="{esc(p["link"])}" data-srcl="{esc(src_label(pic))}">'
        f"{stamp(PICTURE_KIND[o])}"
        f'<button class="zoom" type="button"><img src="{rel}" alt="{esc(plain(cap + ", " + title)[:100])}" width="{w}" height="{h}" loading="lazy" decoding="async"></button>'
        f'<figcaption><span class="cap">{tag}{esc(cap)}</span>'
        f'<span class="pk">{watch(p)}<span class="pwin">{when(p)}</span></span>{extra}</figcaption></figure>'
    )


# ---------------------------------------------------------------- small charts (HTML and CSS, no libraries)
def stack(parts, label: str, legend: bool = True) -> str:
    """A stacked bar; parts are (name, value, css colour)."""
    tot = sum(v for _, v, _ in parts) or 1
    segs = "".join(
        f'<span class="sk" style="flex:{v};--c:{c}" title="{esc(n)}: {fmt(v)}">{fmt(v) if v / tot > 0.1 else ""}</span>'
        for n, v, c in parts
        if v
    )
    leg = "".join(
        f'<span class="lg"><i class="sw" style="--c:{c}"></i>{esc(n)} <b>{fmt(v)}</b></span>'
        for n, v, c in parts
    )
    aria = f"{label}: " + ", ".join(f"{n} {fmt(v)}" for n, v, _ in parts)
    return f'<div class="stack" role="img" aria-label="{esc(aria)}">{segs}</div>' + (
        f'<p class="legl small" aria-hidden="true">{leg}</p>' if legend else ""
    )


def origin_stack(counts: dict, label: str, legend: bool = True) -> str:
    return stack(
        [(ev.LABEL[o], counts.get(o, 0), f"var(--o-{o})") for o in ev.ORIGINS],
        label,
        legend,
    )


def minify_css(css: str) -> str:
    """Comments out, runs of white space to one space, none around braces, semicolons, commas or after a colon; quoted strings untouched."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    parts = re.split(r"(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')", css)
    out = []
    for i, p in enumerate(parts):
        if i % 2:
            out.append(p)
            continue
        p = re.sub(r"\s+", " ", p)
        p = re.sub(r" ?([{};,]) ?", r"\1", p)
        p = re.sub(r": ", ":", p)
        out.append(p.replace(";}", "}"))
    return "".join(out).strip()

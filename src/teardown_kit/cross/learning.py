"""Build learning.html (one self-contained file) from <portfolio>/learning/moves.toml, the subjects' decisions/claims and the
kit's lens files: `teardown-kit cross learning build [--relock]`; `learning check` builds in memory and writes nothing.

Fails (exit 1) when a cited decision or claim does not resolve, a lens id does not exist, a cited decision's title changed since
lock.json (ids get rewritten; re-read the cite, then --relock), a picture has no stamp rule, or a claim made in moves.toml about
the data stops being true. Needs cwebp (brew install webp). Read-only on every subject folder.

The portfolio's own prose is the `[page]` table of moves.toml: `lede` (who the page is for), `score_title`, `score_letter`,
`ranking` (what an idea's score adds up) and `limits` (HTML list items about this portfolio's evidence). An `[[idea]]` with
`unused_lens` claims no decision uses that lens term; the build fails once one does.
"""

from __future__ import annotations

import base64
import html
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from types import SimpleNamespace

import yaml

from teardown_kit.cross.corpus import FRAME, Corpus
from teardown_kit.cross.portfolio import Portfolio, Subject
from teardown_kit.cross.shell import head, nav_for, page_shell
from teardown_kit.site import stamp as st
from teardown_kit.site.base import img_size

LENS_DIR = (
    Path(__file__).resolve().parents[3] / "lenses"
)  # beside src/ in a checkout of the kit
LENSES = (
    "learning-science",
    "learning-design",
    "learning-engineering",
    "product-design-edtech",
)
STRENGTH = {  # word, what it means on this page
    "strong": (
        "Strong",
        "several reviews or meta-analyses in the lens file rate the mechanism high",
    ),
    "moderate": ("Moderate", "meta-analyses or practice-guide ratings, with limits"),
    "limited": ("Limited", "few, small or contested studies"),
    "practice": (
        "Design practice",
        "a framework or guideline; no outcome test reported",
    ),
    "none": ("No evidence here", "no lens-file term; nothing to lean on"),
}
errors: list[str] = []


def E(t) -> str:
    return html.escape(str(t), quote=True)


def claims_of(sub: Subject) -> dict[str, dict]:
    """Every claim set except dropped ones (off-axis too: a claim about an experiment can sit there). Third-party = '3p' in the
    set name, or a set whose urls fail the portfolio's claim_vendor_urls rule."""
    out = {}
    for d in sorted(sub.path.glob("evidence/claims*")):
        if not d.is_dir() or d.name.endswith("-dropped") or "-dropped" in d.name:
            continue
        rx = sub.cfg.get("claim_vendor_urls", {}).get(d.name)
        for f in sorted(d.glob("*.jsonl")):
            if f.name.endswith(".dups.jsonl"):
                continue
            for line in f.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    tp = "3p" in d.name or (rx and not re.search(rx, r["source_url"]))
                    out[r["id"]] = {
                        **r,
                        "set": d.name,
                        "stamp": "tp" if tp else "stated",
                    }
    return out


def video_of(c: Corpus, s: str, path: str) -> str | None:
    """'stated' | 'tp' for a video frame `<id>-<time>.jpg`: YouTube ids by the kit's lists, any other host (Loom) by the url that holds the id."""
    m = FRAME.search(path)
    if m and m.group(1) in c.video_origin(s):
        return "tp" if c.video_origin(s)[m.group(1)] == "tp" else "stated"
    m = re.search(r"(?:^|/)([\w-]{16,})-\d{5,6}\.jpg$", path)
    if m:
        for f in c.p.subject(s).path.glob("evidence/sources-video*/*.jsonl"):
            for line in f.read_text().splitlines():
                r = json.loads(line) if line.strip() else {}
                if m.group(1) in r.get("url", ""):
                    return (
                        "tp"
                        if r.get("origin") == "third_party"
                        or f.parent.name.endswith("3p")
                        else "stated"
                    )
    return None


def pic_stamp(c: Corpus, d: dict) -> str:
    """Stamp of a decision. Live walks and video frames are never MOCK-UP."""
    s, path = d["subject"], d.get("screen") or ""
    # our own walks of the vendor's app or web product (screens-web and screens/live are guest captures)
    live = (
        path.startswith(
            ("inside/", "app/screens/", "corpus/screens-web/", "screens/live/")
        )
        and "mockup" not in path
    )
    video = video_of(c, s, path)
    if d.get("stamp"):
        kind = d["stamp"]
    elif d["seen"] == "string" or not path or live:
        kind = "stated"
    else:
        kind = video or c.picture_origin(s, path)
    if kind == "mockup" and (video or live or FRAME.search(path)):
        errors.append(
            f"{d['key']}: a video or live-walk picture would be stamped MOCK-UP: {path}"
        )
    return kind


def walk_ref(c: Corpus, ref: str) -> dict | None:
    """`subject:w:<stem>` -> a decision-shaped record from the signed-in walk: the walkthrough table row and its screenshot."""
    s, _, stem = ref.split(":", 2)
    folder = c.p.subject(s).path / "inside"
    note = folder / "walkthrough.md"
    rows = (
        [
            ln
            for ln in note.read_text().splitlines()
            if ln.startswith("|") and f"`{stem}.webp`" in ln
        ]
        if note.is_file()
        else []
    )
    if not rows or not (folder / "screens" / f"{stem}.webp").is_file():
        return None
    what = rows[0].strip("|").split("|")[-1].strip()
    return {
        "key": ref,
        "subject": s,
        "id": stem,
        "title": "Signed-in walk",
        "what": what,
        "claims": [],
        "seen": "screen",
        "screen": f"inside/screens/{stem}.webp",
        "box": None,
    }


def table(heads: list[str], rows: list[list[str]]) -> str:
    """The kit's compact table; on a phone each row becomes a card."""
    ths = "".join(f"<th>{h}</th>" for h in heads)
    trs = "".join(
        "<tr>"
        + "".join(f'<td data-label="{h}">{v}</td>' for h, v in zip(heads, r))
        + "</tr>"
        for r in rows
    )
    return f'<div class="pane"><table class="t stack compact"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table></div>'


def view(
    vid: str, name: str, lede: str, sections: list[tuple[str, str, str, str]]
) -> str:
    """One item at a time: a sticky header with a tab per section, as on the money page. sections = (key, title, count, html)."""
    tabs = "".join(
        f'<a href="#{vid}-{k}">{t}{f" <span>{n}</span>" if n else ""}</a>'
        for k, t, n, _ in sections
    )
    secs = "".join(
        f'<section class="sec" id="{vid}-{k}"><h3>{t}</h3>{body}</section>'
        for k, t, _, body in sections
    )
    return (
        f'<section class="view" id="{vid}" data-name="{E(name)}" tabindex="-1">'
        f'<div class="phead"><h2>{E(name)}</h2><p>{lede}</p><nav class="secnav" aria-label="{E(name)}: sections">{tabs}</nav></div>{secs}</section>'
    )


def picture(c: Corpus, d: dict, tmp: Path) -> str:
    """The decision's screen cropped around its box, as an embedded webp with the box outlined and the stamp on it."""
    src = c.p.subject(d["subject"]).path / d["screen"]
    if not src.is_file():
        errors.append(f"{d['key']}: picture {d['screen']} is missing")
        return ""
    size = img_size(src) if src.suffix.lower() in (".jpg", ".jpeg", ".png") else None
    if not size:
        out = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        size = tuple(int(x) for x in re.findall(r"pixel\w+: (\d+)", out))
    W, H = size
    box = d.get("box") if d.get("box") and len(d["box"]) == 4 else None
    bx, by, bw, bh = box or (0, 0, 100, 100)
    ar = 4 / 3
    cw, ch = bw / 100 * W, bh / 100 * H
    cx, cy = (bx + bw / 2) / 100 * W, (by + bh / 2) / 100 * H
    cw = max(cw * 1.15, ch * 1.15 * ar, 0.55 * W)
    cw = min(cw, W)
    ch = min(cw / ar, H)
    cw = min(cw, ch * ar) if box else W
    ch = ch if box else H
    x0 = int(min(max(cx - cw / 2, 0), W - cw))
    y0 = int(min(max(cy - ch / 2, 0), H - ch))
    cw, ch = int(cw), int(ch)
    out = tmp / f"{abs(hash((str(src), x0, y0, cw, ch)))}.webp"
    args = ["cwebp", "-quiet", "-q", "58", "-crop", str(x0), str(y0), str(cw), str(ch)]
    if cw > 640:
        args += ["-resize", "640", "0"]
    r = subprocess.run(
        [*args, str(src), "-o", str(out)], capture_output=True, text=True, check=False
    )
    if r.returncode or not out.is_file():
        errors.append(
            f"{d['key']}: cwebp failed on {d['screen']}: {r.stderr.strip()[:200]}"
        )
        return ""
    mark = ""
    if box and (bw < 99 or bh < 99):
        left, t = (bx / 100 * W - x0) / cw * 100, (by / 100 * H - y0) / ch * 100
        w, h = bw / 100 * W / cw * 100, bh / 100 * H / ch * 100
        left, t = max(left, 0), max(t, 0)
        mark = f'<i style="left:{left:.1f}%;top:{t:.1f}%;width:{min(w, 100 - left):.1f}%;height:{min(h, 100 - t):.1f}%"></i>'
    data = base64.b64encode(out.read_bytes()).decode()
    name = c.p.subject(d["subject"]).name
    alt = f"{name}: {d['title']}"
    return (
        f'<figure data-key="{E(d["key"])}" data-stamp="{pic_stamp(c, d)}"><button type="button" class="zoom" aria-label="Enlarge: {E(alt)}">'
        f'<span class="frame"><img alt="{E(alt)}" src="data:image/webp;base64,{data}" width="{min(cw, 640)}" height="{int(ch * min(cw, 640) / cw)}">{mark}</span></button>'
        f"<figcaption>{st.stamp(pic_stamp(c, d))} {E(name)} {d['id']}</figcaption></figure>"
    )


def main(portfolio: Path, relock: bool = False, check: bool = False) -> int:
    errors.clear()
    here = portfolio / "learning"
    spec = tomllib.loads((here / "moves.toml").read_text())
    own = spec["page"]
    p = Portfolio.load(portfolio)
    product = p.product
    c = Corpus(p)
    st.configure(SimpleNamespace(toml=p.cfg, claim_kind={}, picture_kind={}))
    names = {s.key: s.name for s in p.subjects}
    lens = {}
    for f in LENSES:
        y = yaml.safe_load((LENS_DIR / f"{f}.yml").read_text())
        for t in y["terms"]:
            lens[f"{f}:{t['id']}"] = t
    decisions = {}
    used = {}  # lens term -> number of decisions that use it, across every subject
    learning_n = 0
    for s in p.subjects:
        for d in c.decisions(s.key):
            decisions[d["key"]] = d
            for t in d["lens"]:
                used[t] = used.get(t, 0) + 1
            learning_n += any(t.startswith("learning-") for t in d["lens"])
    claims = {}

    def claim(s, cid):
        if s not in claims:
            claims[s] = claims_of(p.subject(s))
        return claims[s].get(cid)

    lock_file = here / "lock.json"
    lock = {} if relock or not lock_file.exists() else json.loads(lock_file.read_text())
    seen_titles = {}
    cited: set[str] = set()

    def check_title(key, title):
        seen_titles[key] = title
        if key in lock and lock[key] != title:
            errors.append(
                f"{key}: the decision changed since it was cited ({lock[key]!r} is now {title!r}); re-read the line, then --relock"
            )

    def lookup(ref: str) -> dict | None:
        if ":w:" in ref:
            return walk_ref(c, ref)
        return decisions.get(ref)

    def src_line(ref: str, text: str) -> str:
        """One product line: what it does, the product, its stamp and the source folded behind the id."""
        parts = ref.split(":")
        s = parts[0]
        if s not in names:
            errors.append(f"{ref}: unknown subject")
            return ""
        cited.add(ref)
        if len(parts) == 3 and parts[1] == "c":
            r = claim(s, parts[2])
            if not r:
                errors.append(f"{ref}: claim not found")
                return ""
            body = f'<q>{E(r["quote"][:400])}</q> <a href="{E(r["source_url"])}" rel="noopener">source</a> <code>{E(parts[2])}</code>'
            kind, rid = r["stamp"], "claim"
        else:
            d = lookup(ref)
            if not d:
                errors.append(f"{ref}: decision not found")
                return ""
            check_title(ref, d["what"] if ":w:" in ref else d["title"])
            cl = " ".join(f"<code>{E(x)}</code>" for x in d["claims"][:4])
            body = f"<b>{E(d['title'])}.</b> {E(d['what'])} {cl}"
            kind, rid = pic_stamp(c, d), d["id"]
        return (
            f'<li data-ref="{E(ref)}"><span class="who">{E(names[s])}</span> {E(text)} {st.stamp(kind)}'
            f'<details class="src"><summary>{E(rid)}</summary><p>{body}</p></details></li>'
        )

    topics = sorted(spec["topic"], key=lambda t: t["tie"])
    order = [t["id"] for t in spec["topic"]]
    tname = {t["id"]: t["name"] for t in spec["topic"]}
    moves = spec["move"]
    ids = {m["id"] for m in moves}
    if len(ids) != len(moves):
        errors.append("two moves share an id")
    ideas = sorted(
        spec["idea"], key=lambda i: (-(2 * i["e"] + i["c"] + i["u"]), i["id"])
    )

    def move_link(mid):
        if mid not in ids:
            errors.append(f"idea cites unknown move {mid}")
        m = next((m for m in moves if m["id"] == mid), {"name": mid})
        return f'<a href="#m-{mid}">{mid} {E(m["name"])}</a>'

    tmp = Path(tempfile.mkdtemp())
    pic_memo: dict[str, str] = {}

    def pics(refs):
        out = []
        for ref in refs:
            d = lookup(ref)
            if not d or not d.get("screen"):
                errors.append(f"picture {ref}: no decision with a screen")
                continue
            check_title(ref, d["what"] if ":w:" in ref else d["title"])
            if ref not in pic_memo:
                pic_memo[ref] = picture(c, d, tmp)
            out.append(pic_memo[ref])
        return f'<div class="figs">{"".join(out)}</div>' if out else ""

    VERDICT = {"Copy": "v-copy", "Adapt": "v-adapt", "Avoid": "v-avoid"}

    def chips(m):
        return (
            f'<span class="v {VERDICT[m["verdict"]]}">{m["verdict"]}</span>'
            f'<span class="st st-{m["strength"]}" title="{E(STRENGTH[m["strength"]][1])}">{STRENGTH[m["strength"]][0]}</span>'
        )

    def principle(m):
        rows = []
        for tid in m["lens"]:
            t = lens.get(tid)
            if not t:
                errors.append(f"{m['id']}: lens term {tid} does not exist")
                continue
            rows.append(
                f'<li><b>{E(t["name"])}</b>. {E(t.get("evidence_note", ""))} <a href="{E(t.get("source_url", ""))}" rel="noopener">source</a></li>'
            )
        body = (
            f"<ul class='lens'>{''.join(rows)}</ul>"
            if rows
            else "<p>No published principle in the lens files.</p>"
        )
        return (
            f"<h4>Published principle: {STRENGTH[m['strength']][0].lower()} {st.stamp('read')}</h4><p>{E(m['strength_why'])}</p>"
            f"<h4>What the lens files say</h4>{body}"
        )

    def move_view(m):
        lines = "".join(src_line(r, t) for r, t in m["products"])
        verdicts = "".join(
            f"<dt class='{k}'>{k.title()}</dt><dd>{E(m[k])}</dd>"
            for k in ("copy", "adapt", "avoid")
            if m.get(k)
        )
        topic = f'<a href="#t-{m["topic"]}">{E(tname[m["topic"]])}</a>'
        return view(
            f"m-{m['id']}",
            f"{m['id']} {m['name']}",
            f'<span class="chips">{chips(m)}</span> in {topic}',
            [
                (
                    re.sub(r"\W+", "-", product.lower()),
                    f"For {E(product)}",
                    "",
                    f"<p>{st.stamp('read')}</p><dl>{verdicts}</dl><h4>Cheapest version</h4><p>{E(m['cheap'])}</p><h4>Risk</h4><p>{E(m['risk'])}</p>",
                ),
                (
                    "products",
                    "What products do",
                    str(len(m["products"])),
                    f'<ul class="prods">{lines}</ul>{pics(m["pics"])}',
                ),
                ("why", "Published principle", "", principle(m)),
            ],
        )

    def move_rows(tid):
        return table(
            ["Move", "Verdict", "Evidence", "Copy"],
            [
                [
                    f'<a class="rowlink" href="#m-{m["id"]}">{m["id"]} {E(m["name"])}</a>',
                    f'<span class="v {VERDICT[m["verdict"]]}">{m["verdict"]}</span>',
                    f'<span class="st st-{m["strength"]}">{STRENGTH[m["strength"]][0]}</span>',
                    E(m["copy"]),
                ]
                for m in moves
                if m["topic"] == tid
            ],
        )

    topic_views = []
    for tid in order:
        t = next(t for t in spec["topic"] if t["id"] == tid)
        n = sum(m["topic"] == tid for m in moves)
        topic_views.append(
            f'<section class="view" id="t-{tid}" data-name="{E(t["name"])}" tabindex="-1">'
            f'<div class="head"><h2>{E(t["name"])}</h2><p>{E(t["q"])} {n} moves.</p></div>{move_rows(tid)}</section>'
        )

    def near_text(ref):
        if ":c:" in ref:
            s, _, cid = ref.split(":", 2)
            return (claim(s, cid) or {}).get("quote", "")[:140]
        d = lookup(ref) or {}
        return d.get("what", "")[:140] if ":w:" in ref else d.get("title", "")

    def score(i):
        return f'<span class="score" title="{E(own["score_title"])}">E{i["e"]} C{i["c"]} {E(own["score_letter"])}{i["u"]} = {2 * i["e"] + i["c"] + i["u"]}</span>'

    def idea_view(n, i):
        near = "".join(src_line(r, near_text(r)) for r in i["near"])
        idea = (
            f'<p>{st.stamp("read")}</p><p class="lead">{E(i["how"])}</p><h4>Cheapest version</h4><p>{E(i["cheap"])}</p>'
            f"<h4>Measure</h4><p>{E(i['measure'])}</p><h4>Risk</h4><p>{E(i['risk'])}</p>"
        )
        beyond = (
            f'<h4>Why beyond what products show</h4><p>{E(i["gap"])}</p><h4>Built from</h4><p class="links">{" ".join(move_link(x) for x in i["moves"])}</p>'
            f'<h4>Closest seen</h4><ul class="prods">{near}</ul>'
        )
        return view(
            f"i-{i['id']}",
            f"{n}. {i['name']}",
            score(i),
            [
                ("idea", "The idea", "", idea),
                ("seen", "Closest seen", str(len(i["near"])), beyond),
            ],
        )

    idea_views = "".join(idea_view(n, i) for n, i in enumerate(ideas, 1))
    for i in ideas:
        if (term := i.get("unused_lens")) and used.get(term):
            errors.append(
                f"idea {i['id']} says no decision uses {term}, but {used[term]} do now"
            )

    first_five = "".join(
        f'<li><a href="#i-{i["id"]}"><b>{E(i["name"])}</b></a><span>{E(i["how"])}</span></li>'
        for i in ideas[:5]
    )
    counts = {v: sum(m["verdict"] == v for m in moves) for v in VERDICT}
    lede = (
        f"{own['lede']} {len(moves)} moves from {len(p.subjects)} product teardowns "
        f"({counts['Copy']} copy, {counts['Adapt']} adapt, {counts['Avoid']} avoid). Every verdict is {st.stamp('read')}. No line here says a product works."
    )
    five = (
        f'<p class="muted">{st.stamp("read")} New ideas built from several moves; none of the teardowns shows them in this form. '
        f'<a href="#ideas">All {len(ideas)} ranked</a>.</p><ol class="five">{first_five}</ol>'
    )
    at_a_glance = "".join(
        f'<h4><a href="#t-{tid}">{E(tname[tid])}</a></h4>{move_rows(tid)}'
        for tid in order
    )
    start_tabs = "".join(
        f'<a href="#overview-{k}">{t}</a>'
        for k, t in (
            ("five", "Build these five first"),
            ("all", f"All {len(moves)} moves"),
        )
    )
    overview = (
        '<section class="view" id="overview" data-where="Start: five to build" tabindex="-1"><span id="start"></span>'
        + head(
            f"What {product} should copy in learning science and learning engineering",
            lede,
            read=False,
        )
        + f'<nav class="secnav" aria-label="Start: sections">{start_tabs}</nav>'
        + f'<section class="sec" id="overview-five"><h3>Build these five first</h3>{five}</section>'
        + f'<section class="sec" id="overview-all"><h3>All {len(moves)} moves</h3>{at_a_glance}</section></section>'
    )
    ideas_table = table(
        ["Rank", "Idea", "Score"],
        [
            [
                str(n),
                f'<a class="rowlink" href="#i-{i["id"]}">{E(i["name"])}</a>',
                score(i),
            ]
            for n, i in enumerate(ideas, 1)
        ],
    )
    ideas_sec = (
        '<section class="view" id="ideas" data-name="New ideas, ranked" tabindex="-1"><div class="head"><h2>Ideas beyond what any product shows</h2>'
        f'<p>{st.stamp("read")} {own["ranking"]} "Not seen" means not in the teardowns\' decisions; a product may still do it behind a login.</p></div>{ideas_table}</section>'
    )
    scale = "".join(
        f'<li><span class="st st-{k}">{w}</span> {E(d)}</li>'
        for k, (w, d) in STRENGTH.items()
    )
    stamps = "".join(f"<li>{st.stamp(k)} {E(v[1])}</li>" for k, v in st.KINDS.items())
    rules = "".join(f"<li><b>{E(t['name'])}</b>: {E(t['q'])}</li>" for t in topics)
    cited_dec = sum(1 for r in cited if ":c:" not in r and ":w:" not in r)
    limits = "".join(f"<li>{x}</li>\n" for x in own["limits"])
    method = f"""<section class="view" id="method" data-name="Method and limits" tabindex="-1"><div class="head"><h2>Method and limits</h2></div>
<h4>One move, one topic</h4><p>A move sits in the first topic in this order whose question it answers.</p><ol>{rules}</ol>
<h4>Evidence strength {st.stamp("read")}</h4><p>Our summary of the lens files' notes on the mechanism. The notes describe research on the idea, never on a product.</p><ul class="plain">{scale}</ul>
<h4>Stamps</h4><ul class="plain">{stamps}</ul>
<h4>Limits</h4><ul><li>{len(decisions)} decisions read across {len(p.subjects)} products, {learning_n} tagged with a learning lens; {cited_dec} are cited here. The rest are interface or business choices or repeats.</li>
{limits}<li>Rebuild: <code>uv run teardown-kit cross learning build</code> in the portfolio folder.</li></ul></section>"""

    def item(href, title, sub, find):
        return f'<li data-find="{E(find.lower())}"><a href="#{href}"><b>{E(title)}</b><span>{E(sub)}</span></a></li>'

    def group(href, title, find):
        return f'<li class="grp" data-find="{E(find.lower())}"><a href="#{href}">{E(title)}</a></li>'

    side = []
    for tid in order:
        ms = [m for m in moves if m["topic"] == tid]
        finds = {
            m["id"]: " ".join(
                [m["id"], m["name"], tname[tid], m["copy"], m["cheap"], m["verdict"]]
            )
            for m in ms
        }
        side.append(group(f"t-{tid}", tname[tid], " ".join(finds.values())))
        side += [
            item(
                f"m-{m['id']}",
                f"{m['id']} {m['name']}",
                f"{m['verdict']} · evidence: {STRENGTH[m['strength']][0].lower()}",
                finds[m["id"]],
            )
            for m in ms
        ]
    side.append(
        group(
            "ideas",
            "New ideas, ranked",
            "new ideas " + " ".join(i["name"] + " " + i["how"] for i in ideas),
        )
    )
    side += [
        item(
            f"i-{i['id']}",
            f"{n}. {i['name']}",
            f"Score {2 * i['e'] + i['c'] + i['u']}",
            f"{i['name']} {i['how']}",
        )
        for n, i in enumerate(ideas, 1)
    ]
    side.append(
        group("method", "Method and limits", "method limits evidence strength stamps")
    )
    main_html = (
        '<div class="mapp"><aside class="mside" id="mside" aria-label="Topics">'
        '<input type="search" id="mq" placeholder="Filter moves and ideas" aria-label="Filter moves and ideas" autocomplete="off">'
        f'<nav aria-label="Topics"><a class="all" href="#overview">Start: five to build</a><ul>{"".join(side)}</ul></nav>'
        '<p class="small muted" id="mnone" role="status" hidden>Nothing matches.</p></aside><div class="mmain">'
        '<div class="mbar"><button class="btn" id="mpick" type="button" aria-controls="mside" aria-expanded="false">Topics</button><span id="mwhere"></span></div>'
        f'<div class="views">{overview}{"".join(topic_views)}{"".join(move_view(m) for m in moves)}{ideas_sec}{idea_views}{method}</div></div></div><div class="mscrim" id="mscrim"></div>'
    )
    zoom = (
        '<dialog id="big" aria-label="Enlarged screenshot"><form method="dialog"><button class="btn">Close</button></form><div id="bigbox"></div></dialog>'
        f"<script>{JS}</script>"
    )
    page = page_shell(
        p,
        nav_for(p),
        "learning",
        "Learning",
        main_html,
        f"What {product} should copy in learning science and learning engineering",
        scripts=("money.js",),
        body=zoom,
        css=CSS,
        at=here,
    )
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print(f"{len(errors)} problem(s); nothing written", file=sys.stderr)
        return 1
    outputs = {
        here / "learning.html": page,
        lock_file: json.dumps(seen_titles, indent=1, sort_keys=True, ensure_ascii=False)
        + "\n",
    }
    if check:
        stale = [
            f.name
            for f, want in outputs.items()
            if not f.is_file() or f.read_text() != want
        ]
        if stale:
            print(
                f"{', '.join(stale)} not what the files now produce: run `teardown-kit cross learning build`",
                file=sys.stderr,
            )
            return 1
    else:
        for f, want in outputs.items():
            f.write_text(want)
    print(
        f"learning.html: {len(page) / 1e6:.1f} MB, {len(moves)} moves, {len(ideas)} ideas, {len(cited)} cites, {len(pic_memo)} pictures"
    )
    return 0


CSS = r"""
.view>.head h2{margin:0;font:700 19px/1.25 var(--serif)}
.view>.secnav{margin:0 0 10px;border-bottom:1px solid var(--line)}
.view h4{margin:14px 0 4px}
.phead .chips{display:inline-flex;margin-right:6px;vertical-align:bottom}
.mapp .phead p{display:block;overflow:visible}
.mbar span{min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.sec{max-width:1100px}
.sec>p,.sec>dl{max-width:90ch}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.v,.st,.score{font-size:11px;font-weight:700;border-radius:4px;padding:0 7px;border:1px solid var(--line);white-space:nowrap;display:inline-block}
.v-copy{background:var(--brand);color:var(--brand-ink);border-color:var(--brand)}
.v-adapt{background:var(--brand-soft);border-color:var(--brand)}
.v-avoid{border:2px dashed var(--red)}
.st{color:var(--muted);font-weight:600}
.st-strong::before{content:"\25CF\25CF\25CF "}.st-moderate::before{content:"\25CF\25CF\25CB "}.st-limited::before{content:"\25CF\25CB\25CB "}.st-practice::before{content:"\25CB\25CB\25CB "}.st-none::before{content:"\2013  "}
.score{font-family:var(--mono)}
ul.prods{list-style:none;padding:0;max-width:100ch}
ul.prods li{padding:5px 0;border-bottom:1px solid var(--line-2)}
.who{font-weight:700}
.src{display:inline}.src>summary{display:inline;cursor:pointer;color:var(--link);font:12px var(--mono)}
.src[open]{display:block}.src p{background:var(--panel-2);border-radius:var(--r);padding:8px;margin:4px 0 0}
dl{margin:0}dt{font-weight:700;margin-top:6px}dd{margin:0}
dt.avoid::before{content:"\2715  "}dt.copy::before{content:"\2713  "}dt.adapt::before{content:"\21BB  "}
.figs{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:8px;margin-top:10px}
figure{margin:0}figcaption{font-size:11.5px;color:var(--muted);margin-top:3px}
.zoom{display:block;width:100%;padding:0;border:1px solid var(--line);border-radius:var(--r);overflow:hidden;background:var(--panel-2);cursor:zoom-in}
.frame{display:block;position:relative}
.frame img{display:block;width:100%;height:auto}
.frame i{position:absolute;border:2px solid #ff2d55;box-shadow:0 0 0 1px #fff;border-radius:2px;pointer-events:none}
ol.five{max-width:90ch}ol.five li{margin:0 0 10px}ol.five span{display:block}
ul.plain{list-style:none;padding:0}ul.plain li{margin:0 0 5px}
p.links a{display:block}
dialog{border:1px solid var(--line);border-radius:8px;background:var(--panel);color:var(--ink);width:min(96vw,900px);padding:8px}
dialog::backdrop{background:rgb(0 0 0/.6)}dialog form{text-align:right;margin:0 0 6px}
"""

JS = """
(function(){var big=document.getElementById('big'),box=document.getElementById('bigbox');
document.addEventListener('click',function(e){var z=e.target.closest('.zoom');if(!z)return;box.replaceChildren(z.querySelector('.frame').cloneNode(true));big.showModal()})})();
"""

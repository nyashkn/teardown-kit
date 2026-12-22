"""Evidence loading and the origin rules, shared by the site's builders and its check.

Every fact the site shows is read from the subject folder through `site.toml`:
  claims      one origin per claim, taken from the directory it lives in (or, for a by_url set, from its source URL)
  pictures    one origin per picture, from the source and rules in `[[picture]]`
  picks       evidence/best*.jsonl: frames a model picked from the videos, with their clip and their deep link
  patterns    out/replicate/patterns.jsonl (the pack the site must agree with)
  content     content.toml, collisions.toml, map.toml and decisions.toml beside `site.toml`

Nothing here is subject-specific: ids, labels, kinds and paths come from the config. Every assertion here is a contract the
subject cannot ship without: an unknown recipe id, a quote that is not verbatim, a picture that is not on disk, a hand-off
whose ends are not nodes, a pick whose deep link is not its video at its frame time.
"""

from __future__ import annotations

import glob
import json
import re
from functools import cache
from pathlib import Path

from .config import Config, Rule, SiteError

CFG: Config
ROOT: Path
E: Path
OUT: Path
SITE_DIR: Path
SITE_OUT: Path
ORIGINS: tuple[str, ...] = ()
LABEL: dict[str, str] = {}
CL_RE = re.compile(r"\[c:([\w-]+)\]")
PIC_RE = re.compile(r"\[p:([\w.-]+)\]")


def load(cfg: Config, out: Path | None = None) -> None:
    """Bind the config once per build: the modules below read these globals."""
    global CFG, ROOT, E, OUT, SITE_DIR, SITE_OUT, ORIGINS, LABEL
    CFG, ROOT = cfg, cfg.subject_dir
    E, OUT, SITE_DIR = cfg.evidence, cfg.out, cfg.site_dir
    SITE_OUT = (out or OUT / "site").resolve()
    ORIGINS, LABEL = cfg.origin_keys, cfg.labels
    for fn in (
        content,
        claims,
        blocks,
        axis,
        gates,
        video_origin,
        video_info,
        tour_demos,
        frame_records,
        web_records,
        pictures,
        picks,
        pick_by_key,
        patterns,
        pattern_ids,
        gap_ids,
        collisions,
        handoffs,
        step_index,
    ):
        fn.cache_clear()


def rd(d: str | Path) -> list[dict]:
    """Every row of evidence/<d>/*.jsonl (a duplicate log is a sidecar, not a record)."""
    return [
        json.loads(line)
        for f in sorted(glob.glob(str(E / d / "*.jsonl")))
        if not f.endswith(".dups.jsonl")
        for line in open(f)
        if line.strip()
    ]


def rd_at(path: str | Path) -> list[dict]:
    """Rows of one JSONL file."""
    return [
        json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()
    ]


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()
    ]


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


# ---------------------------------------------------------------- content
@cache
def content() -> dict:
    d = CFG.read_toml(CFG.content_path, "content")
    site = {**CFG.subject, **d.get("site", {})}
    site.setdefault("subject", site.get("name", ""))
    d["site"] = site
    d.setdefault("moment_label", {"step": {}, "screen": {}, "state": {}})
    return d


def flows() -> list[dict]:
    return content().get("flow", [])


@cache
def flows_by_key() -> dict:
    return {f["key"]: f for f in flows()}


# ---------------------------------------------------------------- claims
@cache
def claims() -> dict:
    """id -> claim, with its origin, medium, stage (a block id, an off-axis id, or the unstaged name) and the assigner's confidence."""
    out = {}
    unstaged = CFG.toml.get("stages", {}).get("unstaged", "unstaged")
    for origin in CFG.origins:
        for cs in origin.sets:
            asg = {}
            for a_dir in cs.assign:
                asg.update({a["claim_id"]: a for a in rd(a_dir)})
            for c in rd(cs.dir):
                assert c["id"] not in out, f"claim id in two sets: {c['id']}"
                a = asg.get(c["id"])
                assert a or not cs.assign, (
                    f"claim {c['id']} has no assignment in {cs.assign}"
                )
                out[c["id"]] = {
                    **c,
                    "origin": origin.key,
                    "medium": cs.medium,
                    "stage": a["block_id"] if a else unstaged,
                    "conf": a["confidence"] if a else None,
                    "set": cs.dir,
                }
    for b in CFG.toml.get("by_url", []):
        rules = [(r["contains"], r["origin"]) for r in b.get("rules", [])]
        for c in rd(b["dir"]):
            if c["id"] in out:
                continue
            o = next(
                (k for s, k in rules if s in c.get("source_url", "")),
                b.get("default", ORIGINS[0]),
            )
            out[c["id"]] = {
                **c,
                "origin": o,
                "medium": b.get("medium", "page"),
                "stage": unstaged,
                "conf": None,
                "set": b["dir"],
            }
    return out


@cache
def blocks() -> list[dict]:
    p = ROOT / CFG.toml.get("stages", {}).get("axis", "evidence/blocks/axis.json")
    assert p.is_file(), f"the axis file {p} is missing: run `derive` before the site"
    return json.loads(p.read_text())["blocks"]


@cache
def axis() -> str:
    p = ROOT / CFG.toml.get("stages", {}).get("axis", "evidence/blocks/axis.json")
    return json.loads(p.read_text())["axis"]


@cache
def gates() -> dict:
    p = ROOT / CFG.toml.get("stages", {}).get("gates", "evidence/gates.json")
    if not p.is_file():
        return {}
    return json.loads(p.read_text())


# ---------------------------------------------------------------- videos
@cache
def video_origin() -> dict:
    """video id or url -> origin, from the source lists (never from anything a page says)."""
    o = {}
    for src in _video_sources():
        for s in rd(src["dir"]):
            if s.get("url"):
                o[_vid(s["url"], src.get("id", "v"))] = src["origin"]
    return o


def _video_sources() -> list[dict]:
    v = CFG.videos
    if v.get("source"):
        return v["source"]
    return [
        {"dir": "sources-video", "origin": "video"},
        {"dir": "sources-video-3p", "origin": "tp"},
    ]


def _vid(url: str, how: str = "v") -> str:
    if how == "url":
        return re.sub(r"&t=\d+s?$", "", url.split("#")[0])
    return url.split("v=")[-1].split("&")[0].split("#")[0]


@cache
def video_info() -> dict:
    """video id -> {title, channel, date, views, url, origin}, from saved transcript headers, else from the videos meta file."""
    meta_p = ROOT / CFG.videos.get("meta", "evidence/video-meta.json")
    meta = (
        {m["id"]: m for m in json.loads(meta_p.read_text())} if meta_p.is_file() else {}
    )
    out = {}
    for src in _video_sources():
        for s in rd(src["dir"]):
            if not s.get("url"):
                continue
            vid = _vid(s["url"], src.get("id", "v"))
            p = ROOT / s["file"] if s.get("file") else None
            head = p.read_text()[:900] if p and p.is_file() else ""

            def g(k: str, text: str = head) -> str:
                m = re.search(rf"^- {k}: (.+)$", text, re.MULTILINE)
                return m.group(1).strip() if m else ""

            title = head.split("\n", 1)[0].lstrip("# ").strip() if head else ""
            sn = meta.get(vid, {}).get("snippet", {})
            out[vid] = {
                "id": vid,
                "url": s["url"],
                "origin": src["origin"],
                "title": title or sn.get("title", vid),
                "channel": g("channel") or sn.get("channelTitle", ""),
                "date": g("date") or sn.get("publishedAt", "")[:10],
                "views": int(v) if (v := g("views")).isdigit() else 0,
                "gap": s.get("gap"),
            }
    return out


def video_title_of_url(u: str) -> str:
    vid = u.split("v=")[-1].split("&")[0].split("#")[0] if "v=" in u else u
    return video_info().get(vid, {}).get("title", u)


# ---------------------------------------------------------------- pictures
@cache
def tour_demos() -> dict:
    """tour slug -> {url, steps, clicks, title} from <storylane dir>/*.drive.json + *.steps.json (a demo provider)."""
    d = CFG.toml.get("storylane", {})
    directory = ROOT / d.get("dir", "evidence/storylane")
    out = {}
    for f in sorted(glob.glob(str(directory / "*.drive.json"))):
        drive = json.loads(Path(f).read_text())
        steps_p = Path(f.replace(".drive.", ".steps."))
        steps = json.loads(steps_p.read_text()) if steps_p.is_file() else {}
        out[drive["slug"]] = {
            "slug": drive["slug"],
            "url": drive["demo_url"],
            "steps": len(drive["steps"]),
            "clicks": drive.get("clicks", 0),
            "title": steps.get("hub_title", drive["slug"]),
        }
    for slug, x in d.get("demo", {}).items():
        out.setdefault(
            slug,
            {
                "slug": slug,
                "url": x["url"],
                "steps": x.get("steps", 0),
                "clicks": x.get("clicks", 0),
                "title": x.get("title", slug),
            },
        )
    return out


@cache
def frame_records() -> dict:
    """frame stem -> the judged record (a later pass over a picked clip wins over a first pass over a whole video)."""
    out = {}
    for d in CFG.toml.get("frames_records", []):
        for r in rd(d):
            out[Path(r["file"]).stem] = r
    return out


@cache
def web_records() -> dict:
    """image stem -> the classified website image record."""
    out = {}
    for d in CFG.toml.get("web_records", []):
        for r in rd(d):
            out[Path(r["file"]).stem] = r
    return out


def _fmt(tmpl: str, **kw) -> str:
    return tmpl.format_map(kw)


def _strip(cap: str, pat: str) -> str:
    if not pat:
        return (cap or "").strip()
    m = re.match(pat, cap or "", re.DOTALL)
    if not m:
        return (cap or "").strip()
    return (m.group(m.lastindex or 0) or "").strip()


def _label_of(src, r: dict, url: str, caption: str, demos: dict, slug: str) -> str:
    if src.label == "url":
        return re.sub(r"^https?://(www\.)?", "", url)
    if src.label == "caption":
        return caption
    if src.label == "demo":
        x = demos.get(slug, {})
        steps = r.get("_steps") or ""
        return (
            f"{x.get('title', slug)} tour, step {steps.replace(',', ', ')}"
            if steps
            else x.get("title", slug)
        )
    return ""


def _origin_of(src, key: str, url: str) -> tuple[str, Rule | None]:
    for rule in src.rules:
        if rule.matches(key, url):
            return rule.origin, rule
    return src.origin, None


@cache
def pictures() -> dict:
    """picture key -> picture: {key, origin, path, caption, url, label, pack_path}. `pack_path` is how the pack cites it."""
    out, demos = {}, tour_demos()

    for src in CFG.pictures:
        if src.kind == "records":
            for r in rd(src.dir):
                key = _fmt(
                    src.key,
                    id=r.get("id", ""),
                    file=r.get("file", ""),
                    stem=Path(r.get("file", "")).stem,
                )
                if src.match and not re.fullmatch(src.match, key):
                    continue
                url = r.get("url") or ""
                origin, rule = _origin_of(src, key, url)
                caption = _strip(r.get("caption") or "", src.caption_strip)
                entry = {
                    "key": key,
                    "origin": origin,
                    "path": ROOT / r["file"],
                    "file": r["file"],
                    "caption": caption,
                    "url": url,
                    "w": r.get("width") or 0,
                    "h": r.get("height") or 0,
                }
                if rule is not None and rule.demo:
                    slug = key[
                        len(rule.prefix) : len(key) - len(rule.suffix)
                        if rule.suffix
                        else None
                    ].rstrip("-")
                    m = re.match(r"(.+)-(\d+)$", slug)
                    entry["demo"] = m.group(1) if m else slug
                    entry["_steps"] = m.group(2) if m else ""
                    entry["url"] = entry["url"] or demos.get(entry["demo"], {}).get(
                        "url", ""
                    )
                entry["label"] = _label_of(
                    src,
                    {**r, "_steps": entry.get("_steps", "")},
                    url,
                    caption,
                    demos,
                    entry.get("demo", ""),
                )
                assert entry["path"].is_file(), f"picture {key}: no file {r['file']}"
                out[key] = entry

        elif src.kind == "web":
            recs = web_records() if src.records else {}
            directory = ROOT / src.dir
            for p in sorted(directory.glob(src.glob or "*")):
                stem = p.stem
                if src.match and not re.fullmatch(src.match, stem):
                    continue
                key = _fmt(src.key, stem=stem, id=stem)
                rec = recs.get(stem) or recs.get(stem.split("-", 1)[-1])
                assert rec, f"{p.name}: not a classified website image"
                origin, _ = _origin_of(src, key, rec.get("url", ""))
                entry = {
                    "key": key,
                    "origin": origin,
                    "path": p,
                    "file": CFG.rel(p),
                    "caption": "",
                    "url": rec["url"],
                    "w": 0,
                    "h": 0,
                }
                entry["label"] = _label_of(src, rec, rec["url"], "", demos, "")
                entry["pack_path"] = CFG.rel(p)
                out[key] = entry

        elif src.kind == "frames":
            vo, recs = video_origin(), frame_records()
            stems = {}
            for name in src.dirs:
                for q in (ROOT / name).glob("*.jpg"):
                    m = re.fullmatch(r"(?:frame-)?(.+)-(\d+)", q.stem)
                    if m and _fig_vid(m.group(1)) in vo:
                        stems.setdefault(f"{m.group(1)}-{m.group(2)}", q)
            for stem, p in sorted(stems.items()):
                m = re.fullmatch(r"(?:frame-)?(.+)-(\d+)", stem)
                vid, digits = m.group(1), m.group(2)
                t = int(digits) / 10
                key = _fmt(src.key, stem=stem, id=stem)
                origin, _ = _origin_of(src, key, "")
                origin = vo[
                    vid
                ]  # a frame's origin is its video's, never the source's default
                url = (
                    f"https://www.youtube.com/watch?v={vid}"
                    if vo[vid] in ("video", "tp")
                    else ""
                )
                link = f"{url}&t={int(t)}s" if url else ""
                entry = {
                    "key": key,
                    "origin": origin,
                    "path": p,
                    "file": CFG.rel(p),
                    "caption": "",
                    "t": t,
                    "vid": vid,
                    "video": url,
                    "url": link or url,
                    "w": 0,
                    "h": 0,
                    "rec": recs.get(stem),
                    "label": "",
                }
                entry["pack_path"] = (
                    _fmt(src.pack_path, stem=stem) if src.pack_path else CFG.rel(p)
                )
                out[key] = entry

        elif src.kind == "extra":
            for path, x in CFG.toml.get("picture_extra", {}).items():
                p = ROOT / path
                assert p.is_file(), f"picture_extra {path} is not on disk"
                out[x.get("key", p.stem)] = {
                    "key": x.get("key", p.stem),
                    "origin": x["origin"],
                    "path": p,
                    "file": path,
                    "caption": x.get("caption") or "",
                    "url": x.get("url", ""),
                    "w": 0,
                    "h": 0,
                    "label": x.get(
                        "label", re.sub(r"^https?://(www\.)?", "", x.get("url", ""))
                    ),
                }
    for k, p in out.items():
        p.setdefault("pack_path", p.get("file") or CFG.rel(p["path"]))
        if p["origin"] not in CFG.picture_kind:
            raise SiteError(
                f"picture {k}: origin {p['origin']!r} has no [stamp.picture] kind"
            )
    return out


def _fig_vid(v: str) -> str:
    # a stem's video part is an 11-character YouTube id in this kit's sources; anything else is not a frame
    return v if re.fullmatch(r"[A-Za-z0-9_-]{11}", v) else ""


def pic_key_of_path(path: str) -> str | None:
    """A path as the pack writes it -> the picture key."""
    pics = pictures()
    p = path.strip()
    for k, pic in pics.items():
        if pic.get("pack_path") == p or pic.get("file") == p:
            return k
    return None


# ---------------------------------------------------------------- best moments
@cache
def picks() -> list[dict]:
    """The best frames of the picks files, one dict each (a frame picked twice has both reasons in `fors`).
    Asserted: the origin agrees with the source lists, the deep link is the video at the frame time, the frame time lies inside
    the clip, and the frame is on disk."""
    vo = video_origin()
    cfg = CFG.picks
    files = cfg.get("files", ["best.jsonl", "best-hw.jsonl"])
    origins = cfg.get("origin", {"vendor": "video", "third_party": "tp"})
    dirs = cfg.get("frames", ["out/replicate/img", "evidence/moments.frames/img"])
    out, by_id = [], {}
    for fn in files:
        p = E / fn if not Path(fn).is_absolute() else Path(fn)
        if not p.is_file():
            continue
        for r in read_jsonl(p):
            stem = Path(r["file"]).stem
            vid = _vid(r["source_video"])
            o = origins[r["origin"]]
            assert vo.get(vid) == o or not vo, (
                f"{fn} {stem}: origin {r['origin']} disagrees with the source lists"
            )
            if "youtube.com" in r["source_video"]:
                assert r["link"] == f"{r['source_video']}&t={int(r['t_seconds'])}s", (
                    f"{fn} {stem}: the deep link is not the video at the frame time"
                )
            assert r["clip_start_s"] <= r["t_seconds"] <= r["clip_end_s"], (
                f"{fn} {stem}: the frame lies outside its clip"
            )
            frame = next(
                (
                    ROOT / d / f"{pre}{stem}.jpg"
                    for d in dirs
                    for pre in ("frame-", "")
                    if (ROOT / d / f"{pre}{stem}.jpg").is_file()
                ),
                None,
            )
            assert frame, f"{fn} {stem}: no frame on disk in {dirs}"
            why = {"by": r["by"], "value": r["value"], "rank": r["rank"]}
            if r["id"] in by_id:
                by_id[r["id"]]["fors"].append(why)
                continue
            key = _fmt(cfg.get("key", "fr-{stem}"), stem=stem)
            pk = {
                "id": r["id"],
                "key": key,
                "stem": stem,
                "frame": frame,
                "o": o,
                "video": r["source_video"],
                "vid": vid,
                "link": r["link"],
                "t": r["t_seconds"],
                "clip": (r["clip_start_s"], r["clip_end_s"]),
                "clip_conf": r.get("clip_confidence"),
                "score": r.get("score"),
                "ans": r["answers"],
                "clip_ans": r["clip_answers"],
                "flags": r["flags"],
                "fors": [why],
            }
            by_id[r["id"]] = pk
            out.append(pk)
    return out


@cache
def pick_by_key() -> dict:
    return {p["key"]: p for p in picks()}


# ---------------------------------------------------------------- patterns (the pack the site must agree with)
@cache
def patterns() -> list[dict]:
    p = OUT / CFG.toml.get("patterns", {}).get("file", "replicate/patterns.jsonl")
    if not p.is_file():
        p = OUT / "replicate" / "patterns.jsonl"
    rows = read_jsonl(p)
    cl, pics = claims(), pictures()
    for r in rows:
        for i in r["why_it_works"]:
            assert i in cl, f"pattern {r['id']}: claim {i} is not in the evidence"
        r["keys"] = []
        for s in r["screens"]:
            k = pic_key_of_path(s)
            assert k in pics, f"pattern {r['id']}: screen {s} is not a known picture"
            r["keys"].append(k)
    return rows


@cache
def pattern_ids() -> set:
    return {p["id"] for p in patterns()}


# ---------------------------------------------------------------- content, collisions, the map: every id asserted against the evidence
def _check_ids(where: str, ids) -> None:
    cl = claims()
    for i in ids:
        assert i in cl, f"{where}: claim {i} is not in the evidence"


def refs(text: str) -> tuple[list[str], list[str]]:
    """Claim ids and picture keys a piece of text cites ([c:id], [p:key])."""
    return CL_RE.findall(text or ""), PIC_RE.findall(text or "")


@cache
def gap_ids() -> set:
    return {g["id"] for g in content().get("gap", [])}


@cache
def collisions() -> dict:
    """The collision cards: every claim id and every picture asserted, every quote verbatim from its claim."""
    if not CFG.collisions_path:
        return {"card": [], "intro": ""}
    d = CFG.read_toml(CFG.collisions_path, "collisions")
    cl, pics = claims(), pictures()
    for c in d.get("card", []):
        parts = c["left"] + c["right"] + [c["lever"]]
        for part in parts:
            _check_ids(f"collision {c['id']}", part.get("claims", []))
            assert bool(part.get("claims")) or part.get("read"), (
                f"collision {c['id']}: a part with no claim must be marked read = true"
            )
            assert not part.get("read") or part.get("read_note"), (
                f"collision {c['id']}: a read part needs a read_note"
            )
        _check_ids(f"collision {c['id']}", c.get("object_claims", []))
        q = c["quote"]
        assert q["claim"] in cl, (
            f"collision {c['id']}: quote claim {q['claim']} is not in the evidence"
        )
        assert norm(q["text"]) in norm(cl[q["claim"]]["quote"]), (
            f"collision {c['id']}: the quote is not verbatim from {q['claim']}"
        )
        for k in c["pictures"]:
            assert k in pics, f"collision {c['id']}: picture {k} is not a known picture"
        g = c["lever"].get("gap_ref")
        assert not c["lever"].get("gap") or g in gap_ids(), (
            f"collision {c['id']}: gap_ref {g!r} is not a gap id of content.toml"
        )
    return d


@cache
def handoffs() -> dict:
    """The interaction map. Asserted here: unique ids, numbers 1..N, both ends and every port exist, kinds and claims and pictures and
    stages and patterns exist, `screen` agrees with the origins of its pictures, a read hand-off says why and names its gap."""
    if not CFG.map_path:
        return {"handoff": [], "node": [], "zone": []}
    d = CFG.read_toml(CFG.map_path, "map")
    claims()
    pics = pictures()
    blks = {b["id"] for b in blocks()}
    zones = {z["id"] for z in d["zone"]}
    nodes = {n["id"]: n for n in d["node"]}
    assert len(nodes) == len(d["node"]), "map.toml: a node id repeats"
    for n in d["node"]:
        assert n["zone"] in zones, f"node {n['id']}: unknown zone {n['zone']}"
        assert n["kind"] in ("person", "system"), f"node {n['id']}: kind"
        assert not n.get("users") or n["kind"] == "system", (
            f"node {n['id']}: only a system has users"
        )
        for u in n.get("users", []):
            assert u in nodes and nodes[u]["kind"] == "person", (
                f"node {n['id']}: user {u} is not a person"
            )
    assert [h["n"] for h in d["handoff"]] == list(range(1, len(d["handoff"]) + 1)), (
        "map.toml: hand-off numbers must run 1..N in order"
    )
    pat = pattern_ids()
    steps = {(s["flow"], s["n"]) for s in content().get("step", [])}
    off = CFG.toml.get("stages", {}).get("offaxis", "offaxis")
    for h in d["handoff"]:
        w = f"hand-off {h['n']}"
        assert h["kind"] in "PMIXT" and len(h["kind"]) == 1, f"{w}: kind {h['kind']}"
        assert h["from"] in nodes and h["to"] in nodes, f"{w}: unknown end"
        assert h["screen"] in ("live", "drawing", "text", "none"), (
            f"{w}: screen {h['screen']}"
        )
        txt = " ".join(h[k] for k in ("passes", "travels", "hurts") if h.get(k))
        ids = CL_RE.findall(txt) + h.get("claims", [])
        assert ids, f"{w}: no claim id"
        _check_ids(w, ids)
        for k in h.get("screens", []):
            assert k in pics, f"{w}: unknown picture {k}"
        kinds = {pics[k]["origin"] for k in h.get("screens", [])}
        drawing_origins = set(CFG.toml.get("map", {}).get("drawing_origins", ["web"]))
        if h["screen"] in ("none", "text"):
            assert not h.get("screens"), (
                f"{w}: screen = {h['screen']} but pictures are listed"
            )
            assert h["screen"] == "text" or h.get("gap"), (
                f"{w}: screen = none needs the gap it comes from"
            )
        elif h["screen"] == "drawing":
            assert kinds and kinds <= drawing_origins, (
                f"{w}: screen = drawing needs website drawings only"
            )
        else:
            assert kinds - drawing_origins, (
                f"{w}: screen = live needs a tour, page or frame picture"
            )
        for s in h.get("stages", []):
            assert s in blks or s == off, f"{w}: unknown stage {s}"
        for p in h.get("patterns", []):
            assert p in pat, f"{w}: unknown pattern {p}"
        for s in h.get("steps", []):
            f, n = s.split(":")
            assert (f, int(n)) in steps, f"{w}: unknown step {s}"
        assert not h.get("read") or (h.get("read_note") and h.get("gap")), (
            f"{w}: a read hand-off needs read_note and gap"
        )
        assert not h.get("gap") or h["gap"] in gap_ids(), (
            f"{w}: gap {h.get('gap')!r} is not a gap id of content.toml"
        )
        assert h.get("legs"), f"{w}: no legs"
        for lg in h["legs"]:
            for end in (lg["a"], lg["b"]):
                nid, _, port = end.partition(".")
                assert nid in nodes and re.fullmatch(
                    r"[lrtb](@(0|1|0?\.\d+))?", port
                ), f"{w}: bad port {end}"
            assert all(
                len(p) == 2 and all(isinstance(v, (int, float)) for v in p)
                for p in lg.get("pts", [])
            ), f"{w}: bad pts"
            assert isinstance(lg.get("via", 0), (int, float)), f"{w}: bad via"
    return d


@cache
def step_index() -> dict:
    return {(s["flow"], s["n"]): s for s in content().get("step", [])}


def check_content() -> bool:
    """Assert every id the content cites: claims, pictures, stages, patterns. Called by the builders and the checker."""
    c, pics = content(), pictures()
    blks, off = (
        {b["id"] for b in blocks()},
        CFG.toml.get("stages", {}).get("offaxis", "offaxis"),
    )
    keys = {f["key"] for f in c.get("flow", [])}
    seen = set()
    for s in c.get("step", []):
        w = f"step {s['flow']}:{s['n']}"
        assert s["flow"] in keys, f"{w}: unknown flow"
        assert (s["flow"], s["n"]) not in seen, f"{w}: twice"
        seen.add((s["flow"], s["n"]))
        assert s["stage"] in blks or s["stage"] == off, (
            f"{w}: unknown stage {s['stage']}"
        )
        assert not s.get("gap") or s["gap"] in gap_ids(), (
            f"{w}: gap {s.get('gap')!r} is not a gap id"
        )
        _check_ids(w, s.get("claims", []) + CL_RE.findall(s.get("lead", "")))
        assert s.get("claims") or CL_RE.findall(s.get("lead", "")), f"{w}: no claim id"
        for k in s.get("screens", []):
            assert k in pics, f"{w}: unknown picture {k}"
        for p in s.get("patterns", []):
            assert p in pattern_ids(), f"{w}: unknown pattern {p}"
    for k in keys:
        assert any(f == k for f, _ in seen), f"flow {k}: no steps"
    for f in c.get("flow", []):
        assert not f.get("gap") or f["gap"] in gap_ids(), (
            f"flow {f['key']}: gap {f['gap']!r} is not a gap id"
        )
    for sect, rows in c.items():
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            continue
        for row in rows:
            _check_ids(
                f"{sect} {str(row.get('id', row.get('title', '')))[:30]}",
                row.get("claims", [])
                + CL_RE.findall(
                    " ".join(str(v) for v in row.values() if isinstance(v, str))
                ),
            )
            for k in row.get("pictures", []) + (
                [row["picture"]] if row.get("picture") else []
            ):
                assert k in pics, f"{sect}: unknown picture {k}"
    for section in c.get("section", []):
        _check_ids(
            f"section {section.get('title', '')[:30]}", section.get("claims", [])
        )
        for k in section.get("pictures", []):
            assert k in pics, f"section: unknown picture {k}"
    return True

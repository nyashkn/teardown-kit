"""Every count the pages show, counted from the evidence once (`artifact/data.json` when written).

Nothing is typed by hand: stages, flows, quotes, sources, videos, the moments funnel, the decisions and the map are read here,
and the site's check re-derives the numbers it can from the same files. A page that shows a number reads it from this dict.
"""

from __future__ import annotations

import collections
import json
import re
from functools import cache
from pathlib import Path

from . import decisions as dc
from . import evidence as ev


def _zero() -> dict:
    return {o: 0 for o in ev.ORIGINS}


def by_origin(items, origin) -> dict:
    out = _zero()
    for x in items:
        k = origin(x)
        out[k] = out.get(k, 0) + 1
    return out


def _moments_cfg() -> dict:
    return ev.CFG.toml.get("moments", {})


def _usage_row(rel: str | None) -> dict:
    if not rel or not (ev.E / rel).is_file():
        return {"calls": 0, "cost": 0.0}
    t = [
        v
        for run in json.loads((ev.E / rel).read_text())
        for v in run["totals"].values()
    ]
    return {
        "calls": sum(x["calls"] for x in t),
        "cost": sum(x.get("cost_usd") or 0 for x in t),
    }


@cache
def moments() -> dict:
    cfg = _moments_cfg()
    clips = [r for d in cfg.get("clips", ["moments"]) for r in ev.rd(d)]
    frames_judged = [
        r
        for f in cfg.get("frames_judged", [])
        if (ev.E / f).is_file()
        for r in ev.read_jsonl(ev.E / f)
    ]
    origin_map = ev.CFG.picks.get("origin", {"vendor": "video", "third_party": "tp"})
    picks = ev.picks()
    videos = [v for v in ev.video_info().values() if v["origin"] in ev.ORIGINS]
    out = {
        "videos": len({r["source_video"] for r in clips}) if clips else len(videos),
        "clips": len(clips),
        "clips_by_origin": by_origin(clips, lambda r: origin_map[r["origin"]]),
        "frames_judged": len(frames_judged),
        "picks": len(picks),
        "picks_by_origin": by_origin(picks, lambda p: p["o"]),
        "flagged": sum(1 for p in picks if p["flags"]),
        "ui_clips": sum(
            1
            for r in clips
            if r.get("answers", {}).get("screen", {}).get("value")
            not in ("slide_presenter_or_non_product", "blank_loading_or_error_page")
        ),
        "by_screen": dict(
            collections.Counter(
                r["answers"]["screen"]["value"]
                for r in clips
                if r.get("answers", {}).get("screen")
            )
        ),
    }
    return out


@cache
def moments_cost() -> dict:
    u = _moments_cfg().get("usage", {})
    keys = ("clips", "frames", "frames_3p", "images", "screens")
    return {k: _usage_row(u.get(k)) for k in keys}


@cache
def usage() -> list[dict]:
    out = collections.defaultdict(lambda: {"calls": 0, "cost": 0.0, "dirs": []})
    for f in sorted(ev.E.glob("*/usage.json")):
        if f.parent.name.startswith("moments"):
            continue
        for run in json.loads(f.read_text()):
            for t in run["totals"].values():
                u = out[(run["stage"], run["provider"].split("@")[0])]
                u["calls"] += t["calls"]
                u["cost"] += t.get("cost_usd") or 0
            out[(run["stage"], run["provider"].split("@")[0])]["dirs"].append(
                f.parent.name
            )
    return [{"stage": k[0], "provider": k[1], **v} for k, v in sorted(out.items())]


@cache
def quotes() -> dict:
    """Quote grounding per origin: how many claims were re-checked against their source file, and how many were not found there."""
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    out = {}
    for o in ev.ORIGINS:
        cs = [c for c in ev.claims().values() if c["origin"] == o]
        texts = {}
        for c in cs:
            p = ev.ROOT / c["source_file"]
            if p.is_file() and c["source_file"] not in texts:
                texts[c["source_file"]] = norm(p.read_text(errors="ignore"))
        checked = [c for c in cs if c["source_file"] in texts]
        out[o] = {
            "claims": len(cs),
            "checked": len(checked),
            "ungrounded": sum(
                1 for c in checked if norm(c["quote"]) not in texts[c["source_file"]]
            ),
        }
    return out


@cache
def build() -> dict:
    """The data dict every page reads; `write()` puts it in out/data.json for the record."""
    ev.check_content()
    dc.check_pack()
    C, BL, CONT, PICS = ev.claims(), ev.blocks(), ev.content(), ev.pictures()
    HO, COLL, DEC, PAT = ev.handoffs(), ev.collisions(), dc.rows(), ev.patterns()
    off = ev.CFG.toml.get("stages", {}).get("offaxis", "offaxis")

    stage = {b["id"]: _zero() for b in BL} | {"unmapped": _zero(), "unstaged": _zero()}
    for c in C.values():
        stage.setdefault(c["stage"], _zero())[c["origin"]] += 1
    examples = {}
    for b in BL:
        for o in ev.ORIGINS:
            cs = [c for c in C.values() if c["stage"] == b["id"] and c["origin"] == o]
            if cs:
                examples.setdefault(b["id"], {})[o] = max(
                    cs, key=lambda c: (float(c["conf"] or 0), -len(c["id"]), c["id"])
                )["id"]
    step_by_stage = collections.Counter(s["stage"] for s in CONT.get("step", []))
    dec_by_stage = collections.Counter(r["stage"] for r in DEC)
    ho_by_stage = collections.Counter(
        s for h in HO["handoff"] for s in h.get("stages", [])
    )

    flows = {}
    for f in CONT.get("flow", []):
        steps = [s for s in CONT.get("step", []) if s["flow"] == f["key"]]
        ids = sorted(
            {
                i
                for s in steps
                for i in s.get("claims", []) + ev.CL_RE.findall(s.get("lead", ""))
            }
        )
        flows[f["key"]] = {
            "label": f["label"],
            "page": f.get("page", f["key"] + ".html"),
            "steps": len(steps),
            "claims": by_origin(ids, lambda i: C[i]["origin"]),
            "screens": len({k for s in steps for k in s.get("screens", [])}),
            "no_screen": sum(1 for s in steps if not s.get("screens")),
            "gaps": sorted({s["gap"] for s in steps if s.get("gap")}),
        }

    videos = sorted(
        ev.video_info().values(), key=lambda v: (v["origin"] != "video", v["title"])
    )
    src_cfg = ev.CFG.toml.get("sources", {})
    sources = [s for d in src_cfg.get("vendor", ["sources"]) for s in ev.rd(d)]
    sources3 = [s for d in src_cfg.get("third_party", ["sources-3p"]) for s in ev.rd(d)]
    demos = ev.tour_demos()
    claims_by_origin = by_origin(C.values(), lambda c: c["origin"])
    dashed = sum(1 for h in HO["handoff"] if h["screen"] == "none")
    on_axis = {o: sum(stage[b["id"]][o] for b in BL) for o in ev.ORIGINS}
    data = {
        "as_of": CONT["site"].get("as_of", ""),
        "axis": ev.axis(),
        "totals": {
            "claims": claims_by_origin,
            "claims_all": sum(claims_by_origin.values()),
            "on_axis": on_axis,
            "off_axis": stage["unmapped"],
            "unstaged": stage["unstaged"],
            "pages": {
                "read": sum(1 for s in sources if not s.get("gap")),
                "gaps": sum(1 for s in sources if s.get("gap")),
                "third_party": sum(1 for s in sources3 if not s.get("gap")),
            },
            "videos": by_origin(videos, lambda v: v["origin"]),
            "tours": {
                "demos": len(demos),
                "steps": sum(d["steps"] for d in demos.values()),
                "clicks": sum(d["clicks"] for d in demos.values()),
            },
            "pictures": dict(collections.Counter(p["origin"] for p in PICS.values())),
            "pictures_all": len(PICS),
            "steps": len(CONT.get("step", [])),
            "patterns": len(PAT),
            "decisions": len(DEC),
            "collisions": len(COLL.get("card", [])),
            "gaps": len(CONT.get("gap", [])),
            "handoffs": len(HO["handoff"]),
            "dashed": dashed,
            "read_handoffs": sum(1 for h in HO["handoff"] if h.get("read")),
            "text_handoffs": sum(1 for h in HO["handoff"] if h["screen"] == "text"),
            "people": sum(1 for n in HO["node"] if n["kind"] == "person"),
            "systems": sum(1 for n in HO["node"] if n["kind"] == "system"),
        },
        "blocks": [
            {
                **b,
                "claims": stage[b["id"]],
                "examples": examples.get(b["id"], {}),
                "steps": step_by_stage.get(b["id"], 0),
                "decisions": dec_by_stage.get(b["id"], 0),
                "handoffs": ho_by_stage.get(b["id"], 0),
            }
            for b in BL
        ],
        "unmapped": stage["unmapped"],
        "unstaged": stage["unstaged"],
        "steps_offaxis": step_by_stage.get(off, 0),
        "decisions_offaxis": dec_by_stage.get(off, 0),
        "handoffs_offaxis": ho_by_stage.get(off, 0),
        "flows": flows,
        "gates": ev.gates(),
        "quotes": quotes(),
        "videos": videos,
        "moments": moments(),
        "moments_cost": moments_cost(),
        "usage": usage(),
        "decisions": {
            "by_lens": dict(collections.Counter(r["lens"] for r in DEC)),
            "by_actor": dict(collections.Counter(r["actor"] for r in DEC)),
            "by_screen": dict(collections.Counter(r["screen"] for r in DEC)),
            "result_share": sum(1 for r in DEC if r["screen"] in dc.RESULT_SCREENS)
            / max(1, len(DEC)),
            "new_terms": sum(1 for r in DEC if r["term_new"]),
            "ui_only": sum(1 for r in DEC if r["seen"] == "ui-string"),
            "stated": sum(1 for r in DEC if r["why_basis"] != "OUR READ"),
        },
    }
    return data


def write(path: Path | None = None) -> dict:
    data = build()
    p = path or ev.CFG.out / "data.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1))
    return data

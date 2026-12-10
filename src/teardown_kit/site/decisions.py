"""Design decisions: the catalogue of micro-level UI/UX choices, from `<site>/decisions.toml`.

One row per decision: a region of a picture (`box`, percent of the picture, or absent when the choice is seen only in UI text),
the element, what it communicates, why it likely works (OUR READ unless claims state the reason), the lens term it matches from
the kit's `lenses/*.yml` (only where the definition truly fits; otherwise a new term with a one-line definition), the actor, the
linked patterns, stage and map hand-offs, and a `<owner> version`.

The actor, screen and element vocabularies are the subject's; `site.toml [decisions]` declares them and their labels. The kit's
defaults are a general ed-tech set, so a subject can ship without declaring any.
"""

from __future__ import annotations

import json
from functools import cache

import yaml

from . import evidence as ev
from .config import SiteError

DEFAULTS = {
    "actors": {
        "learner": "Learner",
        "teacher": "Teacher",
        "marker": "Marker",
        "institution": "Institution",
        "vendor": "Vendor",
        "admin": "Admin",
    },
    "screens": {
        "feedback": "Feedback",
        "result": "Result",
        "setup": "Setup",
        "capture": "Capture",
    },
    "elements": {
        "anchor": "Anchor",
        "badge": "Badge",
        "chart": "Chart",
        "chip": "Chip",
        "colour": "Colour",
        "confidence-display": "Confidence display",
        "control": "Control",
        "copy": "Copy",
        "default": "Default",
        "empty-state": "Empty state",
        "notification": "Notification",
        "ordering": "Ordering",
        "override": "Undo or override",
        "progress-cue": "Progress cue",
        "scale": "Scale",
        "threshold": "Threshold",
    },
    "seen": {"screen": "On a screen", "ui-string": "UI text only"},
    "result_screens": ["feedback", "result"],
    "min_rows": 1,
    "max_rows": 10_000,
    "min_result_share": 0.0,
}


def _cfg() -> dict:
    return {k: ev.CFG.decisions_cfg.get(k, v) for k, v in DEFAULTS.items()} | {
        k: v for k, v in ev.CFG.decisions_cfg.items() if k not in DEFAULTS
    }


ACTORS = _cfg()["actors"]
SCREENS = _cfg()["screens"]
ELEMENTS = _cfg()["elements"]
SEEN = _cfg()["seen"]
RESULT_SCREENS = set(_cfg()["result_screens"])
MIN_ROWS, MAX_ROWS, MIN_RESULT_SHARE = (
    _cfg()["min_rows"],
    _cfg()["max_rows"],
    _cfg()["min_result_share"],
)


@cache
def lens_terms() -> dict:
    """'<lens file>:<id>' -> {file, id, name, definition} for every term of the kit's lenses."""
    out = {}
    for f in sorted(ev.CFG.lens_dir.glob("*.yml")):
        d = yaml.safe_load(f.read_text())
        for t in d.get("terms", []):
            out[f"{d.get('lens', f.stem)}:{t['id']}"] = {
                "file": f.stem,
                "id": t["id"],
                "name": t["name"],
                "definition": " ".join(t["definition"].split()),
            }
    return out


@cache
def lenses() -> dict:
    """lens id -> its display label: [decisions.lens_label] overrides, else the lens file's title's first phrase."""
    out = {
        f.stem: f.stem.replace("-", " ").capitalize()
        for f in ev.CFG.lens_dir.glob("*.yml")
    }
    for f in ev.CFG.lens_dir.glob("*.yml"):
        d = yaml.safe_load(f.read_text())
        out[d.get("lens", f.stem)] = d.get("short_title") or out[d.get("lens", f.stem)]
    out.update(ev.CFG.decisions_cfg.get("lens_label", {}))
    for pid in ev.pattern_ids():
        lens = next((r["lens"] for r in ev.patterns() if r["id"] == pid), None)
        if lens:
            out.setdefault(lens, lens.replace("-", " ").capitalize())
    return out


def pic_path(key: str) -> str:
    """The subject-relative path of the picture a decision rests on (the file the site shows)."""
    return ev.CFG.rel(ev.pictures()[key]["path"])


def basis(why_claims: list[str]) -> str:
    """What the 'why' rests on: STATED for vendor claims, THIRD-PARTY for the rest, both when mixed, OUR READ when no claim states the reason."""
    if not why_claims:
        return "OUR READ"
    origins = {ev.claims()[i]["origin"] for i in why_claims}
    kinds = {ev.CFG.claim_kind[o] for o in origins}
    vend, tp = "stated" in kinds, "tp" in kinds
    return (
        "STATED + THIRD-PARTY"
        if vend and tp
        else "THIRD-PARTY"
        if tp
        else "STATED"
        if vend
        else "OUR READ"
    )


@cache
def source() -> list[dict]:
    """decisions.toml with every id asserted: picture, box, claims, lens term, patterns, stage; counts and the share on result and feedback screens."""
    if not ev.CFG.decisions_path:
        return []
    d = ev.CFG.read_toml(ev.CFG.decisions_path, "decisions")["decision"]
    cl, pics, terms, pat = ev.claims(), ev.pictures(), lens_terms(), ev.pattern_ids()
    blks, off = (
        {b["id"] for b in ev.blocks()},
        ev.CFG.toml.get("stages", {}).get("offaxis", "offaxis"),
    )
    n_ho = len(ev.handoffs()["handoff"])
    assert [x["id"] for x in d] == [f"D{i:02d}" for i in range(1, len(d) + 1)], (
        "decisions.toml: ids must run D01..Dnn in order"
    )
    assert MIN_ROWS <= len(d) <= MAX_ROWS, (
        f"decisions.toml: {len(d)} decisions, expected {MIN_ROWS} to {MAX_ROWS}"
    )
    for x in d:
        w = x["id"]
        assert x["pic"] in pics, f"{w}: unknown picture {x['pic']}"
        box = x.get("box")
        assert x.get("seen", "screen") in SEEN, f"{w}: seen"
        assert (x.get("seen", "screen") == "ui-string") == (not box), (
            f"{w}: a decision seen only in UI text has no box, and every other has one"
        )
        if box:
            bx, by, bw, bh = box
            assert (
                len(box) == 4
                and bw >= 1.5
                and bh >= 1.5
                and bx >= 0
                and by >= 0
                and bx + bw <= 100.01
                and by + bh <= 100.01
            ), f"{w}: box {box} is outside the picture"
        assert x["element"] in ELEMENTS, f"{w}: element {x['element']}"
        assert x["lens"] in lenses(), f"{w}: lens {x['lens']}"
        assert x["actor"] in ACTORS, f"{w}: actor {x['actor']}"
        assert x["screen"] in SCREENS, f"{w}: screen {x['screen']}"
        for k in ("title", "what", "why", "kuze"):
            assert x[k].strip(), f"{w}: empty {k}"
        for i in x.get("claims", []) + x.get("why_claims", []):
            assert i in cl, f"{w}: claim {i} is not in the evidence"
        assert bool(x.get("term")) != bool(x.get("term_new")), (
            f"{w}: give exactly one of term and term_new"
        )
        if x.get("term"):
            assert x["term"] in terms, (
                f"{w}: lens term {x['term']} is not in the kit's lenses"
            )
        else:
            name, _, definition = x["term_new"].partition(": ")
            assert (
                name
                and definition
                and len(definition) <= 230
                and not x["term_new"].endswith(".")
            ), (
                f"{w}: term_new must be 'Name: one-line definition' without a final full stop"
            )
        for p in x.get("patterns", []):
            assert p in pat, f"{w}: unknown pattern {p}"
        assert x.get("stage", off) in blks or x.get("stage") == off, (
            f"{w}: unknown stage {x.get('stage')}"
        )
        assert all(
            isinstance(h, int) and 1 <= h <= n_ho for h in x.get("handoffs", [])
        ), f"{w}: handoffs {x.get('handoffs')} are not hand-off numbers of map.toml"
    share = sum(1 for x in d if x["screen"] in RESULT_SCREENS) / len(d)
    assert share >= MIN_RESULT_SHARE, (
        f"decisions.toml: only {share:.0%} of the decisions are on the result screens, expected {MIN_RESULT_SHARE:.0%}"
    )
    return d


@cache
def rows() -> list[dict]:
    """The site's rows, one dict per decision (the same fields the pack's decisions.jsonl would hold)."""
    terms, out = lens_terms(), []
    off = ev.CFG.toml.get("stages", {}).get("offaxis", "offaxis")
    for x in source():
        t = terms.get(x.get("term", ""))
        name, _, definition = x.get("term_new", "").partition(": ")
        out.append(
            {
                "id": x["id"],
                "title": x["title"],
                "lens": x["lens"],
                "actor": x["actor"],
                "screen": x["screen"],
                "element": x["element"],
                "seen": x.get("seen", "screen"),
                "pic": pic_path(x["pic"]),
                "pic_key": x["pic"],
                "box": x.get("box"),
                "what": x["what"],
                "why": x["why"],
                "why_basis": basis(x.get("why_claims", [])),
                "why_claims": x.get("why_claims", []),
                "claims": x.get("claims", []),
                "term": {
                    "lens": t["file"],
                    "id": t["id"],
                    "name": t["name"],
                    "definition": t["definition"],
                }
                if t
                else None,
                "term_new": None if t else {"name": name, "definition": definition},
                "patterns": x.get("patterns", []),
                "stage": x.get("stage", off),
                "handoffs": x.get("handoffs", []),
                "kuze": x["kuze"],
                "note": x.get("note", ""),
            }
        )
    return out


def jsonl_text() -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows())


def md_text() -> str:
    rs = rows()
    n = len(rs)
    by = lambda key: {
        k: sum(1 for r in rs if r[key] == k) for k in sorted({r[key] for r in rs})
    }
    line = lambda d, names: ", ".join(f"{names.get(k, k)} {v}" for k, v in d.items())
    n_new = sum(1 for r in rs if r["term_new"])
    n_res = sum(1 for r in rs if r["screen"] in RESULT_SCREENS)
    n_ui = sum(1 for r in rs if r["seen"] == "ui-string")
    site = ev.content()["site"]
    out = [
        "# Design decisions: the micro-level choices on the screens",
        "",
        (
            f"{n} decisions read off pictures the evidence already holds. Each names an element, a marked region, what it communicates, why it likely works, the lens "
            f"term it matches, the actor it serves, the linked patterns, stage and map hand-offs, and a {site.get('owner', 'our')} version. "
            "Source: `decisions.toml`; shown on the site's Decisions page."
        ),
        "",
        (
            f"Counts: by lens {line(by('lens'), lenses())}; by actor {line(by('actor'), ACTORS)}; by screen {line(by('screen'), SCREENS)}. "
            f"{n_res} of {n} ({n_res / n:.0%}) are on feedback or result screens. {n - n_new} match an existing lens term and {n_new} carry a new term. "
            f"{n_ui} are seen only in UI text and have no marked region."
        ),
        "",
    ]
    for r in rs:
        t = r["term"]
        term = (
            f"`{t['lens']}:{t['id']}` ({t['name']}): {t['definition']}"
            if t
            else f"new term, {r['term_new']['name']}: {r['term_new']['definition']}"
        )
        box = (
            "no marked region (seen only in UI text)"
            if not r["box"]
            else f"marked region x {r['box'][0]}%, y {r['box'][1]}%, width {r['box'][2]}%, height {r['box'][3]}%"
        )
        why = f"{r['why_basis']}" + (
            " " + " ".join(f"[c:{i}]" for i in r["why_claims"])
            if r["why_claims"]
            else ""
        )
        out += [
            f"### {r['id']} {r['title']}",
            "",
            f"Picture `{r['pic']}` ({r['pic_key']}), {box}.",
            "",
            f"- Element: {ELEMENTS[r['element']]}. Lens: {lenses()[r['lens']]}. Actor: {ACTORS[r['actor']]}. Screen: {SCREENS[r['screen']]}. Seen: {SEEN[r['seen']].lower()}.",
            f"- What it communicates: {r['what']}"
            + (" " + " ".join(f"[c:{i}]" for i in r["claims"]) if r["claims"] else ""),
            f"- Why it likely works ({why}): {r['why']}",
            f"- Lens term: {term}",
            f"- Patterns: {', '.join(r['patterns']) or 'none'}. Stage: {r['stage']}. Map hand-offs: {', '.join(map(str, r['handoffs'])) or 'none'}.",
            f"- {site.get('owner', 'Our')} version: {r['kuze']}",
        ]
        if r["note"]:
            out.append(f"- Note: {r['note']}")
        out.append("")
    return "\n".join(out)


def check_pack() -> bool:
    """When `site.toml [decisions] pack = true`, assert out/replicate/decisions.{jsonl,md} equal what this module builds."""
    if not ev.CFG.decisions_cfg.get("pack"):
        return True
    pack = ev.OUT / "replicate"
    try:
        assert (pack / "decisions.jsonl").read_text() == jsonl_text(), (
            "out/replicate/decisions.jsonl is out of date: rebuild the decisions pack"
        )
        assert (pack / "decisions.md").read_text() == md_text(), (
            "out/replicate/decisions.md is out of date: rebuild the decisions pack"
        )
    except FileNotFoundError as e:
        raise SiteError(
            f"{e.filename} is missing: rebuild the decisions pack or set [decisions] pack = false"
        ) from e
    return True

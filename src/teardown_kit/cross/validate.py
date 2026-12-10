"""Check the judgement files against the subjects' files: every reference resolves, every decision is in exactly one grid cell, every pattern is in
exactly one backlog row, every id and key the pages rely on exists. `problems()` returns one line per problem; `cross score|pack|site` refuse to
write anything while there is one, because a number built on an unresolved reference is worse than no number.
"""

from __future__ import annotations

from collections import defaultdict

from teardown_kit.cross import weights as wt
from teardown_kit.cross.analysis import Analysis

EFFORTS = ("S", "M", "L")


def problems(an: Analysis) -> list[str]:
    out: list[str] = []
    p, c = an.p, an.corpus
    job_ids = {j["id"] for j in an.jobs}
    try:
        wt.check(an.W, an.W, job_ids, p.order, an.fit_keys)
    except wt.WeightsError as e:
        out.append(str(e))
    for pid in an.presets:
        try:
            an.load_weights(preset=pid)
        except wt.WeightsError as e:
            out.append(f"preset {pid}: {e}")
    out += _portfolio(an)
    out += _jobs(an, job_ids)
    out += _grid(an, job_ids)
    out += _backlog(an, job_ids)
    out += _whitespace(an, job_ids)
    out += _pictures(an)
    out += [f"loader: {x}" for x in c.problems]
    return out


def _portfolio(an: Analysis) -> list[str]:
    p, out = an.p, []
    if p.headline_measure and p.headline_measure not in p.measures:
        out.append(
            f"portfolio.toml: headline_measure {p.headline_measure} is not a [[measure]]"
        )
    for m in p.measures.values():
        if not {"pattern", "text"} <= set(m):
            out.append(
                f"portfolio.toml: measure {m.get('id')} needs a pattern and a text"
            )
    for s in p.order:
        if not an.corpus.claims(s):
            out.append(
                f"subject {s}: no claims under {p.subject(s).cfg.get('claims', 'evidence/claims*')}"
            )
    return out


def _jobs(an: Analysis, job_ids: set[str]) -> list[str]:
    out = []
    rw = an.W["job"]["r_weight"]
    if not an.jobs:
        return ["jobs.toml has no [[job]]"]
    if len(job_ids) != len(an.jobs):
        out.append("jobs: duplicate ids")
    for j in an.jobs:
        for k in (
            "actor",
            "name",
            "situation",
            "outcome",
            "f",
            "p",
            "r",
            "f_why",
            "p_why",
            "r_why",
        ):
            if j.get(k) in ("", None):
                out.append(f"{j['id']}: missing {k}")
        if not (
            1 <= j.get("f", 0) <= 5
            and 1 <= j.get("p", 0) <= 5
            and str(j.get("r")) in rw
        ):
            out.append(
                f"{j['id']}: score out of range (f and p are 1 to 5, r is one of {sorted(rw)})"
            )
        for e in j.get("ev", []):
            if not (r := an.refs.resolve(e))["ok"]:
                out.append(f"{j['id']}: {r['problem']}")
        if not j.get("ev"):
            out.append(f"{j['id']}: no evidence rows")
    return out


def _grid(an: Analysis, job_ids: set[str]) -> list[str]:
    p, c, out = an.p, an.corpus, []
    if not an.grid:
        return ["grid.toml has no [[type]]"]
    present = c.available("decisions")
    seen = defaultdict(list)
    tids = [t["id"] for t in an.grid]
    if len(set(tids)) != len(tids):
        out.append("grid: duplicate type ids")
    if p.groups:
        out += [
            f"{t['id']}: group {t['group']} is not in portfolio.toml groups"
            for t in an.grid
            if t["group"] not in p.groups
        ]
    for t in an.grid:
        opt_keys = [o["key"] for o in t.get("options", [])]
        if not opt_keys:
            out.append(f"{t['id']}: no options")
        for j in t.get("jobs", []):
            if j not in job_ids:
                out.append(f"{t['id']}: unknown job {j}")
        for k in (
            "name",
            "group",
            "definition",
            "default",
            "test",
            *[n["field"] for n in p.type_notes],
        ):
            if not t.get(k):
                out.append(f"{t['id']}: missing {k}")
        for s, cell in t.get("cell", {}).items():
            if s not in p.order:
                out.append(f"{t['id']}: unknown product {s}")
                continue
            if s not in present:
                continue  # that product's decisions are not loaded (yet): its cells are skipped, not checked
            rows = {r["id"] for r in c.decisions(s)}
            if not cell.get("ids"):
                out.append(f"{t['id']}.{s}: no decision ids")
            for i in cell.get("ids", []):
                if i not in rows:
                    out.append(f"{t['id']}.{s}: decision {i} does not exist")
                seen[f"{s}:{i}"].append(t["id"])
            for o in cell.get("opts", []):
                if o not in opt_keys:
                    out.append(f"{t['id']}.{s}: option {o} is not defined")
            if not cell.get("text", "").strip():
                out.append(f"{t['id']}.{s}: empty text")
    for s in present:
        for r in c.decisions(s):
            key = f"{s}:{r['id']}"
            if key not in seen:
                out.append(f"decision {key} is in no grid cell")
            elif len(seen[key]) > 1:
                out.append(f"decision {key} is in {len(seen[key])} cells: {seen[key]}")
    return out


def _backlog(an: Analysis, job_ids: set[str]) -> list[str]:
    p, c, out = an.p, an.corpus, []
    if not an.backlog_raw:
        return ["backlog.toml has no [[item]]"]
    ids = [b["id"] for b in an.backlog_raw]
    if len(set(ids)) != len(ids):
        out.append("backlog: duplicate ids")
    seen = defaultdict(list)
    for b in an.backlog_raw:
        for k in ("title", "summary", "risks", "jobs", "sources", "fit"):
            if not b.get(k) and not (k == "fit" and not p.fit_parts):
                out.append(f"{b['id']}: missing {k}")
        for j in b.get("jobs", []):
            if j not in job_ids:
                out.append(f"{b['id']}: unknown job {j}")
        for s, pids in b.get("sources", {}).items():
            if s not in p.order:
                out.append(f"{b['id']}: unknown product {s}")
                continue
            have = {x["id"] for x in c.patterns(s)}
            for i in pids:
                if i not in have:
                    out.append(f"{b['id']}: pattern {s}:{i} does not exist")
                seen[f"{s}:{i}"].append(b["id"])
        for part in an.fit_keys:
            if b.get("fit", {}).get(part) not in (0, 1, 2):
                out.append(f"{b['id']}: fit {part} must be 0, 1 or 2")
        for k in ("effort_override", "effort_estimate"):
            if b.get(k) and b[k] not in EFFORTS:
                out.append(f"{b['id']}: {k} {b[k]} is not S, M or L")
        has_effort = any(
            x["effort"]
            for s, pids in b.get("sources", {}).items()
            if s in p.order
            for x in c.patterns(s)
            if x["id"] in pids
        )
        if (
            not b.get("effort_override")
            and not has_effort
            and not b.get("effort_estimate")
        ):
            out.append(
                f"{b['id']}: its sources carry no effort: give effort_estimate (and effort_why)"
            )
    for s in c.available("patterns"):
        for x in c.patterns(s):
            key = f"{s}:{x['id']}"
            if key not in seen:
                out.append(f"pattern {key} is in no backlog row")
            elif len(seen[key]) > 1:
                out.append(f"pattern {key} is in {len(seen[key])} backlog rows")
    return out


def _whitespace(an: Analysis, job_ids: set[str]) -> list[str]:
    out = []
    for w in an.whitespace_raw:
        for k in ("title", "kind", "who", "open", "served", "angle", "risk"):
            if not w.get(k):
                out.append(f"{w['id']}: missing {k}")
        for e in w.get("ev", []):
            if not (r := an.refs.resolve(e))["ok"]:
                out.append(f"{w['id']}: {r['problem']}")
        for j in w.get("jobs", []):
            if j not in job_ids:
                out.append(f"{w['id']}: unknown job {j}")
    return out


def _pictures(an: Analysis) -> list[str]:
    """Every picture a decision or a pattern shows has an origin rule (a picture no rule covers is an error, never a guess)."""
    out: dict[str, None] = {}
    c = an.corpus
    for s in an.p.order:
        root = an.p.subject(s).path
        shown = [("decision", lambda d=d: c.decision_stamp(d)) for d in c.decisions(s)]
        shown += [
            ("pattern", lambda s=s, sc=sc: c.picture_origin(s, sc))
            for x in c.patterns(s)
            for sc in x["screens"]
            if (root / sc).is_file()
        ]
        for _, rule in shown:
            try:
                rule()
            except ValueError as e:
                out[str(e)] = None
    return list(out)

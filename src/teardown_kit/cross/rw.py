"""The Re-weight page's data: the same loaders and formulas as the rest of the site, turned into one JSON blob (the site inlines it) and the
control list. `cross check` regenerates the blob and compares it with the page's, so the page's numbers cannot drift from the evidence.

Every control of the page is a path into weights.toml; labels and hints are generic and read the portfolio's own rubric text, and a
portfolio may reword any of them under `[control."<path>"]` in portfolio.toml.
"""

from __future__ import annotations

import copy

from teardown_kit.cross.analysis import Analysis

E_ROW = {
    "any": "any source",
    "three_claims": "3 or more claims",
    "third_party": "third-party",
    "two_products": "2 or more products",
    "observed_ui": "observed UI",
}


def _opts(pairs):
    return [{"value": v, "label": label} for v, label in pairs]


def controls(an: Analysis) -> list[dict]:
    """Every control: its weights path, kind, plain-words label and hint, the range the page enforces (the engine clamps to the same) and its URL code."""
    p, W = an.p, an.W
    P = p.product
    r_rubric = W["job"].get("r_rubric", {})
    G, F, V = "Scoring weights", "Filters", "Priority rules"
    c = [
        {
            "path": "job.pain_share",
            "kind": "range",
            "group": G,
            "label": "Pain against frequency",
            "hint": "0 counts only how often a job comes up; 1 counts only how much it hurts.",
            "min": 0,
            "max": 1,
            "step": 0.05,
            "short": "ps",
        }
    ]
    for lv in sorted(W["job"]["r_weight"], reverse=True):
        hint = (
            f"{P} relevance {lv}: {r_rubric[lv]}."
            if lv in r_rubric
            else f"Weight of the jobs scored {lv} for relevance."
        )
        c.append(
            {
                "path": f"job.r_weight.{lv}",
                "kind": "range",
                "group": G,
                "label": f"Relevance {lv} weight",
                "hint": hint,
                "min": 0,
                "max": 1.2,
                "step": 0.05,
                "short": f"r{lv}",
            }
        )
    c += [
        {"path": "item.breadth_bonus", "kind": "range", "group": G, "label": "Bonus for a further job", "hint": "Added to a row's job score for each job it serves beyond the first.", "min": 0, "max": 0.5, "step": 0.05, "short": "bb"},
        {"path": "item.breadth_cap", "kind": "range", "group": G, "label": "Breadth bonus cap", "hint": "The most the further jobs can add.", "min": 0, "max": 1, "step": 0.05, "short": "bc"},
        {"path": "item.e_exponent", "kind": "range", "group": G, "label": "Evidence strength", "hint": "1 counts evidence as it is; 2 squares it (strong evidence pulls away); 0 switches it off.", "min": 0, "max": 2, "step": 0.1, "short": "ee"},
        {"path": "item.convergence_step", "kind": "range", "group": G, "label": "Agreement bonus", "hint": "What each further product agreeing is worth: 0.5 adds half for every product beyond the first.", "min": 0, "max": 1, "step": 0.05, "short": "cs"},
        {"path": "item.effort_mode", "kind": "select", "group": G, "label": "Effort", "hint": "As today: effort blocks priority 1 and breaks ties. Divide: value x M / effort, so S counts double and L two-thirds. Ignore.", "options": _opts([("as-is", "As today"), ("divide", "Divide value by effort"), ("ignore", "Ignore effort")]), "short": "em"},
        {"path": "priority.p1_value", "kind": "range", "group": V, "label": "P1 from this value", "hint": "A row at or above this value can be copy first.", "min": 0, "max": 80, "step": 1, "short": "p1"},
        {"path": "priority.p2_value", "kind": "range", "group": V, "label": "P2 from this value", "hint": "Below the P1 rule, a row at or above this value is next.", "min": 0, "max": 60, "step": 1, "short": "p2"},
    ]  # fmt: skip
    if p.fit_parts:
        c += [
            {"path": "priority.min_fit_p1", "kind": "range", "group": V, "label": "P1 needs this fit", "hint": f"Fit total out of {p.fit_max} for a row to be copy first.", "min": 0, "max": p.fit_max, "step": 1, "short": "f1"},
            {"path": "priority.min_fit_p2", "kind": "range", "group": V, "label": "P2 needs this fit", "hint": "Below it a row is priority 3.", "min": 0, "max": p.fit_max, "step": 1, "short": "f2"},
        ]  # fmt: skip
        for i, f in enumerate(p.fit_parts):
            c.append({"path": f"priority.fit_min.{f['key']}", "kind": "select", "group": V, "label": f["label"], "hint": "Below the minimum, the row is priority 3.", "short": f"m{i}", "options": _opts([(0, "No minimum"), (1, "At least 1"), (2, "Fits as is (2)")])})  # fmt: skip
    c += [
        {"path": "view.order_by", "kind": "select", "group": F, "label": "Order", "hint": "Value: the backlog page's order. Priority: P1 rows first, then P2, then P3, each by value.", "options": _opts([("value", "By value"), ("priority", "By priority, then value")]), "short": "o"},
    ]  # fmt: skip
    if any(x["derived"] for s in p.order for x in an.corpus.patterns(s)):
        c.append(
            {
                "path": "filter.exclude_derived",
                "kind": "check",
                "group": F,
                "label": "Ignore sources derived from briefs",
                "hint": "Rescored without them: agreement and evidence count the sources that remain.",
                "short": "xd",
            }
        )
    c += [
        {"path": "filter.only_third_party", "kind": "check", "group": F, "label": "Only rows with third-party evidence", "hint": "Hides rows whose sources rest on vendor claims and vendor pictures alone.", "short": "x3"},
        {"path": "filter.only_observed_ui", "kind": "check", "group": F, "label": "Only rows with observed UI", "hint": "Hides rows built from website pictures and UI text alone.", "short": "xu"},
        {"path": "filter.products", "kind": "products", "group": F, "label": "Products counted", "hint": "Unticking a product rescores the rows without it (agreement and evidence), not only hides them."},
        {"path": "filter.effort", "kind": "effort", "group": F, "label": "Effort shown", "hint": "Hides rows after scoring."},
        {"path": "filter.lens", "kind": "lens", "group": F, "label": "Lens term", "hint": "Only rows whose decisions carry the term."},
    ]  # fmt: skip
    for x in c:
        x.update(p.cfg.get("control", {}).get(x["path"], {}))
    return c


def groups(an: Analysis) -> list[dict]:
    """What the breakdown popover reports as moved: each group of controls, recomputed on its own against the default."""
    rl = [f"job.r_weight.{lv}" for lv in sorted(an.W["job"]["r_weight"], reverse=True)]
    fit = (
        (
            ["priority.min_fit_p1", "priority.min_fit_p2"]
            + [f"priority.fit_min.{k}" for k in an.fit_keys]
        )
        if an.fit_keys
        else []
    )
    return [
        {"name": "Job importance", "paths": ["job_override"]},
        {"name": "Pain against frequency", "paths": ["job.pain_share"]},
        {"name": "Relevance weights", "paths": rl},
        {"name": "Breadth bonus", "paths": ["item.breadth_bonus", "item.breadth_cap"]},
        {"name": "Evidence strength", "paths": ["item.e_exponent"]},
        {"name": "Agreement bonus", "paths": ["item.convergence_step"]},
        {"name": "Effort", "paths": ["item.effort_mode"]},
        {"name": "Products counted", "paths": ["filter.products", "filter.exclude_derived"]},
        {"name": "Priority rules", "paths": ["priority.p1_value", "priority.p2_value", *fit]},
        {"name": "Row order", "paths": ["view.order_by"]},
    ]  # fmt: skip


def rows_json(an: Analysis) -> tuple[list[dict], list[str]]:
    """The backlog as the engine reads it (claims as indexes into one sorted list) and that list."""
    claims = sorted(
        {(s["p"], c) for b in an.base() for s in b["sources"] for c in s["claims"]}
    )
    ix = {k: i for i, k in enumerate(claims)}
    base = {b["id"]: b for b in an.base()}
    out = []
    for r in an.model()["backlog"]:
        b = base[r["id"]]
        src = [
            {
                "p": s["p"],
                "id": s["id"],
                "derived": s["derived"],
                "tp": s["tp"],
                "obs": s["obs"],
                "claims": [ix[(s["p"], c)] for c in s["claims"]],
                "lens": s["lens"],
            }
            for s in b["sources"]
        ]
        out.append({"id": r["id"], "title": r["title"], "jobs": r["jobs"], "effort": r["effort"], "fit": {**{k: r["fit"][k] for k in an.fit_keys}, "total": r["fit"]["total"]},
                    "sources": src, "lens": sorted({x for s in b["sources"] for x in s["lens"]}), "default": {"rank": r["rank"], "value": r["value"], "priority": r["priority"]}})  # fmt: skip
    return out, [f"{p}:{c}" for p, c in claims]


def types_json(an: Analysis) -> list[dict]:
    raw = {x["id"]: x for x in an.grid}
    out = []
    for t in an.model()["types"]:
        cells = []
        for s in an.p.order:
            c = t["cells"].get(s)
            if not c:
                continue
            fl = an.cell_flags(s, raw[t["id"]]["cell"][s]["ids"])
            cells.append(
                {
                    "p": s,
                    "n": fl["n"],
                    "tp": fl["tp"],
                    "obs": fl["obs"],
                    "opts": list(c["opts"]),
                    "lens": fl["lens"],
                }
            )
        out.append(
            {
                "id": t["id"],
                "name": t["name"],
                "jobs": t["jobs"],
                "cells": cells,
                "default": {
                    "rank": t["rank"],
                    "value": t["value"],
                    "convergence": t["convergence"],
                    "k": t["k"],
                },
            }
        )
    return out


def page_data(an: Analysis) -> dict:
    p, m = an.p, an.model()
    lens = sorted(
        an.corpus.lens_terms().items(), key=lambda kv: (kv[1]["lens"], kv[1]["name"])
    )
    presets = []
    for pr in an.presets.values():
        w = an.load_weights(preset=pr["id"])
        presets.append(
            {
                "id": pr["id"],
                "name": pr["name"],
                "blurb": pr["blurb"],
                "weights": {k: v for k, v in w.items() if k != "job_override"},
                "job_override": w["job_override"],
            }
        )
    rows, claims = rows_json(an)
    dj = an.job_J(an.W)
    return {
        "products": p.order, "names": p.name, "fit": an.fit_keys, "fit_max": p.fit_max,
        "defaults": copy.deepcopy(an.W),
        "jobs": [{"id": j["id"], "actor": j["actor"], "name": j["name"], "f": j["f"], "p": j["p"], "r": j["r"], "J": dj[j["id"]]} for j in sorted(m["jobs"], key=lambda j: j["rank"])],
        "claims": claims, "rows": rows, "types": types_json(an),
        "lens": [{"id": k, "name": v["name"], "family": v["lens"]} for k, v in lens],
        "controls": controls(an), "groups": groups(an), "e_row": E_ROW, "presets": presets,
    }  # fmt: skip

"""The scores, reproducibly. Reads the portfolio's rubric (`weights.toml`), `jobs.toml`, `grid.toml`, `backlog.toml` and the subjects' files.
Nothing is ranked by hand: rank = sort by value (descending), ties broken by job score, then lower effort, then id.

  J      job importance: ((1 - pain_share) f + pain_share p) x the weight of its relevance level, or a [job_override]
  E      evidence strength, 1 to 5, counted from what a row cites (rubric text in weights.toml)
  C      agreement: 1 + convergence_step x (k - 1), k = products that agree
  value  J_item x E ** e_exponent x C   (J_item = best job J + a breadth bonus per further job)

All scores are OUR READ; the rubric is in weights.toml and on the Method page. The browser engine of the Re-weight page
(site_assets/cross/engine.js) follows these formulas; `cross check` runs it against this module.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from functools import cached_property
from types import SimpleNamespace

from teardown_kit.cross import weights as wt
from teardown_kit.cross.corpus import Corpus, norm
from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.refs import Refs
from teardown_kit.site import stamp

R2 = lambda x: round(x + 1e-9, 2)
BACKLOG_KEYS = ("id", "title", "summary", "version", "jobs", "sources", "products", "derived", "J", "j_max", "j_bonus", "E", "e_parts", "k", "C", "value", "effort", "effort_basis", "effort_note", "fit", "fit_note", "risks", "unknowns", "n_claims", "priority", "rank")  # fmt: skip


def ev_view(r: dict) -> dict:
    """A resolved evidence row as the outputs show it."""
    return {
        k: r.get(k)
        for k in ("k", "p", "r", "n", "stamp", "text", "url", "label", "n_of")
    }


class Analysis:
    def __init__(self, portfolio: Portfolio):
        self.p = portfolio
        stamp.configure(
            SimpleNamespace(toml=portfolio.cfg, claim_kind={}, picture_kind={})
        )  # the four stamps, worded as portfolio.toml says
        self.corpus = Corpus(portfolio)
        self.refs = Refs(self.corpus)
        self.W = portfolio.data_file("weights.toml")
        if not self.W.get("filter", {}).get(
            "products"
        ):  # products = [] means every subject of portfolio.toml
            self.W.setdefault("filter", {})["products"] = list(portfolio.order)
        self.jobs: list[dict] = portfolio.data_file("jobs.toml").get("job", [])
        self.grid: list[dict] = portfolio.data_file("grid.toml").get("type", [])
        self.backlog_raw: list[dict] = portfolio.data_file("backlog.toml", False).get(
            "item", []
        )
        self.whitespace_raw: list[dict] = portfolio.data_file(
            "whitespace.toml", False
        ).get("item", [])
        self.findings_raw: list[dict] = portfolio.data_file("findings.toml", False).get(
            "item", []
        )
        self.fit_keys = [f["key"] for f in portfolio.fit_parts]
        self._res: dict[str, list[dict]] = {}
        self._base: list[dict] | None = None
        self._model: dict | None = None
        self._dec_ix: dict[str, dict[str, dict]] = {}

    # ------------------------------------------------------------------ weights and presets
    @cached_property
    def presets(self) -> dict[str, dict]:
        """id -> preset, the `default` first (made when presets.toml has none)."""
        out = {
            p["id"]: p
            for p in self.p.data_file("presets.toml", False).get("preset", [])
        }
        default = out.pop(
            "default",
            {
                "id": "default",
                "name": "Default",
                "blurb": "The weights behind the Backlog page: computed job scores, evidence and agreement counted as they are there.",
            },
        )
        return {"default": default, **out}

    def check_weights(self, w: dict) -> dict:
        return wt.check(
            w, self.W, {j["id"] for j in self.jobs}, self.p.order, self.fit_keys
        )

    def load_weights(self, path=None, preset: str | None = None) -> dict:
        """The default rubric, a preset, then a weights file on top of it."""
        import tomllib
        from pathlib import Path

        w = wt.deep_merge(self.W, {})
        if preset:
            if preset not in self.presets:
                raise wt.WeightsError(
                    f"unknown preset {preset}; presets.toml has {', '.join(self.presets)}"
                )
            w = wt.deep_merge(
                w,
                {
                    k: v
                    for k, v in self.presets[preset].items()
                    if k not in ("id", "name", "blurb")
                },
            )
        if path:
            w = wt.deep_merge(w, tomllib.loads(Path(path).expanduser().read_text()))
        return self.check_weights(w)

    # ------------------------------------------------------------------ jobs
    def job_J(self, w: dict) -> dict[str, float]:
        """job id -> importance: a [job_override] value, else ((1 - pain_share) f + pain_share p) x weight of its relevance. 0 mutes a job."""
        rw = {int(k): v for k, v in w["job"]["r_weight"].items()}
        share, ov = (
            w["job"]["pain_share"],
            {k: float(v) for k, v in w["job_override"].items()},
        )
        return {
            j["id"]: R2(
                ov[j["id"]]
                if j["id"] in ov
                else ((1 - share) * j["f"] + share * j["p"]) * rw[j["r"]]
            )
            for j in self.jobs
        }

    def job_scores(self, w: dict | None = None) -> dict[str, dict]:
        """id -> {J, E, e_parts, products, resolved evidence} at the given weights (the default weights when none are given)."""
        J = self.job_J(w or self.W)
        out = {}
        for j in self.jobs:
            if j["id"] not in self._res:
                self._res[j["id"]] = [self.refs.resolve(e) for e in j["ev"]]
            res = self._res[j["id"]]
            # a measure row counts every subject at once (p == "all"): it is not a product
            prods = {r["p"] for r in res if r["p"] != "all"}
            parts = {
                "any": 1,
                "two_products": int(len(prods) >= 2),
                "three_products": int(len(prods) >= 3),
                "third_party": int(
                    any(r["stamp"] == "tp" or r["k"] == "theme" for r in res)
                ),
                "built_for": int(any(r["k"] in ("decision", "pattern") for r in res)),
            }
            out[j["id"]] = {
                "J": J[j["id"]],
                "E": sum(parts.values()),
                "e_parts": parts,
                "products": sorted(prods, key=self.p.order.index),
                "n_ev": len(res),
                "res": res,
            }
        return out

    # ------------------------------------------------------------------ shared item maths
    def items_job_score(self, job_ids, J: dict, w: dict) -> tuple[float, list[float]]:
        """J_item = the highest importance among the row's jobs + a breadth bonus per further job (a muted job counts for neither); also the sorted values."""
        vals = sorted((J[j] for j in job_ids if J[j] > 0), reverse=True)
        if not vals:
            return 0.0, [0.0]
        bonus = min(
            w["item"]["breadth_cap"], w["item"]["breadth_bonus"] * (len(vals) - 1)
        )
        return R2(vals[0] + bonus), vals

    @staticmethod
    def conv(k: int, w: dict) -> float:
        return 1 + w["item"]["convergence_step"] * (k - 1)

    def item_value(self, J_item: float, E: int, k: int, w: dict) -> float:
        return R2(J_item * E ** w["item"]["e_exponent"] * self.conv(k, w))

    # ------------------------------------------------------------------ decision types
    def _dec(self, s: str, i: str) -> dict:
        return self._dec_ix.setdefault(
            s, {d["id"]: d for d in self.corpus.decisions(s)}
        )[i]

    def cell_flags(self, s: str, ids: list[str]) -> dict:
        """The decisions a cell cites: how many, third-party evidence in any, observed UI in any, and the lens terms they carry."""
        c = self.corpus
        ds = [self._dec(s, i) for i in ids]
        tp = any(c.decision_stamp(d) == "tp" for d in ds) or any(
            c.claims(s).get(x, {}).get("origin") == "tp"
            for d in ds
            for x in d["claims"]
        )
        obs = any(
            d["seen"] == "screen" and c.decision_stamp(d) in ("stated", "tp")
            for d in ds
        )
        return {
            "n": len(ds),
            "tp": int(tp),
            "obs": int(obs),
            "lens": sorted({x for d in ds for x in d["lens"]}),
        }

    def lens_of(self, decs: list[dict]) -> list[dict]:
        terms = self.corpus.lens_terms()
        return [
            {"id": k, "n": n, "name": terms[k]["name"] if k in terms else k}
            for k, n in Counter(x for d in decs for x in d["lens"]).most_common()
        ]

    def type_rows(self, w: dict | None = None) -> list[dict]:
        """Decision types at the given weights: cells (only the products in [filter]), convergence, the item value, and what the Re-weight page needs."""
        w = w or self.W
        c, J, cv = self.corpus, self.job_J(w), w["convergence_label"]
        present = c.available("decisions")
        rows = []
        for t in self.grid:
            cells = {}
            for s in self.p.order:
                cell = t.get("cell", {}).get(s)
                if not cell or s not in present or s not in w["filter"]["products"]:
                    continue
                first = self._dec(s, cell["ids"][0])
                cells[s] = {**cell, "decisions": [{"key": f"{s}:{i}", "stamp": c.decision_stamp(self._dec(s, i))} for i in cell["ids"]],
                            "stamp": c.decision_stamp(first), "primary": f"{s}:{cell['ids'][0]}", "flags": self.cell_flags(s, cell["ids"])}  # fmt: skip
            seen = [s for s in self.p.order if s in cells]
            opt_n = Counter(o for s in seen for o in sorted(set(cells[s]["opts"])))
            order = [o["key"] for o in t["options"]]
            modal, k = (
                (
                    max(order, key=lambda o: (opt_n.get(o, 0), -order.index(o))),
                    max(opt_n.values()),
                )
                if opt_n
                else (None, 0)
            )
            n2 = sum(1 for n in opt_n.values() if n >= 2)
            label = (
                "none"
                if not seen
                else "single"
                if len(seen) == 1
                else "converged"
                if k >= cv["converged_k"] and k / len(seen) >= cv["converged_share"]
                else "split"
                if n2 >= 2
                else "mixed"
            )
            jscore, jvals = self.items_job_score(t["jobs"], J, w)
            n_dec = sum(cells[s]["flags"]["n"] for s in seen)
            parts = {"any": int(bool(seen)), "three_decisions": int(n_dec >= 3), "third_party": int(any(cells[s]["flags"]["tp"] for s in seen)),
                     "two_products": int(len(seen) >= 2), "observed_ui": int(any(cells[s]["flags"]["obs"] for s in seen))}  # fmt: skip
            e = sum(parts.values())
            rows.append({**{x: v for x, v in t.items() if x != "cell"}, "cells": cells, "products": seen, "n_decisions": n_dec, "option_counts": dict(opt_n), "modal": modal, "k": k,
                         "convergence": label, "lens": self.lens_of([self._dec(s, i) for s in seen for i in cells[s]["ids"]]), "lens_ids": sorted({x for s in seen for x in cells[s]["flags"]["lens"]}),
                         "J": jscore, "j_max": jvals[0], "j_bonus": R2(jscore - jvals[0]), "E": e, "e_parts": parts, "C": R2(self.conv(max(k, 1), w)), "value": self.item_value(jscore, e, max(k, 1), w)})  # fmt: skip
        return rows

    def rank_types(self, w: dict | None = None) -> list[dict]:
        """The type ranking under the filters of the given weights: value descending, then id."""
        w = w or self.W
        f = w["filter"]
        rows = [t for t in self.type_rows(w) if t["products"] and not (f["only_third_party"] and not t["e_parts"]["third_party"])
                and not (f["only_observed_ui"] and not t["e_parts"]["observed_ui"]) and not (f["lens"] and f["lens"] not in t["lens_ids"])]  # fmt: skip
        rows.sort(key=lambda t: (-t["value"], t["id"]))
        for i, t in enumerate(rows, 1):
            t["rank"] = i
        return rows

    # ------------------------------------------------------------------ backlog
    def row_sources(self, b: dict) -> list[dict]:
        """Per source pattern of a row: its claims, whether it rests on third-party evidence, whether it shows observed UI, whether it is derived from a brief,
        and the lens terms of the decisions that cite it."""
        c, out = self.corpus, []
        for s in self.p.order:
            ids = b["sources"].get(s, [])
            if not ids:
                continue
            by = {p["id"]: p for p in c.patterns(s)}
            citing = [d for d in c.decisions(s) if set(d["patterns"]) & set(ids)]
            root = self.p.subject(s).path
            for pid in ids:
                p = by[pid]
                shots = [sc for sc in p["screens"] if (root / sc).is_file()]
                tp = any(
                    c.claims(s)[x]["origin"] == "tp"
                    for x in p["claims"]
                    if x in c.claims(s)
                ) or any(c.picture_origin(s, sc) == "tp" for sc in shots)
                obs = any(c.picture_origin(s, sc) in ("stated", "tp") for sc in shots)
                out.append(
                    {
                        "p": s,
                        "id": pid,
                        "derived": int(bool(p["derived"])),
                        "claims": sorted(p["claims"]),
                        "tp": int(tp),
                        "obs": int(obs),
                        "lens": sorted({x for d in citing for x in d["lens"]}),
                    }
                )
        return out

    def base(self) -> list[dict]:
        """The rows with their effort and fit worked out once; scoring under different weights only re-reads their sources."""
        if self._base is None:
            ev = self.W["priority"]["effort_value"]
            inv = {v: k for k, v in ev.items()}
            out = []
            for b in self.backlog_raw:
                pats = [
                    p
                    for s in self.p.order
                    for p in [
                        next((x for x in self.corpus.patterns(s) if x["id"] == i), None)
                        for i in b["sources"].get(s, [])
                    ]
                    if p
                ]
                if b.get("effort_override"):
                    effort, basis = b["effort_override"], "override"
                else:
                    vals = [ev[p["effort"]] for p in pats if p["effort"]]
                    effort, basis = (
                        (inv[math.ceil(statistics.median(vals))], "median")
                        if vals
                        else (b["effort_estimate"], "estimate")
                    )
                fit = {k: b["fit"][k] for k in self.fit_keys}
                fit["total"] = sum(fit.values())
                srcs = self.row_sources(b)
                out.append({**{k: v for k, v in b.items() if k not in ("sources", self.p.version_key)}, "version": b.get(self.p.version_key, ""), "sources": srcs,
                            "source_order": [s for s in b["sources"] if b["sources"][s]], "products": [s for s in self.p.order if b["sources"].get(s)], "effort": effort, "effort_basis": basis,
                            "effort_note": b.get("effort_why", ""), "fit": fit, "fit_note": b.get("fit_note", ""),
                            "derived": [f"{s}:{p['id']}" for s in self.p.order for p in self.corpus.patterns(s) if p["derived"] and p["id"] in b["sources"].get(s, [])]})  # fmt: skip
            self._base = out
        return self._base

    def passes_priority(self, b: dict, value: float, w: dict) -> int:
        """3 if the fit total or a fit part is below its minimum; 1 if value is high enough, fit is enough and (as-is) effort is not L; 2 if value is at least the lower threshold; else 3."""
        pr, fit = w["priority"], b["fit"]
        if fit["total"] < pr["min_fit_p2"] or any(
            fit[k] < int(pr["fit_min"].get(k, 0)) for k in self.fit_keys
        ):
            return 3
        if (
            value >= pr["p1_value"]
            and fit["total"] >= pr["min_fit_p1"]
            and not (w["item"]["effort_mode"] == "as-is" and b["effort"] == "L")
        ):
            return 1
        return 2 if value >= pr["p2_value"] else 3

    def backlog_rows(self, w: dict | None = None) -> list[dict]:
        """The ranked rows at the given weights (the default when none), after the filters."""
        w = w or self.W
        J = self.job_J(w)
        f, im, ev = w["filter"], w["item"], w["priority"]["effort_value"]
        rows = []
        for b in self.base():
            used = [
                s
                for s in b["sources"]
                if s["p"] in f["products"]
                and not (f["exclude_derived"] and s["derived"])
            ]
            if not used:
                continue
            prods = [s for s in self.p.order if any(u["p"] == s for u in used)]
            claims = {(u["p"], x) for u in used for x in u["claims"]}
            parts = {"any": 1, "three_claims": int(len(claims) >= 3), "third_party": int(any(u["tp"] for u in used)), "two_products": int(len(prods) >= 2), "observed_ui": int(any(u["obs"] for u in used))}  # fmt: skip
            e, k = sum(parts.values()), len(prods)
            jscore, jvals = self.items_job_score(b["jobs"], J, w)
            value = self.item_value(jscore, e, k, w)
            rows.append({"id": b["id"], "title": b["title"], "summary": b["summary"], "version": b["version"], "jobs": b["jobs"], "sources": {s: [u["id"] for u in used if u["p"] == s] for s in b["source_order"] if s in prods},
                         "products": prods, "derived": [f"{u['p']}:{u['id']}" for u in used if u["derived"]], "J": jscore, "j_max": jvals[0], "j_bonus": R2(jscore - jvals[0]), "E": e, "e_parts": parts, "k": k,
                         "C": R2(self.conv(k, w)), "value": R2(value * ev["M"] / ev[b["effort"]]) if im["effort_mode"] == "divide" else value, "benefit": value, "effort": b["effort"],
                         "effort_basis": b["effort_basis"], "effort_note": b["effort_note"], "fit": b["fit"], "fit_note": b["fit_note"], "risks": b["risks"], "unknowns": b.get("unknowns", ""),
                         "n_claims": len(claims), "lens": sorted({x for u in used for x in u["lens"]}), "_eff": ev[b["effort"]]})  # fmt: skip
        for r in rows:
            r["priority"] = self.passes_priority(r, r["value"], w)
        hidden = lambda r: ((f["effort"] and r["effort"] not in f["effort"]) or (f["only_third_party"] and not r["e_parts"]["third_party"])
                            or (f["only_observed_ui"] and not r["e_parts"]["observed_ui"]) or (f["lens"] and f["lens"] not in r["lens"]))  # fmt: skip
        rows = [r for r in rows if not hidden(r)]
        eff = (lambda r: r["_eff"]) if im["effort_mode"] != "ignore" else (lambda r: 0)
        if w["view"]["order_by"] == "priority":
            rows.sort(
                key=lambda r: (r["priority"], -r["value"], -r["J"], eff(r), r["id"])
            )
        else:
            rows.sort(key=lambda r: (-r["value"], -r["J"], eff(r), r["id"]))
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        return rows

    def backlog_jsonl(self, rows: list[dict]) -> str:
        """The rows as out/backlog.jsonl holds them: the public keys only, in order; the version note is under the portfolio's `version_key`."""
        vk = self.p.version_key
        return "".join(
            json.dumps(
                {(vk if k == "version" else k): r[k] for k in BACKLOG_KEYS},
                ensure_ascii=False,
            )
            + "\n"
            for r in rows
        )

    # ------------------------------------------------------------------ rankings as plain data
    def ranking(
        self, w: dict, types: bool = False, top: int | None = None
    ) -> list[dict]:
        """The ranking as plain data: what the Re-weight page shows, for the CLI and the checks."""
        if types:
            out = [{"rank": t["rank"], "id": t["id"], "name": t["name"], "value": t["value"], "J": t["J"], "E": t["E"], "C": t["C"], "k": t["k"], "convergence": t["convergence"], "products": t["products"]} for t in self.rank_types(w)]  # fmt: skip
        else:
            out = [{"rank": r["rank"], "id": r["id"], "value": r["value"], "priority": r["priority"], "effort": r["effort"], "fit": r["fit"]["total"], "J": r["J"], "E": r["E"], "C": r["C"], "k": r["k"], "jobs": r["jobs"], "title": r["title"]} for r in self.backlog_rows(w)]  # fmt: skip
        return out[:top] if top else out

    # ------------------------------------------------------------------ the whole model
    def model(self) -> dict:
        """One model of the whole analysis: the pack writes it as files, the site renders it, the checks compare the pages with it."""
        if self._model is not None:
            return self._model
        js = self.job_scores()
        types = self.type_rows()
        backlog = self.backlog_rows()
        for rank, t in enumerate(
            sorted(types, key=lambda t: (-t["value"], t["id"])), 1
        ):
            t["rank"] = rank
        jobs = []
        for j in self.jobs:
            s = js[j["id"]]
            jobs.append({**{k: v for k, v in j.items() if k != "ev"}, "J": s["J"], "E": s["E"], "e_parts": s["e_parts"], "products": s["products"], "ev": [ev_view(r) for r in s["res"]],
                         "types": [t["id"] for t in types if j["id"] in t["jobs"]], "backlog": [b["id"] for b in backlog if j["id"] in b["jobs"]],
                         "primary_backlog": [b["id"] for b in backlog if b["jobs"][0] == j["id"]], "whitespace": [w["id"] for w in self.whitespace_raw if j["id"] in w.get("jobs", [])]})  # fmt: skip
        jobs.sort(key=lambda j: (-j["J"], -j["E"], j["id"]))
        for i, j in enumerate(jobs, 1):
            j["rank"] = i
        c = self.corpus
        ws = [
            {
                **{k: v for k, v in w.items() if k != "ev"},
                "ev": [ev_view(self.refs.resolve(e)) for e in w["ev"]],
            }
            for w in self.whitespace_raw
        ]
        present = c.available("decisions")
        subjects = []
        for s in self.p.order:
            pats, rv = c.patterns(s), c.reviews(s)
            subjects.append({"key": s, "name": self.p.name[s], "short": self.p.short[s], "claims": len(c.claims(s)), "patterns": len(pats), "patterns_derived": sum(p["derived"] for p in pats),
                             "decisions": len(c.decisions(s)), "reviews": len(rv), "review_texts": len({norm(r.get("text")) for r in rv.values()} - {""}), "has_decisions": s in present})  # fmt: skip
        decs = {
            d["key"]: {**d, "stamp": c.decision_stamp(d)}
            for s in present
            for d in c.decisions(s)
        }
        findings = self.findings_raw + [
            {
                "id": f"L{i:02d}",
                "where": "loader",
                "what": p,
                "handling": "reported, not fixed",
            }
            for i, p in enumerate(c.problems, 1)
        ]
        counts = {"jobs": len(jobs), "types": len(types), "backlog": len(backlog), "whitespace": len(ws), "decisions": len(decs), "patterns": sum(s["patterns"] for s in subjects),
                  "claims": sum(s["claims"] for s in subjects), "evidence_rows": sum(len(j["ev"]) for j in jobs) + sum(len(w["ev"]) for w in ws)}  # fmt: skip
        self._model = {
            "jobs": jobs,
            "types": types,
            "backlog": backlog,
            "whitespace": ws,
            "subjects": subjects,
            "decisions": decs,
            "weights": self.W,
            "findings": findings,
            "counts": counts,
        }
        return self._model

    @cached_property
    def groups(self) -> list[str]:
        """Decision-type groups in display order: portfolio.toml's `groups`, else first appearance by type id."""
        return self.p.groups or list(
            dict.fromkeys(t["group"] for t in sorted(self.grid, key=lambda t: t["id"]))
        )

    def job_name(self, jid: str) -> str:
        return next(j["name"] for j in self.jobs if j["id"] == jid)

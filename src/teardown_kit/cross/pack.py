"""Write the pack from the model: jobs.md, decision-grid.md/.jsonl, backlog.md/.jsonl, whitespace.md/.jsonl and findings.md.

`files()` returns every file as text, so `cross pack` writes them and `cross check` compares them with what is on disk. Every line that
is not a source's own sentence is OUR READ (said once at the top of each file); the stamp words are the portfolio's.
"""

from __future__ import annotations

import json
from pathlib import Path

from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.corpus import norm
from teardown_kit.cross.portfolio import numword
from teardown_kit.site import stamp as st


def clip(t, n=200):
    t = norm(t)
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def first_clause(t, n=120):
    return clip(t.split("; ")[0].rstrip("."), n)


def stamp_legend() -> str:
    return "; ".join(
        f"[{st.LABEL[k]}] {d.rstrip('.')}" for k, (_, d) in st.KINDS.items()
    )


class Pack:
    def __init__(self, an: Analysis):
        self.an, self.p, self.m = an, an.p, an.model()
        self.N, self.S, self.P = self.p.name, st.LABEL, self.p.product
        self.derived = {
            f"{s}:{x['id']}"
            for s in self.p.order
            for x in an.corpus.patterns(s)
            if x["derived"]
        }

    # ------------------------------------------------------------------ evidence rows
    def ev_md(self, e: dict) -> str:
        sh, k = self.p.short.get(e["p"], e["p"]), e["k"]
        if k == "claim":
            body = f"{sh} c:{e['r']} “{clip(e['text'])}”"
        elif k == "review":
            body = f"{sh} r:{e['r']} “{clip(e['text'], 170)}”"
        elif k == "theme":
            body = f"{sh} {e['r'].split('.')[-1]}: {e['text']} ({e['url']})"
        elif k == "decision":
            body = f"{sh} {e['r']} “{clip(e['text'], 120)}”"
        elif k == "pattern":
            body = f"{sh} {e['r']} “{clip(e['text'], 120)}”" + (
                " (derived from the briefs)"
                if f"{e['p']}:{e['r']}" in self.derived
                else ""
            )
        elif k == "gap":
            body = f"{sh} {e['r']} “{clip(e['text'], 170)}”"
        else:
            body = e["text"]
        return f"- [{self.S[e['stamp']]}] {body}" + (
            f" — {e['n']}" if e.get("n") else ""
        )

    # ------------------------------------------------------------------ jobs.md
    def jobs_md(self) -> str:
        m, p, P = self.m, self.p, self.P
        w = m["weights"]["job"]
        rw = {int(k): v for k, v in w["r_weight"].items()}
        names = ", ".join(self.N.values())
        L = [
            f"# Jobs to be done for {p.product_s} actors",
            "",
            (
                f"**No external demand data was used.** No survey, usage figure, market size or interview. Every job is read from public evidence in the {p.count_word} teardowns ({names}): vendor selling points, claims, third-party reviews and comments, pilot reports, screens, and each teardown's own gap list. "
                f"Frequency, pain and {P} relevance are OUR READ, scored with the rubric below; evidence strength is computed by `teardown-kit cross score` from the evidence rows under each job. A job's score says how much we would bet on it, not how many people want it."
            ),
            "",
            f"Stamps: {stamp_legend()}.",
            "",
            f"{m['counts']['jobs']} jobs, {sum(len(j['ev']) for j in m['jobs'])} evidence rows. Job priority J = ((frequency + pain) / 2) x relevance weight ({', '.join(f'{k}: {v}' for k, v in w['r_weight'].items())}), range {round(min(rw.values()), 2)} to {round(5 * max(rw.values()), 2)}.",
            "",
            "## Rubric (OUR READ)",
            "",
            "| score | 5 | 4 | 3 | 2 | 1 |",
            "|---|---|---|---|---|---|",
            "| Frequency f | "
            + " | ".join(w["f_rubric"][str(i)] for i in (5, 4, 3, 2, 1))
            + " |",
            "| Pain p | "
            + " | ".join(w["p_rubric"][str(i)] for i in (5, 4, 3, 2, 1))
            + " |",
            "",
            f"{P} relevance r: "
            + "; ".join(
                f"{k} = {v}" for k, v in sorted(w["r_rubric"].items(), reverse=True)
            )
            + ".",
            "",
            "Evidence strength E (1 to 5, computed): " + "; ".join(w["e_rubric"]) + ".",
            "",
            "## Ranking",
            "",
            "| rank | id | actor | job | f | p | r | J | E | products with evidence |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for j in m["jobs"]:
            L.append(
                f"| {j['rank']} | {j['id']} | {j['actor']} | {j['name']} | {j['f']} | {j['p']} | {j['r']} | {j['J']} | {j['E']} | {', '.join(p.short[x] for x in j['products'])} |"
            )
        L += ["", "## Jobs", ""]
        for j in sorted(m["jobs"], key=lambda j: j["id"]):
            parts = j["e_parts"]
            L += [
                f"### {j['id']} {j['name']} ({j['actor']})",
                "",
                f"**Situation.** {j['situation']}",
                "",
                f"**Outcome.** {j['outcome']}",
                "",
                (
                    f"**Scores (OUR READ).** frequency {j['f']}: {j['f_why']} Pain {j['p']}: {j['p_why']} {P} relevance {j['r']}: {j['r_why']} Job priority J = {j['J']}. "
                    f"Evidence strength E = {j['E']} of 5 (any {parts['any']}, two products {parts['two_products']}, three products {parts['three_products']}, third-party {parts['third_party']}, a screen or pattern built for it {parts['built_for']})."
                ),
                "",
                f"**Served in this analysis by.** decision types {', '.join(j['types']) or 'none'}; backlog rows {', '.join(j['backlog']) or 'none'}"
                + (
                    f"; whitespace {', '.join(j['whitespace'])}"
                    if j["whitespace"]
                    else ""
                )
                + ".",
                "",
                "**Evidence.**",
                "",
            ]
            L += [self.ev_md(e) for e in j["ev"]] + [""]
        return "\n".join(L)

    # ------------------------------------------------------------------ decision grid
    def grid_row(self, t: dict) -> dict:
        m, p = self.m, self.p
        cells = {}
        for s, c in t["cells"].items():
            decs = [m["decisions"][d["key"]] for d in c["decisions"]]
            prim = decs[0]
            cells[s] = {"options": c["opts"], "text": c["text"], "decisions": [{"key": d["key"], "id": d["id"], "title": d["title"], "screen": d["screen"], "box": d["box"], "seen": d["seen"], "stamp": d["stamp"], "claims": d["claims"]} for d in decs],
                        "primary": prim["key"], "crop": {"path": f"{s}/{prim['screen']}", "box": prim["box"]} if prim["seen"] == "screen" else None, "stamp": c["stamp"]}  # fmt: skip
        row = {
            "id": t["id"],
            "name": t["name"],
            "group": t["group"],
            "jobs": t["jobs"],
            "definition": t["definition"],
            "options": t["options"],
            "default": t["default"],
            "test": t["test"],
        }
        if p.type_notes:
            row[p.notes_key] = {n["key"]: t[n["field"]] for n in p.type_notes}
        return {**row, "lens_terms": [{"id": x["id"], "name": x["name"], "n": x["n"]} for x in t["lens"]],
                "convergence": {"label": t["convergence"], "modal_option": t["modal"], "k": t["k"], "products_seen": t["products"], "option_counts": t["option_counts"]},
                "scores": {"J": t["J"], "j_max": t["j_max"], "j_bonus": t["j_bonus"], "E": t["E"], "e_parts": t["e_parts"], "C": t["C"], "value": t["value"], "rank": t["rank"]}, "decisions": t["n_decisions"], "cells": cells}  # fmt: skip

    @staticmethod
    def conv_text(t: dict) -> str:
        opts = {o["key"]: o["label"] for o in t["options"]}
        if not t["products"]:
            return "not seen in any product"
        n = len(t["products"])
        lab = {
            "converged": "converged",
            "split": "split",
            "mixed": "mixed",
            "single": "one product only",
        }[t["convergence"]]
        top = sorted(t["option_counts"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        return (
            f"{lab}: {t['k']} of {n} product{'s' if n > 1 else ''} make the modal choice ({opts.get(t['modal'], '?')}); "
            + ", ".join(f"{opts[k]} {v}" for k, v in top)
        )

    def grid_md(self) -> str:
        m, p, an, N, S, P = self.m, self.p, self.an, self.N, self.S, self.P
        present = [
            s
            for s in p.order
            if next(x for x in m["subjects"] if x["key"] == s)["has_decisions"]
        ]
        cv = m["weights"]["convergence_label"]
        L = [
            "# Decision grid: what each product decides, normalised",
            "",
            (
                f"{m['counts']['decisions']} micro-decisions from {len(present)} products' `decisions.jsonl` ({', '.join(f'{N[s]} {sum(1 for k in m["decisions"] if k.startswith(s + ":"))}' for s in present)}) are normalised into {m['counts']['types']} named decision types. "
                "Each decision sits in exactly one cell (`teardown-kit cross check` asserts it). "
                f"A blank cell means *not seen*, never a guess. Cell text, option labels, convergence, the default {P} should adopt and the choice to test are OUR READ; the picture a cell rests on carries its own stamp "
                f"({stamp_legend()}). A decision row that carries its own stamp keeps it; the others are stamped from where their picture came from."
            ),
            "",
            (
                "Convergence (OUR READ): per type, the options each product's cell shows; *converged* when the modal option is used by at least "
                f"{cv['converged_k']} products and {int(cv['converged_share'] * 100)}% of those that show the type; *split* when two or more options are each used by two products; *mixed* otherwise. "
                "Type value = J x E x C with the rubric of `weights.toml`; it ranks the types, nothing else."
            ),
            "",
            "## Grid",
            "",
            "| type | jobs | " + " | ".join(N[s] for s in p.order) + " | convergence |",
            "|---|---|" + "---|" * len(p.order) + "---|",
        ]
        for g in an.groups:
            for t in [t for t in m["types"] if t["group"] == g]:
                cells = []
                for s in p.order:
                    c = t["cells"].get(s)
                    cells.append(
                        f"{first_clause(c['text'])} ({', '.join(d['key'].split(':')[1] for d in c['decisions'])}; {S[c['stamp']]})"
                        if c
                        else "not seen"
                    )
                L.append(
                    f"| {t['id']} {t['name']} ({g}) | {', '.join(t['jobs'])} | "
                    + " | ".join(cells)
                    + f" | {t['convergence']} {t['k']}/{len(t['products'])} |"
                )
        L += ["", "## Decision types", ""]
        for t in sorted(m["types"], key=lambda t: t["id"]):
            L += [
                f"### {t['id']} {t['name']}",
                "",
                f"Group {t['group']}. Jobs served: {', '.join(f'{j} {an.job_name(j)}' for j in t['jobs'])}. Value {t['value']} = J {t['J']} x E {t['E']} x C {t['C']} (rank {t['rank']} of {m['counts']['types']}). Lens terms involved: "
                + ("; ".join(f"{x['id']} ({x['n']})" for x in t["lens"][:6]) or "none") + ".",
                "",
                t["definition"],
                "",
                "| product | how it does it | option(s) | decisions | crop | stamp |",
                "|---|---|---|---|---|---|",
            ]  # fmt: skip
            lab = {o["key"]: o["label"] for o in t["options"]}
            for s in p.order:
                c = t["cells"].get(s)
                if not c:
                    L.append(f"| {N[s]} | not seen | | | | |")
                    continue
                prim = m["decisions"][c["primary"]]
                crop = (
                    f"`{s}/{prim['screen']}` box {prim['box']}"
                    if prim["seen"] == "screen" and prim["box"]
                    else (
                        f"`{s}/{prim['screen']}`"
                        if prim["seen"] == "screen"
                        else "UI text only"
                    )
                )
                L.append(
                    f"| {N[s]} | {c['text']} | {'; '.join(lab[o] for o in c['opts'])} | {', '.join(d['key'].split(':')[1] for d in c['decisions'])} | {crop} | {S[c['stamp']]} |"
                )
            L += [
                "",
                f"- **Convergence (OUR READ).** {self.conv_text(t)}.",
                f"- **Default {P} should adopt (OUR READ).** {t['default']}",
                f"- **Choice to test (OUR READ).** {t['test']}",
            ]
            if p.type_notes:
                L.append(
                    f"- **{P} version (OUR READ).** "
                    + " ".join(f"{n['label']}: {t[n['field']]}" for n in p.type_notes)
                )
            L.append("")
        return "\n".join(L)

    # ------------------------------------------------------------------ backlog
    def src_text(self, b: dict) -> str:
        return "; ".join(
            f"{self.p.short[s]} {', '.join(ids)}"
            + (" (derived from the briefs)" if f"{s}:{ids[0]}" in self.derived else "")
            for s in self.p.order
            if (ids := b["sources"].get(s))
        )

    def backlog_md(self) -> str:
        m, p, P = self.m, self.p, self.P
        w, pr = m["weights"]["item"], m["weights"]["priority"]
        rows = m["backlog"]
        n_src = sum(len(v) for b in rows for v in b["sources"].values())
        plain = [
            f"{x['name']} {x['patterns']}"
            for x in m["subjects"]
            if not x["patterns_derived"]
        ]
        derived = [
            f"{x['patterns']} {x['name']} items derived from the UX-choice lists of its briefs, because {x['name']} has no `patterns.jsonl`"
            for x in m["subjects"]
            if x["patterns_derived"]
        ]
        parts_ = ", ".join(plain + [f"and {d}" for d in derived])
        fit_on = bool(p.fit_parts)
        prio = (f"- Priority: 3 if fit total is below {pr['min_fit_p2']}; 1 if value is at least {pr['p1_value']}, fit total at least {pr['min_fit_p1']} and effort is not L; 2 if value is at least {pr['p2_value']}; otherwise 3. " if fit_on
                else f"- Priority: 1 if value is at least {pr['p1_value']} and effort is not L; 2 if value is at least {pr['p2_value']}; otherwise 3. ") + "The two value thresholds are `p1_value` and `p2_value` of weights.toml; they are written here so anyone can move them."  # fmt: skip
        L = [
            "# Merged backlog: what to copy, in order of value",
            "",
            (f"{n_src} source patterns ({parts_}) are folded into {len(rows)} rows; every source pattern sits in exactly one row. "
            "Ranking is computed by `teardown-kit cross score` (`cross check` proves out/backlog.jsonl reproduces); nothing is ordered by hand. Everything here that is not a source's own sentence is OUR READ."),
            "",
            "## Rubric and weights",
            "",
            "**value = J x E x C.**",
            f"- J: the largest job score J among the jobs the row serves (jobs.md), plus {w['breadth_bonus']} per further job, at most {w['breadth_cap']}.",
            "- E (1 to 5, computed): " + "; ".join(w["e_rubric"]) + ".",
            f"- C = 1 + {w['convergence_step']} x (k - 1), k = number of products with a source pattern in the row (1 to {len(p.order)}). A source derived from a brief counts once, like any product; it is marked as such.",
            "- Effort: median of the sources' efforts (S 1, M 2, L 3) rounded up; rows whose sources carry no effort have an estimate with its reason (`effort_basis` is `estimate`).",
        ]  # fmt: skip
        if fit_on:
            L.append(
                f"- {P} fit: {numword(len(p.fit_parts))} parts scored 0 to 2 ({', '.join(f['label'] for f in p.fit_parts)}), total 0 to {p.fit_max}."
            )
        L += [
            prio,
            "- Rank: value descending; ties by job score, then lower effort, then id.",
            "",
            "## Ranking",
            "",
            "| rank | id | row | jobs | value = J x E x C | effort | fit | P | products |",
            "|---|---|---|---|---|---|---|---|---|",
        ]  # fmt: skip
        for b in rows:
            L.append(
                f"| {b['rank']} | {b['id']} | {b['title']} | {', '.join(b['jobs'])} | {b['value']} = {b['J']} x {b['E']} x {b['C']} | {b['effort']}{'*' if b['effort_basis'] != 'median' else ''} | {b['fit']['total']} | {b['priority']} | {', '.join(p.short[x] for x in b['products'])} |"
            )
        L += [
            "",
            "\\* effort is an estimate or an override, with its reason in the row.",
            "",
            "## Rows",
            "",
        ]
        for b in rows:
            f = b["fit"]
            fit = (
                f" Fit {f['total']} of {p.fit_max} ({', '.join(f'{x["label"]} {f[x["key"]]}' for x in p.fit_parts)})."
                if fit_on
                else ""
            )
            L += [
                f"### {b['rank']}. {b['id']} {b['title']}",
                "",
                f"Value {b['value']} = J {b['J']} (max {b['j_max']} + breadth {b['j_bonus']}) x E {b['E']} x C {b['C']} (k {b['k']}). Priority {b['priority']}. Effort {b['effort']} ({b['effort_basis']}" + (f": {b['effort_note']}" if b["effort_note"] else "") + ")." + fit + f" Jobs: {', '.join(b['jobs'])}.",
                "",
                f"- **What it is.** {b['summary']}",
                f"- **Sources.** {self.src_text(b)}.",
                f"- **{P} version (OUR READ).** {b['version']}",
                f"- **Risks.** {b['risks']}",
                f"- **Unknowns.** {b['unknowns'] or 'none recorded'}",
                "",
            ]  # fmt: skip
        L += [
            "## Whitespace",
            "",
            f"Jobs and decisions no product serves well are in `whitespace.md` ({m['counts']['whitespace']} items), each with its evidence.",
            "",
        ]
        return "\n".join(L)

    # ------------------------------------------------------------------ whitespace and findings
    def whitespace_md(self) -> str:
        m, p, P = self.m, self.p, self.P
        L = [
            f"# Whitespace: what none of the {p.count_word} products serves well",
            "",
            (
                "Read from each teardown's own gap list, from review themes and from counts we can re-run (the `[[measure]]` entries of portfolio.toml). An absence in public evidence is not proof that a feature does not exist; every teardown says so. "
                "All of it is OUR READ; the evidence rows carry their own stamps."
            ),
            "",
            f"{len(m['whitespace'])} items.",
            "",
        ]
        for w in m["whitespace"]:
            L += [f"## {w['id']} {w['title']} ({w['kind']})", "", f"**Who.** {w['who']}", "", f"**Why it is open.** {w['open']}", "", f"**What exists.** {w['served']}", "", f"**{P} angle (OUR READ).** {w['angle']}", "",
                  f"**Risk.** {w['risk']}", "", f"Jobs: {', '.join(w['jobs'])}.", "", "**Evidence.**", ""] + [self.ev_md(e) for e in w["ev"]] + [""]  # fmt: skip
        return "\n".join(L)

    def findings_md(self) -> str:
        L = [
            "# Findings about the inputs",
            "",
            f"What the {self.p.count_word} teardowns' own files got wrong, drifted on or left out, found while loading them. Read-only: nothing in a subject was changed. Source: `findings.toml` plus whatever the loaders report at run time.",
            "",
        ]
        for f in self.m["findings"]:
            L += [
                f"## {f['id']} {f['where']}",
                "",
                f"{f['what']}",
                "",
                f"**Handled by.** {f['handling']}",
                "",
            ]
        return "\n".join(L)

    # ------------------------------------------------------------------ the files
    def files(self) -> dict[Path, str]:
        """Every file the pack writes, path -> text (`cross check` compares these with what is on disk)."""
        m, p, an = self.m, self.p, self.an
        grid = [self.grid_row(t) for t in sorted(m["types"], key=lambda t: t["id"])]
        out = {
            p.out / "jobs.md": self.jobs_md(),
            p.out / "decision-grid.md": self.grid_md(),
            p.out / "decision-grid.jsonl": "".join(
                json.dumps(r, ensure_ascii=False) + "\n" for r in grid
            ),
            p.out / "backlog.jsonl": an.backlog_jsonl(m["backlog"]),
            p.out / "backlog.md": self.backlog_md(),
            p.out / "whitespace.md": self.whitespace_md(),
            p.out / "whitespace.jsonl": "".join(
                json.dumps(w, ensure_ascii=False) + "\n" for w in m["whitespace"]
            ),
            p.findings: self.findings_md(),
        }
        return {k: v if v.endswith("\n") else v + "\n" for k, v in out.items()}

    def write(self) -> dict[Path, str]:
        files = self.files()
        for f, text in files.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        return files
